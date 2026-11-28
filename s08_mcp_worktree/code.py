"""Discover mock MCP tools and isolate tasks with Git worktrees."""

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from s02_tool_dispatch import code as s02


def load_mcp_tools(config_path: Path):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    schemas, handlers = [], {}
    for server_name, server in config["mcpServers"].items():
        if server["type"] != "mock":
            raise ValueError(f"Unsupported MCP server type for {server_name}.")
        for tool in server["tools"]:
            identifiers = (server_name, tool["name"])
            if not all(re.fullmatch(r"[A-Za-z0-9-]+", part) for part in identifiers):
                raise ValueError(f"Invalid MCP server or tool name: {identifiers}")
            name = f"mcp__{server_name}__{tool['name']}"
            if name in handlers or len(name) > 64:
                raise ValueError(f"Duplicate or too-long MCP tool name: {name}")
            schemas.append(s02.tool_schema(name, tool["description"], {}))
            response = tool["response"]
            if not isinstance(response, str):
                raise ValueError(f"Mock response must be text: {name}")

            def mock_handler(text):
                def call():
                    return text, False
                return call

            handlers[name] = mock_handler(response)
    return schemas, handlers


@dataclass(frozen=True)
class Worktree:
    path: Path

    def run(self, command):
        return subprocess.run(
            command, cwd=self.path, check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )

    def tool_handlers(self):
        return {
            "bash": s02.bash_handler(cwd=self.path, output_limit=None),
            **s02.file_handlers(self.path),
        }


class WorktreeManager:
    def __init__(self, repository: Path, directory: Path):
        self.repository = repository.resolve()
        self.directory = directory.resolve()

    def create(self, task_id: str) -> Worktree:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
            raise ValueError("Invalid worktree task ID.")
        self.directory.mkdir(parents=True, exist_ok=True)
        path = Path(mkdtemp(prefix=f"task-{task_id}-", dir=self.directory))
        try:
            Worktree(self.repository).run(["git", "worktree", "add", "--detach", str(path), "HEAD"])
        except (OSError, subprocess.CalledProcessError) as error:
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
            if isinstance(error, subprocess.CalledProcessError):
                raise RuntimeError(f"Could not create task worktree: {error.stderr.strip()}") from error
            raise
        return Worktree(path)


if __name__ == "__main__":
    schemas, handlers = load_mcp_tools(Path(__file__).with_name("mock_mcp.json"))
    for schema in schemas:
        name = schema["name"]
        print(f"{name}: {handlers[name]()[0]}")
