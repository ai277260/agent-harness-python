# s08 MCP 与 Git worktree

## Mock MCP 插件

`load_mcp_tools()` 读取 [mock_mcp.json](mock_mcp.json) 中的 `mcpServers`，将每个工具注册成 `mcp__<server>__<tool>`。示例工具接收空参数并返回配置中的文本。生成的 schema 和 handler 可以直接与内置工具池合并。

```sh
python -m s08_mcp_worktree.code
```

## Git worktree 隔离

`WorktreeManager.create(task_id)` 为每个任务创建唯一目录，并从当前仓库的 `HEAD` 检出独立的 detached worktree。需要 Git 和至少一次提交。通用命令和 Bash 都显式使用任务目录作为 `cwd`，文件工具也将该目录作为路径检查的根。这样，同名相对路径在不同任务里可以保存不同内容。

worktree 会保留，便于检查任务产生的文件。确认修改已保存后，可用 `git worktree remove <目录>` 清理。启动目录的约束作用于文件工具的路径检查；Bash 进程使用当前用户权限。
