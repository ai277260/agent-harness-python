import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from s02_tool_dispatch import code as dispatch
from s08_mcp_worktree import code


def test_config_discovers_and_dispatches_mock_mcp_tool(monkeypatch):
    config = {"mcpServers": {"demo": {"type": "mock", "tools": [{
        "name": "hello", "description": "Greet", "response": "Hello from MCP",
    }]}}}
    monkeypatch.setattr(Path, "read_text", Mock(return_value=json.dumps(config)))
    schemas, handlers = code.load_mcp_tools(Path("mock.json"))
    name = "mcp__demo__hello"

    assert [schema["name"] for schema in schemas] == [name]
    result = dispatch.dispatch_tools([{"id": "mcp-1", "name": name, "input": {}}], handlers)
    assert result[0]["content"] == "Hello from MCP"
    assert result[0]["is_error"] is False


def test_parallel_worktree_tasks_write_to_distinct_directories(tmp_path, monkeypatch):
    repository = tmp_path / "repository"
    repository.mkdir()
    root = code.Worktree(repository)
    root.run(["git", "init", "-q"])
    root.run([
        "git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={tmp_path / 'no-hooks'}",
        "commit", "-qm", "Initial commit", "--allow-empty",
    ])
    manager = code.WorktreeManager(repository, tmp_path / "worktrees")

    def execute(task_id):
        worktree = manager.create(task_id)
        worktree.run([
            sys.executable, "-c",
            "from pathlib import Path; import sys; Path('output.txt').write_text(sys.argv[1])",
            task_id,
        ])
        return worktree

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(execute, ("first", "second"))

    assert first.path != second.path
    first_tools = first.tool_handlers()
    assert first_tools["read_file"]("output.txt") == ("first", False)
    assert second.tool_handlers()["read_file"]("output.txt") == ("second", False)
    assert not (repository / "output.txt").exists()
    with pytest.raises(ValueError, match="workspace"):
        first_tools["read_file"](str(second.path / "output.txt"))

    mock_bash = Mock(return_value=("ok", False))
    monkeypatch.setattr(dispatch.s01, "run_bash", mock_bash)
    assert first_tools["bash"]("pwd") == ("ok", False)
    mock_bash.assert_called_once_with("pwd", cwd=first.path, output_limit=None)
