from unittest.mock import Mock

from s04_subagent import code as s04
from s05_context_compact import code as s05
from s09_comprehensive import code


def test_mock_harness_composes_tools_delegation_and_task_dependencies():
    mcp_handler = Mock(return_value=("demo project", False))
    model = code.demo_model("mcp__demo__info")
    worktrees = Mock()
    params = s04.QueryParams((("user", "Summarize the repository"),), s04.MAIN_PROMPT, 8)

    state, history, tasks = code.run_session(
        params, model, s04.mock_subagent, s05.mock_summary,
        mcp_handlers={"mcp__demo__info": mcp_handler}, worktrees=worktrees, mock=True,
    )

    mcp_handler.assert_called_once_with()
    worktrees.create.assert_called_once_with("2")
    assert state.transition == "done"
    assert history[-1]["content"][0]["text"] == "The project teaches agent harness design."
    assert tasks.tasks["1"].status == tasks.tasks["2"].status == "completed"
    assert not tasks.tasks["1"].blockedBy
    assert not tasks.tasks["2"].blocks
    assert "mock-child-read" not in str(history)
