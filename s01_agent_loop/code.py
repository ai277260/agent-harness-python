"""A bounded ReAct loop with a single Bash tool."""

import argparse
import json
import os
import subprocess
from dataclasses import dataclass
from typing import Literal


BASH_TOOL = {
    "name": "bash",
    "description": "Run a Bash command in the current working directory.",
    "input_schema": {
        "type": "object",
        "properties": {"command": {"type": "string"}},
        "required": ["command"],
        "additionalProperties": False,
    },
}


@dataclass(frozen=True)
class QueryParams:
    messages: tuple[tuple[str, str], ...]
    system_prompt: str
    max_turns: int

    def __post_init__(self):
        messages = []
        for index, message in enumerate(self.messages):
            if not isinstance(message, (tuple, list)) or len(message) != 2:
                raise ValueError(f"Message {index} must be a (role, content) pair.")
            role, content = message
            if not isinstance(role, str) or role not in ("user", "assistant"):
                raise ValueError(f"Message {index} role must be 'user' or 'assistant'.")
            if not isinstance(content, str):
                raise ValueError(f"Message {index} content must be a string.")
            messages.append((role, content))
        object.__setattr__(self, "messages", tuple(messages))


@dataclass
class QueryState:
    turn_count: int = 0
    transition: Literal["call_model", "done", "max_turns", "model_stopped"] = "call_model"


def run_bash(command: str, *, output_limit: int | None = 8000, cwd=None) -> tuple[str, bool]:
    bash = os.getenv("BASH_PATH", "bash")
    env = os.environ.copy()
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        env.pop(key, None)
    try:
        result = subprocess.run(
            [bash, "-c", command], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except subprocess.TimeoutExpired:
        return "Bash timed out after 30 seconds.", True
    except (OSError, ValueError) as error:
        return f"Could not run Bash: {error}", True
    output = "\n".join(part.rstrip() for part in (result.stdout, result.stderr) if part)
    output = output[:output_limit]
    if result.returncode:
        return f"Exit code {result.returncode}\n{output}", True
    return output or "(no output)", False


def agent_loop(params: QueryParams, call_model, execute_bash=run_bash):
    messages = [{"role": role, "content": text} for role, text in params.messages]
    state = QueryState()
    while state.turn_count < params.max_turns:
        stop_reason, content = call_model(params.system_prompt, messages)
        state.turn_count += 1
        messages.append({"role": "assistant", "content": content})
        calls = [block for block in content if block["type"] == "tool_use"]
        if stop_reason != "tool_use" or not calls:
            state.transition = "done" if stop_reason == "end_turn" and not calls else "model_stopped"
            return state, messages

        results = []
        for call in calls:
            command = call["input"].get("command")
            if call["name"] == "bash" and isinstance(command, str):
                output, is_error = execute_bash(command)
            else:
                output, is_error = "Expected bash with a string command.", True
            results.append({
                "type": "tool_result", "tool_use_id": call["id"],
                "content": output, "is_error": is_error,
            })
        messages.append({"role": "user", "content": results})

    state.transition = "max_turns"
    return state, messages


def anthropic_model(client, model, tools=(BASH_TOOL,)):
    def call_model(system_prompt, messages, *, tools=tools):
        tool_options = {"tools": list(tools)} if tools else {}
        reply = client.messages.create(
            model=model, system=system_prompt, messages=messages,
            max_tokens=2048, **tool_options,
        )
        return reply.stop_reason, [
            block.model_dump(exclude_none=True) for block in reply.content
        ]

    return call_model


def openai_messages(system_prompt, messages):
    history = [{"role": "system", "content": system_prompt}]
    for message in messages:
        content = message["content"]
        if isinstance(content, str):
            history.append(message)
        elif message["role"] == "assistant":
            item = {
                "role": "assistant",
                "content": "\n".join(block["text"] for block in content if block["type"] == "text"),
            }
            calls = [
                {"id": block["id"], "type": "function", "function": {
                    "name": block["name"], "arguments": json.dumps(block["input"]),
                }}
                for block in content if block["type"] == "tool_use"
            ]
            if calls:
                item["tool_calls"] = calls
            history.append(item)
        else:
            history.extend(
                {"role": "tool", "tool_call_id": block["tool_use_id"], "content": block["content"]}
                for block in content if block["type"] == "tool_result"
            )
            text = "\n".join(block["text"] for block in content if block["type"] == "text")
            if text:
                history.append({"role": "user", "content": text})
    return history


def openai_model(client, model, tools=(BASH_TOOL,)):
    def call_model(system_prompt, messages, *, tools=tools):
        functions = [
            {"type": "function", "function": {
                "name": tool["name"], "description": tool["description"],
                "parameters": tool["input_schema"],
            }}
            for tool in tools
        ]
        tool_options = {"tools": functions} if functions else {}
        reply = client.chat.completions.create(
            model=model, messages=openai_messages(system_prompt, messages), **tool_options,
        ).choices[0]
        content = []
        if reply.message.content:
            content.append({"type": "text", "text": reply.message.content})
        for call in reply.message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments)
            except json.JSONDecodeError:
                arguments = {}
            content.append({
                "type": "tool_use", "id": call.id, "name": call.function.name,
                "input": arguments if isinstance(arguments, dict) else {},
            })
        stop_reasons = {"stop": "end_turn", "tool_calls": "tool_use"}
        return stop_reasons.get(reply.finish_reason, reply.finish_reason), content

    return call_model


def mock_model(_system_prompt, messages):
    if isinstance(messages[-1]["content"], str):
        return "tool_use", [{
            "type": "tool_use", "id": "mock-1", "name": "bash",
            "input": {"command": "printf 'hello from bash\\n'"},
        }]
    output = messages[-1]["content"][0]["content"]
    return "end_turn", [{"type": "text", "text": f"Mock received tool_result: {output}"}]


def mock_bash(command):
    return f"[simulated bash] {command}", False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?", default="Run a Bash command that prints hello.")
    parser.add_argument("--mock", action="store_true", help="simulate the model and Bash")
    parser.add_argument("--model", help="override the provider's default model")
    parser.add_argument("--max-turns", type=int, default=8)
    args = parser.parse_args()
    if args.max_turns < 1:
        parser.error("--max-turns must be at least 1")

    execute_bash = run_bash
    if args.mock:
        call_model, execute_bash = mock_model, mock_bash
    elif os.getenv("ANTHROPIC_API_KEY"):
        from anthropic import Anthropic

        call_model = anthropic_model(Anthropic(), args.model or "claude-sonnet-4-6")
    elif os.getenv("OPENAI_API_KEY"):
        from openai import OpenAI

        call_model = openai_model(OpenAI(), args.model or "gpt-4.1-mini")
    else:
        parser.error("Set ANTHROPIC_API_KEY or OPENAI_API_KEY, or use --mock.")

    params = QueryParams(
        messages=(("user", args.prompt),),
        system_prompt="You are a coding assistant. Use Bash when needed and summarize the result.",
        max_turns=args.max_turns,
    )
    state, messages = agent_loop(params, call_model, execute_bash)
    if messages[-1]["role"] == "assistant":
        for block in messages[-1]["content"]:
            if block["type"] == "text":
                print(block["text"])
    if state.transition != "done":
        print(f"Stopped after {state.turn_count} model calls ({state.transition}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
