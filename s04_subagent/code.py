"""Delegate a bounded coding task without sharing its conversation."""

import sys
from functools import partial
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from s02_tool_dispatch import code as s02
from s03_todo_write import code as s03


QueryParams = s02.QueryParams
MAIN_PROMPT = "You are a coding agent. Use task to delegate focused coding work and use todo_write to track progress."
SUBAGENT_PROMPT = "You are a coding subagent. Complete only the assigned task, then return a concise summary of the outcome."
SUBAGENT_MAX_TURNS = 4
TASK_SCHEMA = s02.tool_schema("task", "Delegate a focused coding task and receive a summary.", {
    "prompt": {"type": "string"},
})
TOOL_SCHEMAS = [*s03.TOOL_SCHEMAS, TASK_SCHEMA]


def spawn_subagent(prompt, call_model, tool_handlers):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("The task prompt must be nonempty text.")

    params = QueryParams((("user", prompt),), SUBAGENT_PROMPT, SUBAGENT_MAX_TURNS)
    state, messages = s02.agent_loop(
        params, call_model, lambda calls: s02.dispatch_tools(calls, tool_handlers),
    )
    if state.transition != "done":
        return f"Subagent stopped without a summary ({state.transition}).", True
    summary = "\n".join(
        block["text"] for block in messages[-1]["content"] if block["type"] == "text"
    ).strip()
    if not summary:
        return "Subagent returned an empty summary.", True
    return summary, False


def agent_loop(
    params: QueryParams, call_model, call_subagent, tool_handlers=None, *,
    process_results=None, task_handler=None,
):
    handlers = dict(s02.TOOL_HANDLERS if tool_handlers is None else tool_handlers)
    if task_handler is None:
        child_handlers = {name: handlers[name] for name in s02.TOOL_HANDLERS if name in handlers}
        task_handler = partial(spawn_subagent, call_model=call_subagent, tool_handlers=child_handlers)
    handlers["task"] = task_handler
    return s03.agent_loop(params, call_model, handlers, process_results=process_results)


def mock_model(_system_prompt, messages):
    if isinstance(messages[-1]["content"], str):
        return "tool_use", [{
            "type": "tool_use", "id": "mock-task", "name": "task",
            "input": {"prompt": "Read README.md and identify its topic."},
        }]
    summary = messages[-1]["content"][0]["content"]
    return "end_turn", [{"type": "text", "text": f"Mock received subagent summary: {summary}"}]


def mock_subagent(_system_prompt, messages):
    if isinstance(messages[-1]["content"], str):
        return "tool_use", [{
            "type": "tool_use", "id": "mock-child-read", "name": "read_file",
            "input": {"path": "README.md"},
        }]
    return "end_turn", [{"type": "text", "text": "The project teaches agent harness design."}]


def mock_query(params, model):
    return agent_loop(params, model, mock_subagent, {"read_file": s02.mock_read_file})


def run_query(params, model):
    return agent_loop(params, model, partial(model, tools=s02.TOOL_SCHEMAS))


def main() -> int:
    return s02.main(
        description=__doc__, tools=TOOL_SCHEMAS, run_query=run_query,
        demo_model=mock_model, demo_query=mock_query, system_prompt=MAIN_PROMPT,
    )


if __name__ == "__main__":
    raise SystemExit(main())
