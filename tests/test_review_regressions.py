from pathlib import Path

import pytest

import harness_io
from s01_agent_loop.code import QueryParams


def test_query_params_freeze_caller_owned_message_lists():
    messages = [["user", "Original prompt"]]
    params = QueryParams(messages, "System prompt", 1)
    messages[0][1] = "Modified"
    messages.append(["user", "Extra input"])

    assert params.messages == (("user", "Original prompt"),)


@pytest.mark.parametrize("message, error", [
    ("ab", "pair"),
    (("user",), "pair"),
    (("user", "prompt", "extra"), "pair"),
    ((None, "prompt"), "role"),
    (("system", "prompt"), "role"),
    (("user", {}), "content"),
])
def test_query_params_reject_malformed_messages(message, error):
    with pytest.raises(ValueError, match=error):
        QueryParams((message,), "System prompt", 1)


def test_atomic_write_preserves_destination_if_replace_fails(monkeypatch):
    target = Path("memory/MEMORY.md")
    files = {target: "Old index"}

    def write_text(path, text, **kwargs):
        files[path] = text

    def replace(source, destination):
        assert source.parent == destination.parent
        assert files[source] == "New index"
        assert destination == target
        raise PermissionError("mock replacement failure")

    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(Path, "unlink", lambda path, **kwargs: files.pop(path, None))
    monkeypatch.setattr(harness_io.os, "replace", replace)

    with pytest.raises(PermissionError):
        harness_io.atomic_write_text(target, "New index")
    assert files == {target: "Old index"}
