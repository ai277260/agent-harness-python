# s04 子代理

## 与 s03 的差异

主 Agent 可以通过 `task(prompt)` 派生一个子 Agent，把边界明确的工作委托出去。主 Agent 的系统提示将它定义为 coding agent。子 Agent 的系统提示将它定义为 coding subagent，要求完成这次委托并总结结果。

每次委托都从一条新的用户消息开始，内容就是 `prompt`。子 Agent 运行自己的循环，最多调用模型四次，可以使用 Bash 和文件工具。主 Agent 将收到的摘要写入对应的 `tool_result`，子 Agent 的工具调用、工具输出和中间回复都留在自己的上下文里。到达轮次上限或未产出有效摘要时，主 Agent 会收到工具错误。

这里隔离的是对话。主 Agent 和子 Agent 使用同一个工作目录。调用 `task` 时，主 Agent 等待子任务返回后继续当前轮次。

## 运行方式

```sh
python -m s04_subagent.code --mock
```

真实模式沿用 s01 的 API key、SDK 和 Bash 配置，去掉 `--mock` 并传入任务描述即可。
