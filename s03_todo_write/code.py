"""An agent loop with a per-query task list and a planning reminder."""

import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from s02_tool_dispatch import code as s02


QueryParams = s02.QueryParams
TODO_STATUSES = ("pending", "in_progress", "completed")
REMINDER = "Reminder: use todo_write to update the plan and the status of each task."

TODO_SCHEMA = s02.tool_schema("todo_write", "Replace the current task list.", {
    "items": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "content": {"type": "string"},
                "status": {"type": "string", "enum": list(TODO_STATUSES)},
            },
            "required": ["id", "content", "status"],
            "additionalProperties": False,
        },
    },
})
TOOL_SCHEMAS = [*s02.TOOL_SCHEMAS, TODO_SCHEMA]


class TodoList:
    def __init__(self):
        self.items = []

    def write(self, items: list[dict[str, str]]) -> tuple[str, bool]:
        if not isinstance(items, list):
            raise ValueError("items must be a list.")
        updated = []
        ids = set()
        for item in items:
            if not isinstance(item, dict) or set(item) != {"id", "content", "status"}:
                raise ValueError("Each task needs id, content, and status.")
            task_id, content, status = item["id"], item["content"], item["status"]
            if not isinstance(task_id, str) or not task_id.strip() or task_id in ids:
                raise ValueError("Task IDs must be nonempty and unique.")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Task content must be nonempty text.")
            if status not in TODO_STATUSES:
                raise ValueError("Invalid task status.")
            ids.add(task_id)
            updated.append(item.copy())

        self.items = updated
        return json.dumps(self.items, ensure_ascii=False), False


def agent_loop(params: QueryParams, call_model, tool_handlers=None, *, process_results=None):
    todos = TodoList()
    handlers = dict(s02.TOOL_HANDLERS if tool_handlers is None else tool_handlers)
    handlers["todo_write"] = todos.write
    rounds_without_todo = 0

    def handle_tools(calls):
        nonlocal rounds_without_todo
        results = s02.dispatch_tools(calls, handlers)
        if process_results is not None:
            process_results(calls, results)
        if any(call["name"] == "todo_write" for call in calls):
            rounds_without_todo = 0
        else:
            rounds_without_todo += 1
            if rounds_without_todo % 3 == 0:
                results.append({"type": "text", "text": REMINDER})
        return results

    return s02.agent_loop(params, call_model, handle_tools)


def mock_model(_system_prompt, messages):
    round_index = sum(message["role"] == "assistant" for message in messages)
    if round_index == len(TODO_STATUSES):
        snapshot = messages[-1]["content"][0]["content"]
        return "end_turn", [{"type": "text", "text": f"Mock final plan: {snapshot}"}]
    return "tool_use", [{
        "type": "tool_use", "id": f"mock-todo-{round_index}", "name": "todo_write",
        "input": {"items": [{
            "id": "task-1", "content": "Plan the next step", "status": TODO_STATUSES[round_index],
        }]},
    }]


def main() -> int:
    return s02.main(
        description=__doc__, tools=TOOL_SCHEMAS, run_query=agent_loop,
        demo_model=mock_model, demo_query=agent_loop,
        system_prompt="You are a coding assistant. Use todo_write to plan multi-step work and update task status.",
    )


if __name__ == "__main__":
    raise SystemExit(main())
