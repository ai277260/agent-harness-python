# Learn Claude Code · Native LLM Agent Harness

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#quick-start)
[![pytest test suite](https://img.shields.io/badge/pytest-test%20suite-blue?logo=pytest&logoColor=white)](#quick-start)
[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

## About · 项目简介

A from-scratch educational implementation of a Claude Code–style LLM agent harness in Python, built directly on the Anthropic and OpenAI SDKs without LangChain or other heavyweight frameworks.

九个可运行章节从最小模型循环出发，逐步加入工具调度、任务委托、上下文管理和后台记忆整合。默认演示使用本地 mock，无需 API Key。

## Features · 核心特性

- **Workspace path sandbox · 工作区路径约束.** `safe_path` resolves absolute paths, parent traversals and symlinks, then checks that each file-tool target stays inside the handler’s workspace root. Bash runs with the invoking user’s permissions.
- **Three-level context compaction · 三级上下文压缩.** Large tool results over 30,000 characters go to disk and return a 2,000-character preview and path. The model sees only the three newest tool results in full. If the compacted history still exceeds the size limit, the harness atomically archives the transcript before requesting a summary and appends up to five recently used file paths. A failed summary is logged and disables Level 3 for the rest of the session. The loop continues with the Level 2 view.
- **Subagent context isolation · 子代理上下文隔离.** Each delegated task starts with a fresh message list and a dedicated system prompt. The parent receives the final summary as a tool result.
- **Dream with stale lock recovery · 后台记忆整合与僵尸锁恢复.** A background `Future` exposes errors to the caller. Dream scans under an exclusive OS file lock, compares the recorded PID and process start time, and recovers stale locks even after PID reuse. Eligible runs merge and deduplicate session notes, remove expired records and atomically replace the capped memory index.
- **Git worktree isolation · 并行任务目录隔离.** Each delegated task can use a separate checkout. Task commands run from that worktree and file tools use it as their workspace root. An integration test runs two tasks in parallel and verifies that each can write the same relative filename independently.
- **Task dependencies and mock MCP · 任务依赖与模拟 MCP.** The task manager updates both ends of each dependency and releases blocked tasks when their prerequisites finish. A JSON configuration loads mock MCP schemas and handlers into the same tool pool as the built-ins.

## Repository Layout · 目录结构

Each chapter includes runnable Python code and a Chinese design walkthrough.

| Directory | What it solves |
| --- | --- |
| [`s01_agent_loop/`](s01_agent_loop/) | Keeps model calls, tool feedback and stopping conditions in a bounded loop with immutable query inputs. |
| [`s02_tool_dispatch/`](s02_tool_dispatch/) | Adds tools through schemas and named handlers while containing file operations within the workspace. |
| [`s03_todo_write/`](s03_todo_write/) | Makes multi-step progress explicit and reminds the model when it stops updating the plan. |
| [`s04_subagent/`](s04_subagent/) | Delegates focused work without adding the child conversation to the parent context. |
| [`s05_context_compact/`](s05_context_compact/) | Limits long-running context while preserving archived output and keeping the session usable when summarization fails. |
| [`s06_memory/`](s06_memory/) | Consolidates cross-session notes in the background with eligibility checks and stale PID recovery. |
| [`s07_task_system/`](s07_task_system/) | Keeps dependency links consistent as blockers are added or completed. |
| [`s08_mcp_worktree/`](s08_mcp_worktree/) | Adds mock plugin tools and gives delegated tasks independent Git checkouts. |
| [`s09_comprehensive/`](s09_comprehensive/) | Composes the previous chapters behind one entry point with optional memory and worktrees. |

## Quick Start

Run these commands from the repository root with Python 3.11 or later. Git is required for the worktree integration test.

```sh
python -m pip install -r requirements.txt
python -m pytest tests/ -q
python -m harness "帮我概览仓库结构"
```

The demo runs offline and prints an overview of the nine chapter directories. For live model calls, set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` and pass `--live`. See the [integrated demo](s09_comprehensive/README.md#运行方式) for optional memory and worktree configuration.

## License · 开源协议

Released under the [MIT License](LICENSE).

## Known Limitations / 设计取舍

- **L1 output artifacts.** Large tool outputs are written directly to unique files. An interrupted write can leave a partial artifact on disk. The L3 transcript and Dream memory index use atomic replacement.
- **Worktree subagent output.** Worktree subagents run their own tool loop. Their intermediate results stay in the child context, so large outputs from that loop are not spilled to disk by the parent’s L1 policy. The parent sees the final summary.
- **Absolute file references.** The L3 summary includes resolved absolute paths in `recent_files` to distinguish files in different worktrees. Those references are local to the original checkout and can become stale after moving the repo or removing a worktree.

## Acknowledgments · 致谢

The architecture and chapter sequence draw on [shareAI-lab/learn-claude-code](https://github.com/shareAI-lab/learn-claude-code). This implementation adds stale lock recovery, atomic writes and graceful fallback on summarization failures.

本项目架构设计与教学脉络参考并致敬了开源项目 shareAI-lab/learn-claude-code。本项目在此基础上进行了工程级健壮性加固（如死锁恢复、原子写、异常降级等）。
