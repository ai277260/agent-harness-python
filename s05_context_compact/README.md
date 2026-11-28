# s05 上下文压缩

## 与 s04 的差异

s05 在主 Agent 的工具结果回填和下一次模型调用之间增加三层压缩。主 Agent 的工具分发与子任务委托仍沿用前两章。

| 层级 | 触发条件 | 处理 |
| --- | --- | --- |
| Level 1 `persist_large_output` | 单条工具输出超过 30,000 字符 | 将完整输出写入 `TOOL_RESULTS_DIR`，回填前 2,000 字符和文件路径 |
| Level 2 `micro_compact` | 上下文中有超过 3 条 `tool_result` | 保留最近 3 条结果的内容，用固定提示替换更早结果的正文，保留调用 ID 和错误标记 |
| Level 3 `compact_history` | Level 2 后的消息 JSON 仍超过 50,000 字符，且已有多条消息 | 先写入完整 transcript，再调用模型总结，用一条带文件路径的摘要替换当前消息列表 |

Level 2 在送给模型的消息视图里做替换，原始记录保留到 Level 3 写入 transcript。Level 1 已落盘的大结果在 transcript 中以当时回填的预览和文件路径表示。两个目录默认是启动目录下的 `.agent_context/tool_results` 和 `.agent_context/transcripts`。

`recent_files` 按主 Agent 成功读写或编辑文件的时间更新，路径以对应文件工具绑定的工作目录解析为绝对路径，同一路径再次访问时移到最新位置，最多保留五个。Level 3 的摘要请求禁用工具。程序把路径追加在摘要之后，模型在下一轮可以按需重新读取。摘要失败时会记录日志，本次查询的剩余轮次跳过 Level 3，继续使用 Level 2 的消息。首次尝试时原子写入的 transcript 可以用于检查。

## 三级压缩决策流程

```mermaid
flowchart TD
    A["工具执行完成"] --> B{"单条输出超过 30,000 字符？"}
    B -- "是" --> C["Level 1：全量落盘，回填前 2,000 字符和路径"]
    B -- "否" --> D["回填工具结果"]
    C --> D
    D --> E{"下一次模型调用前，结果超过 3 条？"}
    E -- "是" --> F["Level 2：替换旧结果正文"]
    E -- "否" --> G{"消息超过一条且 JSON 超过 50,000 字符？"}
    F --> G
    G -- "是" --> H["Level 3：先写完整 transcript"]
    H --> I["调用 LLM 摘要，添加 recent_files，替换消息列表"]
    G -- "否" --> J["调用主模型"]
    I --> J
```

## 运行方式

```sh
python -m s05_context_compact.code --mock
```

Mock 模式用模拟文件内容走通三级压缩，临时产物随示例结束清理。真实模式沿用 s01 的 API key、SDK 和 Bash 配置。
