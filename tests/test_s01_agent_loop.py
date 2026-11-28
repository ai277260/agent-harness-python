import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from s01_agent_loop import code


def test_mock_conversation_passes_tool_result_to_model():
    params = code.QueryParams((("user", "Say hello"),), "Use Bash.", 4)
    commands = []

    def fake_bash(command):
        commands.append(command)
        return "hello from bash", False

    state, messages = code.agent_loop(params, code.mock_model, fake_bash)

    assert commands == ["printf 'hello from bash\\n'"]
    assert state == code.QueryState(2, "done")
    assert messages[2]["content"] == [{
        "type": "tool_result", "tool_use_id": "mock-1",
        "content": "hello from bash", "is_error": False,
    }]
    assert messages[3]["content"][0]["text"] == "Mock received tool_result: hello from bash"
    assert params.messages == (("user", "Say hello"),)
    with pytest.raises(FrozenInstanceError):
        params.max_turns = 9


def test_turn_limit_preserves_the_last_tool_result():
    params = code.QueryParams((("user", "Say hello"),), "Use Bash.", 1)

    state, messages = code.agent_loop(params, code.mock_model, lambda command: ("failure", True))

    assert state == code.QueryState(1, "max_turns")
    assert messages[-1]["content"][0]["is_error"] is True
    assert messages[-1]["content"][0]["content"] == "failure"


def test_non_tool_stop_reasons_do_not_execute_tools():
    params = code.QueryParams((("user", "Say hello"),), "Use Bash.", 3)

    def incomplete_reply(system_prompt, messages):
        _, content = code.mock_model(system_prompt, messages)
        return "max_tokens", content

    def unexpected_bash(command):
        pytest.fail(f"Executed an incomplete tool call: {command}")

    state, _ = code.agent_loop(params, incomplete_reply, unexpected_bash)

    assert state == code.QueryState(1, "model_stopped")


def test_bash_uses_subprocess_and_reports_failure(monkeypatch):
    monkeypatch.setenv("BASH_PATH", "test-bash")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    def fake_run(args, **kwargs):
        assert args == ["test-bash", "-c", "exit 7"]
        assert "OPENAI_API_KEY" not in kwargs["env"]
        assert kwargs["timeout"] == 30
        return subprocess.CompletedProcess(args, 7, "", "test error\n")

    monkeypatch.setattr(code.subprocess, "run", fake_run)

    assert code.run_bash("exit 7") == ("Exit code 7\ntest error", True)


def test_mock_cli(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    entrypoint = Path(__file__).resolve().parents[1] / "s01_agent_loop" / "code.py"

    result = subprocess.run(
        [sys.executable, str(entrypoint), "--mock"], capture_output=True, text=True, check=True,
    )

    assert "Mock received tool_result: [simulated bash]" in result.stdout
