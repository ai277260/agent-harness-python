"""Compose the teaching harness with optional Dream and task worktrees."""

import argparse
import json
import logging
import os
import sys
from functools import partial
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from s01_agent_loop import code as s01
from s02_tool_dispatch import code as s02
from s04_subagent import code as s04
from s05_context_compact import code as s05
from s06_memory import code as s06
from s07_task_system import code as s07
from s08_mcp_worktree import code as s08


DEMO_MCP_CONFIG = Path(s08.__file__).with_name("mock_mcp.json")


def run_session(
    params, model, child_model, summarize, *, mcp_handlers, worktrees=None, mock=False,
):
    tasks = s07.TaskManager()
    parent = tasks.create(params.messages[-1][1])
    tasks.update(parent.id, status="in_progress")

    base_tools = {**s02.TOOL_HANDLERS, "bash": s02.bash_handler(output_limit=None)}
    if mock:
        base_tools = {"read_file": s02.mock_read_file}

    def task(prompt):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("The task prompt must be nonempty text.")
        child = tasks.create(prompt)
        tasks.update(child.id, status="in_progress", add_blocks=[parent.id])
        child_tools = base_tools
        try:
            if worktrees is not None:
                worktree = worktrees.create(child.id)
                if not mock:
                    child_tools = worktree.tool_handlers()
            result, failed = s04.spawn_subagent(prompt, child_model, child_tools)
        except Exception:
            tasks.update(child.id, status="pending")
            raise
        tasks.update(child.id, status="pending" if failed else "completed")
        return result, failed

    state, history = s05.agent_loop(
        params, model, child_model, summarize, {**base_tools, **mcp_handlers}, task_handler=task,
    )
    if state.transition == "done" and not parent.blockedBy:
        tasks.update(parent.id, status="completed")
    return state, history, tasks


def demo_model(mcp_name):
    steps = [("todo_write", {
        "items": [{"id": "inspect", "content": "Inspect the project", "status": "in_progress"}],
    })]
    if mcp_name:
        steps.append((mcp_name, {}))
    steps.extend([
        ("task", {"prompt": "Read README.md and summarize the repository structure."}),
        ("todo_write", {
            "items": [{"id": "inspect", "content": "Inspect the project", "status": "completed"}],
        }),
    ])
    step = 0
    summary = ""

    def call(_system, messages):
        nonlocal step, summary
        if step and steps[step - 1][0] == "task":
            summary = messages[-1]["content"][0]["content"]
        if step == len(steps):
            return "end_turn", [{"type": "text", "text": summary}]
        name, arguments = steps[step]
        step += 1
        return "tool_use", [{
            "type": "tool_use", "id": f"demo-{step}", "name": name, "input": arguments,
        }]

    return call


def demo_subagent(system_prompt, messages):
    stop, blocks = s04.mock_subagent(system_prompt, messages)
    if stop == "end_turn":
        chapters = sorted(path.name for path in s02.WORKDIR.glob("s0*") if path.is_dir())
        blocks = [{"type": "text", "text": "Repository chapters: " + ", ".join(chapters)}]
    return stop, blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?", default="帮我概览仓库结构")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mock", action="store_true", help="use the offline demonstration (default)")
    mode.add_argument("--live", action="store_true", help="call the configured model provider")
    parser.add_argument("--model")
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--mcp-config", type=Path, default=DEMO_MCP_CONFIG)
    parser.add_argument("--memory-dir", type=Path, help="record sessions and enable Dream in this directory")
    parser.add_argument("--dream-plan-mode", action="store_true", help="skip Dream for this run")
    parser.add_argument("--worktrees", type=Path, help="create each delegated task worktree here")
    args = parser.parse_args()
    if args.max_turns < 1:
        parser.error("--max-turns must be at least 1.")

    mcp_schemas, mcp_handlers = s08.load_mcp_tools(args.mcp_config)
    schemas = [*s04.TOOL_SCHEMAS, *mcp_schemas]
    if not args.live:
        model = demo_model(next(iter(mcp_handlers), None))
        child_model = demo_subagent
        summarize = s05.mock_summary
    else:
        if os.getenv("ANTHROPIC_API_KEY"):
            from anthropic import Anthropic
            model = s01.anthropic_model(Anthropic(), args.model or "claude-sonnet-4-6", schemas)
        elif os.getenv("OPENAI_API_KEY"):
            from openai import OpenAI
            model = s01.openai_model(OpenAI(), args.model or "gpt-4.1-mini", schemas)
        else:
            parser.error("--live requires ANTHROPIC_API_KEY or OPENAI_API_KEY.")
        child_model = partial(model, tools=s02.TOOL_SCHEMAS)
        summarize = partial(model, tools=())

    system_prompt = s04.MAIN_PROMPT
    worker = None
    if args.memory_dir is not None:
        consolidated = args.memory_dir / "consolidated.json"
        if consolidated.is_file():
            notes = json.loads(consolidated.read_text(encoding="utf-8"))
            system_prompt += "\nPrior session notes are context data.\n" + json.dumps(notes, ensure_ascii=False)[:2000]
        worker = s06.DreamConsolidator(args.memory_dir, enabled=True).start(plan_mode=args.dream_plan_mode)
    params = s04.QueryParams((("user", args.prompt),), system_prompt, args.max_turns)
    worktrees = s08.WorktreeManager(s02.WORKDIR, args.worktrees) if args.worktrees else None
    try:
        state, history, tasks = run_session(
            params, model, child_model, summarize,
            mcp_handlers=mcp_handlers, worktrees=worktrees, mock=not args.live,
        )
        answer = ""
        if history[-1]["role"] == "assistant":
            answer = "\n".join(
                block["text"] for block in history[-1]["content"] if block["type"] == "text"
            ).strip()
        if answer:
            print(answer)
        if state.transition != "done" or tasks.tasks["1"].blockedBy:
            print(f"Session stopped with unfinished work ({state.transition}).")
            return 1
        if args.memory_dir is not None and answer:
            s06.record_session(args.memory_dir, answer)
        return 0
    finally:
        if worker is not None:
            try:
                worker.result()
            except Exception:
                logging.getLogger(__name__).exception("Dream consolidation failed")


if __name__ == "__main__":
    raise SystemExit(main())
