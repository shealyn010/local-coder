# local-coder

让 Claude Code（或任何 MCP 客户端）把"读大文件、写代码、看测试日志"交给本机的 Qwen3.6-35B-A3B，
云端只看结论、diff 和失败清单，从而省 token。设计见 `docs/superpowers/specs/2026-11-15-local-coder-mcp-design.md`，
模型试验记录见 `docs/bench-2026-11-15.md`。

## 工具

| 工具 | 作用 |
|---|---|
| `local_implement` | 按规格改指定文件，自己跑测试，最多 3 轮，返回 diff + 测试摘要（不自动还原） |
| `local_read` | 读文件/目录回答一个问题，太长自动分块；`remember=` 可存为记忆 |
| `local_digest` | 跑命令或给文本，压缩成失败清单；短输出原样返回 |
| `local_revert` | 还原某次 `local_implement` |
| `local_memory` | 由 Claude 维护的长期记忆（list/get/save/delete），存在 `<项目>/.local-coder/memory/` |
| `local_status` | 服务是否在线、档位、可用内存、显存、本项目累计本地 token |

## 安装与注册

```bash
cd D:\PythonProject\qwen
uv sync
claude mcp add --scope user local-coder -- D:\PythonProject\qwen\.venv\Scripts\python.exe -m local_coder.server
```

可选：
- 子代理：把 `integrations/local-delegate.md` 复制到 `%USERPROFILE%\.claude\agents\`
- 委托规则：把 `integrations/claude-md-snippet.md` 复制为用户级 `%USERPROFILE%\.claude\CLAUDE.md`（Claude Code）和 `%USERPROFILE%\.codex\AGENTS.md`（Codex）。核心是"读的活优先交给本地"，依据见 `bench/token-savings-2026-11-16/`
- 如果长任务被 Claude Code 的工具超时打断：设置环境变量 `MCP_TOOL_TIMEOUT=900000`（毫秒）后重启 Claude Code

注册时**不要用 `uv run`** 启动：`uv run` 每次都会尝试重装项目，而 `.venv\Scripts\local-coder.exe` 正被另一个客户端
（Claude Code / Codex）里运行着的 local-coder 占用，会导致启动失败。直接用虚拟环境里的 Python 启动即可。

## 配置（`config.toml`）

- `default_profile`：`compact`（Qwen3.6-35B-A3B APEX I-Compact，需可用内存 ≥ 8GB）。I-Quality 经实测（`bench/cases-2026-11-15/`）没有明显优势、多占约 8GB 内存，已卸载；
  以后加了内存想再试，按 `config.toml` 里的注释加一个档位即可，内存不够时会自动降回 compact
- `idle_minutes`：llama-server 空闲多久自动关闭（默认 10）
- `common_args`：llama-server 启动参数（已按实测调好：MTP、`-ub 2048`、`--load-mode none`）
- `deny_patterns`：读写黑名单
- 另一个配置文件：设置环境变量 `LOCAL_CODER_CONFIG=路径`

运行状态（锁、日志、`server.json`）在 `%LOCALAPPDATA%\local-coder\`；llama-server 日志在其中的 `server.log`。
每个项目的任务备份、日志和记忆在 `<项目>/.local-coder/`（已自动 git 忽略）。

## 测试

```bash
.venv\Scripts\python.exe -m pytest -q
```

```bash
.venv\Scripts\python.exe -m pytest -m slow -q
```

第二条需要真实模型，会启动 llama-server。
