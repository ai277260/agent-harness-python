# s07 任务系统

每条依赖同时记录在两个任务上。假设 A 阻塞 B，A 的 `blocks` 包含 B，B 的 `blockedBy` 包含 A。`TaskManager.update(A, add_blocks=[B])` 在一次调用中维护两端。完成 A 时，更新会释放 B 对 A 的依赖，也会清理 A 自身的依赖集合。其他任务仍可继续阻塞 B。

依赖链 `A → B → C` 中，完成 A 只解除 A 到 B 的边。C 在 B 完成后才解除对 B 的依赖。更新会拒绝成环的边。这个章节的任务状态保存在进程内。

```sh
python -m s07_task_system.code
```
