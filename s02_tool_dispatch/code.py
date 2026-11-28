"""An agent loop with Bash and workspace file tools."""

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from s01_agent_loop import code as s01


WORKDIR = Path.cwd().resolve()
QueryParams = s01.QueryParams
QueryState = s01.QueryState


def safe_path(p: str | Path, *, workdir: Path | None = None) -> Path:
    root = Path(WORKDIR if workdir is None else workdir).resolve()
    path = (root / Path(p)).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path must stay inside the workspace.")
    return path


def read_file(path: str, *, workdir=None) -> tuple[str, bool]:
    with safe_path(path, workdir=workdir).open(encoding="utf-8", newline="") as file:
        return file.read(), False


def write_file(path: str, content: str, *, workdir=None) -> tuple[str, bool]:
    safe_path(path, workdir=workdir).write_text(content, encoding="utf-8", newline="")
    return f"Wrote {path}", False


def edit_file(path: str, old_text: str, new_text: str, *, workdir=None) -> tuple[str, bool]:
    if not old_text:
        raise ValueError("old_text must be nonempty.")
    target = safe_path(path, workdir=workdir)
    with target.open(encoding="utf-8", newline="") as file:
        content = file.read()
    index = content.find(old_text)
    if index < 0 or content.find(old_text, index + 1) >= 0:
        raise ValueError("old_text must occur exactly once.")
    target.write_text(content.replace(old_text, new_text, 1), encoding="utf-8", newline="")
    return f"Edited {path}", False


@dataclass(frozen=True)
class WorkspaceFileHandler:
    execute: Callable[..., tuple[str, bool]]
    workdir: Path | None = None

    def __call__(self, *args, **arguments):
        return self.execute(*args, **arguments)

    def resolve_path(self, path):
        return safe_path(path, workdir=self.workdir)


def file_handlers(workdir=None):
    return {
        "read_file": WorkspaceFileHandler(lambda path: read_file(path, workdir=workdir), workdir),
        "write_file": WorkspaceFileHandler(
            lambda path, content: write_file(path, content, workdir=workdir), workdir,
        ),
        "edit_file": WorkspaceFileHandler(
            lambda path, old_text, new_text: edit_file(path, old_text, new_text, workdir=workdir), workdir,
        ),
    }


def bash_handler(*, cwd=None, output_limit=8000):
    def bash(command):
        return s01.run_bash(command, cwd=cwd, output_limit=output_limit)

    return bash


TOOL_HANDLERS = {"bash": bash_handler(), **file_handlers()}


def tool_schema(name, description, properties):
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False,
        },
    }


TOOL_SCHEMAS = [
    s01.BASH_TOOL,
    tool_schema("read_file", "Read a UTF-8 file inside the workspace.",
                {"path": {"type": "string"}}),
    tool_schema("write_file", "Create or overwrite a UTF-8 file inside the workspace.",
                {"path": {"type": "string"}, "content": {"type": "string"}}),
    tool_schema("edit_file", "Replace one exact occurrence of old_text in a UTF-8 file.",
                {"path": {"type": "string"}, "old_text": {"type": "string"},
                 "new_text": {"type": "string"}}),
]


def dispatch_tools(calls, handlers=None):
    handlers = TOOL_HANDLERS if handlers is None else handlers
    results = []
    for call in calls:
        handler = handlers.get(call["name"])
        try:
            if handler is None:
                raise ValueError(f"Unknown tool: {call['name']}")
            output, is_error = handler(**call["input"])
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            output, is_error = str(error), True
        results.append({
            "type": "tool_result", "tool_use_id": call["id"],
            "content": output, "is_error": is_error,
        })
    return results


def agent_loop(params: QueryParams, call_model, handle_tools=dispatch_tools):
    messages = [{"role": role, "content": text} for role, text in params.messages]
    state = QueryState()
    while state.turn_count < params.max_turns:
        stop_reason, content = call_model(params.system_prompt, messages)
        state.turn_count += 1
        messages.append({"role": "assistant", "content": content})
        calls = [block for block in content if block["type"] == "tool_use"]
        if stop_reason != "tool_use" or not calls:
            state.transition = "done" if stop_reason == "end_turn" and not calls else "model_stopped"
            return state, messages

        messages.append({"role": "user", "content": handle_tools(calls)})

    state.transition = "max_turns"
    return state, messages


def mock_model(_system_prompt, messages):
    if isinstance(messages[-1]["content"], str):
        return "tool_use", [{
            "type": "tool_use", "id": "mock-read", "name": "read_file",
            "input": {"path": "README.md"},
        }]
    result = messages[-1]["content"][0]["content"]
    return "end_turn", [{"type": "text", "text": f"Mock received tool_result: {result}"}]


def mock_read_file(path):
    return f"[simulated read_file] {path}", False


def mock_query(params, model):
    def handle_tools(calls):
        return dispatch_tools(calls, {"read_file": mock_read_file})

    return agent_loop(params, model, handle_tools)


def main(
    *, description=__doc__, tools=TOOL_SCHEMAS, run_query=agent_loop,
    demo_model=mock_model, demo_query=mock_query,
    system_prompt="You are a coding assistant. Prefer file tools for workspace files.",
) -> int:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("prompt", nargs="?", default="Read README.md and summarize it.")
    parser.add_argument("--mock", action="store_true", help="simulate the model and tool calls")
    parser.add_argument("--model", help="override the provider's default model")
    parser.add_argument("--max-turns", type=int, default=8)
    args = parser.parse_args()
    if args.max_turns < 1:
        parser.error("--max-turns must be at least 1")

    if args.mock:
        call_model = demo_model
        run_query = demo_query
    elif os.getenv("ANTHROPIC_API_KEY"):
        from anthropic import Anthropic

        call_model = s01.anthropic_model(Anthropic(), args.model or "claude-sonnet-4-6", tools)
    elif os.getenv("OPENAI_API_KEY"):
        from openai import OpenAI

        call_model = s01.openai_model(OpenAI(), args.model or "gpt-4.1-mini", tools)
    else:
        parser.error("Set ANTHROPIC_API_KEY or OPENAI_API_KEY, or use --mock.")

    params = QueryParams((("user", args.prompt),), system_prompt, args.max_turns)
    state, messages = run_query(params, call_model)
    if messages[-1]["role"] == "assistant":
        for block in messages[-1]["content"]:
            if block["type"] == "text":
                print(block["text"])
    if state.transition != "done":
        print(f"Stopped after {state.turn_count} model calls ({state.transition}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
