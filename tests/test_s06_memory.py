import json
import os
from concurrent.futures import Future
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from s06_memory import code


@pytest.fixture
def dream(monkeypatch):
    dream = code.DreamConsolidator(Path("mock-memory"), enabled=True, clock=lambda: 100_000)
    files = [Mock(name=f"file-{index}") for index in range(5)]
    for index, path in enumerate(files):
        path.name = f"session-{index}.json"
    monkeypatch.setattr(dream, "_memory_files", Mock(return_value=files))
    monkeypatch.setattr(dream, "_elapsed", Mock(return_value=True))
    monkeypatch.setattr(dream, "_mark", Mock())
    monkeypatch.setattr(dream, "_acquire_lock", Mock(return_value=nullcontext(True)))
    return dream


@pytest.mark.parametrize("gate", ["enabled", "files", "plan", "24-hours", "10-minutes", "sessions", "pid"])
def test_any_closed_gate_prevents_consolidation(dream, gate):
    dream.orient = Mock()
    if gate == "enabled":
        dream.enabled = False
    elif gate == "files":
        dream._memory_files.return_value = []
    elif gate == "24-hours":
        dream._elapsed.side_effect = lambda marker, *args: marker != ".last_consolidation"
    elif gate == "10-minutes":
        dream._elapsed.side_effect = lambda marker, *args: marker != ".last_scan"
    elif gate == "sessions":
        dream._memory_files.return_value.pop()
    elif gate == "pid":
        dream._acquire_lock.return_value = nullcontext(False)

    assert dream.run_once(plan_mode=gate == "plan") is False
    dream.orient.assert_not_called()
    if gate in {"enabled", "plan", "24-hours", "10-minutes", "pid"}:
        dream._memory_files.assert_not_called()
    if gate == "sessions":
        dream._mark.assert_called_once_with(".last_scan", 100_000)
    else:
        dream._mark.assert_not_called()


def test_open_gates_run_four_phases_in_order(dream):
    phases = Mock()
    dream.orient = phases.orient
    dream.gather = phases.gather
    dream.consolidate = phases.consolidate
    dream.prune = phases.prune

    assert dream.run_once()
    assert [call[0] for call in phases.method_calls] == ["orient", "gather", "consolidate", "prune"]
    dream.gather.assert_called_once_with(dream.orient.return_value)
    dream.consolidate.assert_called_once_with(dream.gather.return_value, 100_000)
    dream.prune.assert_called_once_with(dream.consolidate.return_value)
    assert [call.args for call in dream._mark.call_args_list] == [(".last_scan", 100_000), (".last_consolidation", 100_000)]


def test_consolidate_deduplicates_and_drops_expired_memory(dream, monkeypatch):
    writer = Mock()
    monkeypatch.setattr(code, "write_json", writer)
    merged = dream.consolidate([
        {"text": "  Shared   note", "expires_at": 100_001},
        {"text": "shared note"},
        {"text": "Expired", "expires_at": 100_000},
    ], 100_000)
    assert merged == [{"text": "shared note", "expires_at": None}]
    writer.assert_called_once_with(dream.directory / "consolidated.json", merged)


def test_prune_caps_index_at_200_lines(dream, monkeypatch):
    writer = Mock()
    monkeypatch.setattr(code, "atomic_write_text", writer)
    dream.prune([{"text": str(index)} for index in range(250)])
    assert len(writer.call_args.args[1].splitlines()) == 200


def test_reclaims_dead_pid_and_keeps_exclusive_lock(tmp_path, monkeypatch, caplog):
    dream = code.DreamConsolidator(tmp_path, enabled=True)
    dream.lock_path.write_text("12345", encoding="utf-8")
    probe = Mock(side_effect=lambda pid: 200.0 if pid == os.getpid() else None)
    monkeypatch.setattr(code, "_process_start_time", probe)

    with dream._acquire_lock() as acquired:
        assert acquired
        assert json.loads(dream.lock_path.read_text(encoding="utf-8")) == {
            "pid": os.getpid(), "started_at": 200.0,
        }
        assert [call.args for call in probe.call_args_list] == [(12345,), (os.getpid(),)]
        with code.DreamConsolidator(tmp_path)._acquire_lock() as second:
            assert not second
    assert not dream.lock_path.exists()
    assert "Recovered stale dream lock" in caplog.text


@pytest.mark.parametrize("previous", ["12345", '{"pid": 12345, "started_at": 100.0}'])
def test_existing_live_owner_is_left_untouched(tmp_path, monkeypatch, previous):
    dream = code.DreamConsolidator(tmp_path, enabled=True)
    dream.lock_path.write_text(previous, encoding="utf-8")
    monkeypatch.setattr(code, "_process_start_time", Mock(return_value=100.0))

    with dream._acquire_lock() as acquired:
        assert not acquired
    assert dream.lock_path.read_text(encoding="utf-8") == previous


def test_reused_pid_with_different_start_time_is_reclaimed(tmp_path, monkeypatch, caplog):
    dream = code.DreamConsolidator(tmp_path, enabled=True)
    dream.lock_path.write_text('{"pid": 12345, "started_at": 100.0}', encoding="utf-8")
    monkeypatch.setattr(code, "_process_start_time", Mock(return_value=200.0))

    with dream._acquire_lock() as acquired:
        assert acquired
        assert json.loads(dream.lock_path.read_text(encoding="utf-8")) == {
            "pid": os.getpid(), "started_at": 200.0,
        }
    assert "Recovered stale dream lock" in caplog.text


def test_start_future_exposes_background_exception(dream, monkeypatch):
    monkeypatch.setattr(dream, "_memory_files", Mock(side_effect=RuntimeError("scan failed")))
    future = dream.start()

    assert isinstance(future, Future)
    with pytest.raises(RuntimeError, match="scan failed"):
        future.result(timeout=2)
