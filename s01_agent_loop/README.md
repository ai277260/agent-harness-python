# s01 Agent 循环

## Agent 就是一个循环

从 harness 的角度看，Agent 就是一个把行动结果反馈给模型的循环。模型读入 `messages`，决定是直接作答，还是请求执行 Bash。程序先保存模型这一轮的回复，再根据 `stop_reason` 和回复里的 `tool_use` 决定是否执行工具。执行后，每条 `tool_result` 都用 `tool_use_id` 对应原调用。下一轮模型读到结果后，就能根据实际输出选择下一步。

通常一轮以 `end_turn` 结束。若模型一直请求工具，达到 `max_turns` 时循环退出。每轮计一次模型调用，同一轮可以包含多个 Bash 调用。Claude 和 OpenAI 的消息格式在适配器中转换，共用同一个循环。参考 [Claude 工具定义](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools) 和 [OpenAI Function Calling](https://developers.openai.com/api/docs/guides/function-calling)。

## 为什么拆分 QueryParams 和 QueryState

`QueryParams` 保存一次查询的不可变输入，包括初始 `messages`、`system_prompt` 和 `max_turns`。初始消息用由角色和文本组成的元组表示，只接受 `user` 或 `assistant` 和字符串正文。系统提示通过 `system_prompt` 单独传入。循环从这份输入创建自己的消息记录，再追加模型回复和工具结果。

`QueryState` 只记录运行中变化的 `turn_count` 和 `transition`。这样，后续章节可以压缩运行中的消息记录并保留原始输入，也可以为重试或续跑检查点保存轮数、阶段和消息记录。续跑还需要保存已执行的工具结果，才能判断哪些命令已执行。

## 运行方式

在仓库根目录运行。Mock 模式会模拟两次模型调用和一次 Bash 执行，可离线看到工具请求、结果回填和最终回复。

```sh
python s01_agent_loop/code.py --mock
```

真实模型模式二选一。安装对应 SDK 后设置环境变量。以下是 PowerShell 示例。

```powershell
python -m pip install anthropic
$env:ANTHROPIC_API_KEY = '<你的 API key>'
python s01_agent_loop/code.py "用 Bash 打印 hello"
```

```powershell
python -m pip install openai
$env:OPENAI_API_KEY = '<你的 API key>'
python s01_agent_loop/code.py "用 Bash 打印 hello"
```

若两个 key 都已设置，程序使用 Claude。默认模型分别是 `claude-sonnet-4-6` 和 `gpt-4.1-mini`，可用 `--model` 覆盖。用 `--max-turns` 调整模型调用次数上限，默认 8 次。

真实模式通过 `subprocess` 在当前目录以当前用户权限执行 Bash。Windows 可以安装 Git for Windows，并把 `BASH_PATH` 设置为 Git Bash 的可执行文件，例如 `$env:BASH_PATH = 'C:\Program Files\Git\bin\bash.exe'`。其他系统默认从 `PATH` 查找 `bash`。
