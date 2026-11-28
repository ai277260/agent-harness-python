from pathlib import Path
from unittest.mock import mock_open, patch

import pytest

from s02_tool_dispatch import code


@pytest.mark.parametrize("candidate", ["../outside.txt", "absolute"])
def test_safe_path_rejects_escape(candidate, monkeypatch, tmp_path):
    monkeypatch.setattr(code, "WORKDIR", tmp_path)
    if candidate == "absolute":
        candidate = tmp_path.with_name(tmp_path.name + "-sibling") / "outside.txt"

    with pytest.raises(ValueError, match="workspace"):
        code.safe_path(candidate)


def test_safe_path_normalizes_relative_and_absolute_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(code, "WORKDIR", tmp_path)
    expected = tmp_path / "notes.txt"
    assert code.safe_path("draft/../notes.txt") == expected
    assert code.safe_path(expected) == expected


def test_safe_path_rejects_resolved_symlink(monkeypatch, tmp_path):
    monkeypatch.setattr(code, "WORKDIR", tmp_path)
    def resolve(path):
        return tmp_path if path == tmp_path else tmp_path.parent / "outside.txt"

    with patch.object(Path, "resolve", autospec=True, side_effect=resolve):
        with pytest.raises(ValueError, match="workspace"):
            code.safe_path("link/outside.txt")


def test_safe_path_resolves_path_objects_from_handler_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    worktree = tmp_path / "checkout"
    expected = worktree / "notes.txt"
    assert code.safe_path(Path("draft/../notes.txt"), workdir=Path("checkout")) == expected
    assert code.safe_path(expected, workdir=worktree) == expected
    with pytest.raises(ValueError, match="workspace"):
        code.safe_path(Path("../notes.txt"), workdir=worktree)


def test_file_handlers_read_write_and_edit(monkeypatch, tmp_path):
    monkeypatch.setattr(code, "WORKDIR", tmp_path)
    opener = mock_open(read_data="before\r\nrest\r\n")
    with patch.object(Path, "open", opener), patch.object(Path, "write_text") as writer:
        assert code.read_file("notes.txt") == ("before\r\nrest\r\n", False)
        assert code.write_file("notes.txt", "after") == ("Wrote notes.txt", False)
        writer.assert_called_once_with("after", encoding="utf-8", newline="")
        writer.reset_mock()
        assert code.edit_file("notes.txt", "before", "after") == ("Edited notes.txt", False)
        writer.assert_called_once_with("after\r\nrest\r\n", encoding="utf-8", newline="")


def test_dispatch_returns_errors_and_keeps_call_ids():
    calls = [
        {"id": "a", "name": "missing", "input": {}},
        {"id": "b", "name": "read_file", "input": {}},
        {"id": "c", "name": "read_file", "input": {"path": "file.txt"}},
    ]
    results = code.dispatch_tools(calls, {"read_file": lambda path: (path, False)})
    assert [result["tool_use_id"] for result in results] == ["a", "b", "c"]
    assert [result["is_error"] for result in results] == [True, True, False]
    assert results[2]["content"] == "file.txt"
    assert set(code.TOOL_HANDLERS) == {tool["name"] for tool in code.TOOL_SCHEMAS}


def test_loop_feeds_dispatched_result_to_mock_model():
    params = code.QueryParams((("user", "Read README.md"),), "Use file tools.", 2)
    state, history = code.agent_loop(
        params, code.mock_model,
        lambda calls: code.dispatch_tools(calls, {"read_file": code.mock_read_file}),
    )
    assert state == code.QueryState(2, "done")
    assert history[2]["content"][0]["tool_use_id"] == "mock-read"
    assert history[-1]["content"][0]["text"].endswith("[simulated read_file] README.md")
