请帮我把一个本地 MCP 服务 `local-coder` 接入你（Codex），并实测它能用。

## 背景
`local-coder` 位于 `D:\PythonProject\qwen`，是一个 stdio MCP 服务（Python，用 uv 运行），把本机的 Qwen3.6-35B-A3B 本地模型
（llama-server）包装成 6 个工具：`local_implement`（按规格改指定文件并自测，返回 diff）、`local_read`（读大文件回答问题）、
`local_digest`（把测试/构建输出压缩成失败清单）、`local_revert`、`local_memory`、`local_status`。
用途：把读大文件、写代码、看测试日志这些费 token 的活交给本地模型，你只看结论和 diff 来验收。

## 第 1 步：加 MCP 配置
1. 先把 `C:\Users\Shealyn\.codex\config.toml` 备份为同目录下的 `config.toml.bak-local-coder`。
2. 只在文件**末尾追加**下面这段，不要改动文件里的其他任何内容：

```toml
[mcp_servers.local-coder]
command = 'D:\PythonProject\qwen\.venv\Scripts\python.exe'
args = ["-m", "local_coder.server"]
startup_timeout_sec = 60
tool_timeout_sec = 900
```

说明：`tool_timeout_sec` 必须这么大——`local_implement` 包括冷启动模型和自测，实测要 2～6 分钟。
如果你所用的 Codex 版本这两个超时字段的名字不同，请按你的版本改成等价写法，并告诉我改了什么。

## 第 2 步：委托规则（先问我再做）
`D:\PythonProject\qwen\integrations\claude-md-snippet.md` 里是"什么时候该交给本地模型"的规则。
问我是要放到 `C:\Users\Shealyn\.codex\AGENTS.md`（对所有项目生效）还是某个项目的 `AGENTS.md`，得到答复后再写入；
文件已存在就追加，不要覆盖。

## 第 3 步：重启
告诉我需要重启 Codex 才能加载新的 MCP 服务，等我重启后继续。

## 第 4 步：实测（重启后）
1. 确认你能看到 6 个 `local-coder` 工具，调用 `local_status`，报告 `server_online`、`default_profile`、`available_memory_gb`。
2. 把 `D:\PythonProject\qwen\tests\fixtures\sample_proj` **复制**到一个临时目录（不要改动原目录），记下它的绝对路径 `<P>`。
3. **不要自己改代码**，调用 `local_implement`：
   - `root`: `<P>`
   - `files`: `["merge.py"]`
   - `test_cmd`: `python -m pytest -q -p no:cacheprovider --noconftest tests/test_merge.py`
   - `spec`: `merge_intervals in merge.py has bugs: it must sort the input by start, merge intervals that overlap OR touch (start == previous end), return new lists, and never mutate the input list or its inner lists. Fix it.`
4. 报告：`status`、`attempts`、`profile`、`local_tokens`、整个调用花了多少秒；审阅返回的 diff，说明你是否接受以及理由。
5. 再调用一次 `local_digest`，`root` 为 `<P>`，`cmd` 为 `python -m pytest -q -p no:cacheprovider --noconftest tests/test_duration.py`，
   报告它列出了几个失败（预期是 5 个）。
6. 如果遇到工具看不到、调用超时被打断、返回 `error` 或 `busy`，把原始报错完整贴给我，不要自行绕过。

---

## 已知坑（2026-11-15 实测）

1. **加配置之前创建的对话看不到新 MCP 工具**：Codex 在创建对话时就确定了可用的 MCP 工具，重启应用也不会刷新旧对话。加完配置后必须**新建对话**。
2. **不要把测试项目复制到 Codex 沙箱的临时目录**：Codex 的命令在 Windows 沙箱里执行，写进 `AppData\Local\Packages\OpenAI.Codex_...\AC\#!sandbox...\Temp` 的文件，
   在沙箱外运行的 local-coder 看不到（会出现 `file or directory not found`）。测试项目要放在工作区里，例如 `D:\PythonProject\qwen\tests\fixtures\_codex_run`。
3. **状态目录不能放在 AppData**：Codex 桌面版是商店应用，它启动的进程对 `%LOCALAPPDATA%` 的写入会被重定向，导致和 Claude 侧不共享任务锁与服务记录。
   `config.toml` 里的 `state_dir` 已改为 `D:\models\local-coder`。
4. 新对话里的 location 要选 **This computer**，否则无法发送消息（提示 "Select a remote computer to continue"）。
5. **启动命令不要用 `uv run`**：`uv run` 会尝试重装项目，而 `local-coder.exe` 正被另一个客户端占用时会失败（os error 32）。直接用 `.venv\Scripts\python.exe -m local_coder.server`。
