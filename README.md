# Claude Code Agent Harness 教学项目

用九章可运行的 Python 示例，从一次模型调用逐步搭到包含工具、委托、上下文压缩和后台记忆整合的 coding agent。教学设计参考 [shareAI-lab/learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)。

## 章节导航

| 章节 | 核心洞见 | 运行命令 |
| --- | --- | --- |
| [s01 Agent 循环](s01_agent_loop/README.md) | 工具结果反馈给模型，就能继续下一轮 | `python -m s01_agent_loop.code --mock` |
| [s02 工具分发](s02_tool_dispatch/README.md) | handler 和 schema 决定工具，循环保持同一结构 | `python -m s02_tool_dispatch.code --mock` |
| [s03 待办清单](s03_todo_write/README.md) | 用结构化待办记录进度，连续遗漏时提示模型 | `python -m s03_todo_write.code --mock` |
| [s04 子代理](s04_subagent/README.md) | 委托隔离消息，主循环只接收摘要 | `python -m s04_subagent.code --mock` |
| [s05 上下文压缩](s05_context_compact/README.md) | 分别压缩大输出、旧结果和整段历史 | `python -m s05_context_compact.code --mock` |
| [s06 记忆](s06_memory/README.md) | 后台任务在满足门禁后合并跨会话记忆 | `python -m s06_memory.code` |
| [s07 任务系统](s07_task_system/README.md) | 依赖边的两端同步更新，完成时释放下游任务 | `python -m s07_task_system.code` |
| [s08 MCP 与 Git worktree](s08_mcp_worktree/README.md) | 插件扩展工具池，独立 checkout 隔离会写文件的任务 | `python -m s08_mcp_worktree.code` |
| [s09 综合示例](s09_comprehensive/README.md) | 从同一个入口按需组装各章模块 | `python -m harness "帮我概览仓库结构"` |

## 运行与测试

在仓库根目录使用 Python 3.11 或更新版本。统一入口默认运行离线示例。加 `--live` 可调用真实模型，需要对应的原生 SDK，以及 `ANTHROPIC_API_KEY` 或 `OPENAI_API_KEY`。Bash 的配置见 [s01 运行说明](s01_agent_loop/README.md#运行方式)。MCP 配置、Dream 和 task worktree 的选项见 [s09 运行说明](s09_comprehensive/README.md#运行方式)。

```sh
python -m harness "帮我概览仓库结构"
python -m pip install -r requirements.txt
python -m pytest tests/ -q
```

模型、Bash 和 MCP 测试使用 mock。Worktree 集成测试需要 Git，并在临时仓库内验证隔离。
