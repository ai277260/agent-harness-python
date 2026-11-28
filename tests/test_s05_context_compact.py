import json
from pathlib import Path
from unittest.mock import Mock

import pytest

import harness_io

from s05_context_compact import code


@pytest.fixture
def disk(monkeypatch):
    files = {}

    def write_text(path, text, **kwargs):
        files[path] = text
        return len(text)

    def replace(source, destination):
        assert source.parent == destination.parent
        files[destination] = files.pop(source)

    monkeypatch.setattr(harness_io.os, "replace", replace)
    monkeypatch.setattr(Path, "unlink", lambda path, **kwargs: files.pop(path, None))
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(Path, "exists", lambda path: path in files)
    return files


def test_large_output_is_persisted_in_full(disk):
    directory = Path("mock-results")
    at_limit = "a" * 30_000
    assert code.persist_large_output(at_limit, directory) == at_limit
    assert not disk

    output = "字" * 30_000 + "\n"
    preview = code.persist_large_output(output, directory)
    path, saved = next(iter(disk.items()))

    assert path.parent == directory
    assert saved == output
    assert preview.split("\n\n")[0] == output[:2_000]
    assert str(path) in preview


def feedback(*texts):
    return {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": text, "content": text, "is_error": False}
        for text in texts
    ]}


def test_micro_compact_keeps_only_three_results_across_turns():
    first = feedback("one", "two")
    first["content"].append({"type": "text", "text": "Keep this reminder"})
    messages = [first, feedback("three", "four", "five")]
    compacted = code.micro_compact(messages)

    assert [block["content"] for block in compacted[0]["content"][:2]] == [code.COMPACTED_RESULT] * 2
    assert [block["tool_use_id"] for block in compacted[0]["content"][:2]] == ["one", "two"]
    assert compacted[0]["content"][-1] == first["content"][-1]
    assert compacted[1] == messages[1]
    assert messages[0]["content"][0]["content"] == "one"


def test_compact_history_archives_before_summary_and_replaces_messages(disk):
    messages = [{"role": "user", "content": "Original goal"}, feedback("old", "two", "three", "four")]
    original = json.loads(json.dumps(messages))
    directory = Path("mock-transcripts")

    def summarize(system_prompt, history):
        assert system_prompt == code.SUMMARY_PROMPT
        path = next(iter(disk))
        assert path.exists()
        assert path.parent == directory
        assert json.loads(disk[path]) == original
        assert code.COMPACTED_RESULT in history[0]["content"]
        return "end_turn", [{"type": "text", "text": "Continue with the remaining work."}]

    code.compact_history(messages, summarize, ["src/main.py"], directory, summary_history=code.micro_compact(messages))

    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert "Continue with the remaining work." in messages[0]["content"]
    assert "recent_files (re-read as needed):\n- src/main.py" in messages[0]["content"]
    assert next(iter(disk)).exists()


def test_agent_compacts_and_keeps_recent_files_in_lru_order(disk, tmp_path):
    paths = ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt", "a.txt", "f.txt"]
    snapshots = []

    def model(system_prompt, messages):
        turn = len(snapshots)
        snapshots.append(messages.copy())
        if turn == len(paths):
            return "end_turn", [{"type": "text", "text": "Finished."}]
        return "tool_use", [{
            "type": "tool_use", "id": str(turn), "name": "read_file",
            "input": {"path": paths[turn]},
        }]

    calls = []

    def read_file(path):
        calls.append(path)
        if len(calls) == 1:
            return "A" * 30_001, False
        return ("B" * 5_000 if path == "f.txt" else "small-result"), False

    params = code.QueryParams((("user", "Review files"),), "Work on the project.", 9)
    state, history = code.agent_loop(
        params, model, None, lambda *_: ("end_turn", [{"type": "text", "text": "Reviewed files."}]),
        {"read_file": code.s02.WorkspaceFileHandler(read_file, tmp_path)}, tool_results_dir=Path("results"),
        transcripts_dir=Path("transcripts"), context_char_limit=4_000,
    )

    assert state.transition == "done"
    assert len(history) == 2
    assert len(snapshots[-1]) == 1
    summary = snapshots[-1][0]["content"]
    recent_lines = summary.split("recent_files (re-read as needed):\n")[1].split("\n\n")[0].splitlines()
    assert recent_lines == [
        f"- {(tmp_path / name).as_posix()}" for name in ["f.txt", "a.txt", "e.txt", "d.txt", "c.txt"]
    ]
    assert len(disk) == 2
    transcript = json.loads(next(text for path, text in disk.items() if path.suffix == ".json"))
    assert "small-result" in transcript[4]["content"][0]["content"]
    assert code.COMPACTED_RESULT not in json.dumps(transcript)


def test_failed_summary_stays_at_level_two_for_remaining_turns(disk, caplog):
    summarize = Mock(side_effect=RuntimeError("summary backend unavailable"))

    def model(_system, messages):
        if len(messages) == 1:
            return "tool_use", [
                {"type": "tool_use", "id": str(index), "name": "bash", "input": {"command": str(index)}}
                for index in range(4)
            ]
        results = [
            block["content"]
            for message in messages if message["role"] == "user" and isinstance(message["content"], list)
            for block in message["content"] if block["type"] == "tool_result"
        ]
        if len(results) == 4:
            assert results == [code.COMPACTED_RESULT, "1", "2", "3"]
            return "tool_use", [{
                "type": "tool_use", "id": "4", "name": "bash", "input": {"command": "4"},
            }]
        assert results == [code.COMPACTED_RESULT, code.COMPACTED_RESULT, "2", "3", "4"]
        return "end_turn", [{"type": "text", "text": "Finished."}]

    params = code.QueryParams((("user", "Review files"),), "Work on the project.", 3)
    state, history = code.agent_loop(
        params, model, None, summarize, {"bash": lambda command: (command, False)},
        context_char_limit=1, transcripts_dir=Path("transcripts"),
    )
    assert state.transition == "done"
    assert history[-1]["content"][0]["text"] == "Finished."
    assert "Context summary failed" in caplog.text
    summarize.assert_called_once()
    assert len(disk) == 1
    transcript = json.loads(next(iter(disk.values())))
    assert [block["content"] for block in transcript[-1]["content"]] == ["0", "1", "2", "3"]
