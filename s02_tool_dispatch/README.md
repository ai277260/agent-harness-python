# s02 工具分发

加一个工具，只加一个 handler 和 schema，循环不用动。

## 与 s01 的差异

s01 在循环中判断是否调用 Bash。s02 把这段逻辑提取成 `dispatch_tools`，按名称从 `TOOL_HANDLERS` 选出 handler，再把执行结果按原调用 ID 打包成 `tool_result`。模型调用、停止条件和消息追加的顺序沿用 s01。未知工具、参数错误和文件操作错误也通过 `tool_result` 返回，让模型看到失败原因。

`TOOL_SCHEMAS` 声明模型可见的工具及参数。Bash 沿用 s01，新增三个 UTF-8 文件工具。

| 工具 | 行为 |
| --- | --- |
| `read_file(path)` | 读取文件全文 |
| `write_file(path, content)` | 创建或覆盖文件，父目录需已存在 |
| `edit_file(path, old_text, new_text)` | 精确替换一处非空文本。找不到或存在多处匹配时返回错误 |

三个文件工具共用 `safe_path`。它以启动目录 `WORKDIR` 为基准，把路径解析成绝对路径，处理 `..` 和符号链接，再通过 `is_relative_to(WORKDIR)` 检查归属。这个检查的作用域是文件工具。Bash 仍以当前用户权限执行。

## 运行方式

在仓库根目录运行。真实模式沿用 s01 的 API key、SDK 和 Bash 配置。

```sh
python -m s02_tool_dispatch.code --mock
python -m s02_tool_dispatch.code "用 read_file 读取 README.md"
```
