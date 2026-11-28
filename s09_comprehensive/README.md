# s09 综合示例

统一入口使用 s05 的压缩循环，沿用 s02 的工具分发和 s03 的待办机制，加载 s08 的 mock MCP 工具。模型调用 `task` 时，入口为委托建立 s07 任务记录并用 s04 启动子代理。子任务成功后，解除它对主任务的阻塞。提供 `--worktrees` 时，每次委托都会创建一个独立 checkout。真实模式的子代理工具在该目录执行。

提供 `--memory-dir` 时，入口会加载已有的整合笔记，启动 Dream 后台检查，并在会话成功后记录本次的最终摘要。新记录供后续会话使用。`--dream-plan-mode` 让本次 Dream 检查跳过整合。

## 运行方式

在仓库根目录运行。默认的 mock 示例概览本项目的章节目录，并演示 todo、MCP 和任务委托。压缩阈值与 Dream 门禁可以分别用对应章节的示例查看。

```sh
python -m harness "帮我概览仓库结构"
python -m harness --mcp-config s08_mcp_worktree/mock_mcp.json --memory-dir .agent_memory
python -m harness --live --worktrees .agent_worktrees "委托一个子任务概览仓库结构"
```

真实模式需要对应的原生 SDK 和 API key。启用 worktree 时，仓库需要已有提交。
