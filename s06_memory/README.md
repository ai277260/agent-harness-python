# s06 记忆整合

s05 压缩当前会话。s06 的 Dream 处理已持久化的跨会话笔记。`start()` 在后台线程执行一次检查并返回 Future，调用 `result()` 可以取得结果或观察异常。`run_once()` 是同步入口。

Dream 必须满足七道门禁。Dream 已启用、当前没有开启 plan mode、锁可用、距上次成功整合至少 24 小时、距上次扫描至少 10 分钟、记忆目录中有记忆文件、至少有五份待整合的 session 数据。Dream 在持有系统文件锁后扫描目录，并核对 `.dream.pid` 中记录的 PID 和进程启动时间。进程已退出或 PID 已被新进程复用时，Dream 原子替换旧锁并记录日志，退出时释放锁。进程启动时间由 `psutil` 提供。

1. **Orient** 读取 `MEMORY.md`，按现有索引确定读取顺序，再补上新文件。
2. **Gather** 读取 `session-*.json` 和已有的 `consolidated.json`。每条记录含 `text`，可选的 `expires_at` 使用 Unix 秒数。
3. **Consolidate** 清理过期记录，归一化空白并去重。同一文本保留生命周期最长的记录，合并结果写入 `consolidated.json`。
4. **Prune** 重建索引，最多 200 行（含标题）。全文仍保存在整合文件中。成功后清理本次已整合的 session 文件。

```sh
python -m s06_memory.code
```

示例在临时目录创建五份 session 数据并打印生成的索引。
