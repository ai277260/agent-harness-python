import json

import pytest

from s01_agent_loop import code as s01
from s03_todo_write import code


def test_mock_plans_and_moves_task_through_all_statuses():
    params = code.QueryParams((("user", "Plan the work"),), "Plan first.", 5)
    state, history = code.agent_loop(params, code.mock_model, tool_handlers={})

    assert state.transition == "done"
    assert state.turn_count == 4
    snapshots = [json.loads(message["content"][0]["content"])[0] for message in history[2:-1:2]]
    assert [task["status"] for task in snapshots] == ["pending", "in_progress", "completed"]
    assert {task["id"] for task in snapshots} == {"task-1"}
    assert all(len(message["content"]) == 1 for message in history[2:-1:2])
    assert "completed" in history[-1]["content"][0]["text"]


def test_reminder_counts_rounds_and_resets_after_todo_write():
    params = code.QueryParams((("user", "Work on the task"),), "Plan first.", 17)
    observed = []

    def call_model(_prompt, messages):
        turn = len(observed) + 1
        observed.append(messages[-1]["content"])
        if turn == 16:
            return "end_turn", [{"type": "text", "text": "Done."}]
        if turn == 6:
            return "tool_use", [{
                "type": "tool_use", "id": f"{turn}-todo", "name": "todo_write",
                "input": {"items": []},
            }]
        return "tool_use", [
            {"type": "tool_use", "id": f"{turn}-{i}", "name": "bash", "input": {"command": "pwd"}}
            for i in range(2)
        ]

    state, history = code.agent_loop(params, call_model, {"bash": lambda command: ("/work", False)})
    assert state.transition == "done"
    reminder = {"type": "text", "text": code.REMINDER}
    reminder_rounds = [turn for turn, feedback in enumerate(observed[1:], 1) if reminder in feedback]
    assert reminder_rounds == [3, 9, 12, 15]
    assert [block["type"] for block in observed[3]] == ["tool_result", "tool_result", "text"]
    openai_history = s01.openai_messages(params.system_prompt, history)
    index = openai_history.index({"role": "user", "content": code.REMINDER})
    assert [entry["tool_call_id"] for entry in openai_history[index - 2:index]] == ["3-0", "3-1"]


def test_invalid_snapshot_leaves_previous_plan_intact():
    todos = code.TodoList()
    item = {"id": "task-1", "content": "Do work", "status": "pending"}
    todos.write([item])
    item["status"] = "invalid"
    with pytest.raises(ValueError, match="status"):
        todos.write([item])
    assert todos.items[0]["status"] == "pending"
    assert code.TodoList().items == []
