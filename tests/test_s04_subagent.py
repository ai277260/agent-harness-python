from s04_subagent import code


def test_task_isolates_child_history_and_returns_only_summary():
    params = code.QueryParams((("user", "Private parent context"),), code.MAIN_PROMPT, 4)
    parent_lists = []
    child_lists = []

    def parent(system_prompt, messages):
        assert system_prompt == code.MAIN_PROMPT
        parent_lists.append(messages)
        if len(parent_lists) == 1:
            return "tool_use", [{
                "type": "tool_use", "id": "task-1", "name": "task",
                "input": {"prompt": "Check the project."},
            }]
        assert messages[-1]["content"] == [{
            "type": "tool_result", "tool_use_id": "task-1",
            "content": "Project reviewed.", "is_error": False,
        }]
        return "end_turn", [{"type": "text", "text": "Done."}]

    def child(system_prompt, messages):
        assert system_prompt == code.SUBAGENT_PROMPT
        child_lists.append(messages)
        assert messages is not parent_lists[0]
        assert messages[0] == {"role": "user", "content": "Check the project."}
        assert "Private parent context" not in str(messages)
        if len(child_lists) == 1:
            assert len(messages) == 1
            return "tool_use", [{
                "type": "tool_use", "id": "child-1", "name": "read_file",
                "input": {"path": "private.txt"},
            }]
        assert messages[-1]["content"][0]["content"] == "Raw child tool output"
        return "end_turn", [{"type": "text", "text": "Project reviewed."}]

    state, history = code.agent_loop(
        params, parent, child, {"read_file": lambda path: ("Raw child tool output", False)},
    )

    assert state.transition == "done"
    assert len(parent_lists) == len(child_lists) == 2
    assert len(history) == 4
    assert "Raw child tool output" not in str(history)
    assert "child-1" not in str(history)
