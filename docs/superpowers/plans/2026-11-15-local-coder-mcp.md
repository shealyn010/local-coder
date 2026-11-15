# local-coder MCP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 一个本地 MCP 服务，让 Claude Code 把写代码 / 读材料 / 压缩日志交给本机 Qwen3.6-35B-A3B（llama-server），云端只看 diff 和摘要。

**Architecture:** Python 包 `local_coder`，FastMCP（stdio）暴露 5 个工具；底层是按需启动、空闲关闭、带内存保护和档位降级的 llama-server 管理器，加一个带 JSON schema 约束和重试的 OpenAI 兼容客户端。所有改文件的操作都先备份、限白名单、可还原。

**Tech Stack:** Python 3.13、uv、`mcp`（FastMCP）、`httpx`、`psutil`、`pytest`；llama.cpp b12399。

**Spec:** `docs/superpowers/specs/2026-11-15-local-coder-mcp-design.md`

## Global Constraints

- 平台 Windows 11，Python 3.13，依赖用 uv 管理，项目根 `D:\PythonProject\qwen`，源码在 `src/local_coder/`
- llama-server：`D:\models\llama.cpp\b12399\bin\llama-server.exe`，只监听 `127.0.0.1:8080`
- 公共启动参数：`--no-mmproj --fit on --fit-target 1024 -c 32768 -np 1 -fa on -ctk q8_0 -ctv q8_0 --threads 8 --reasoning-budget 8192 --jinja --load-mode none --spec-type draft-mtp --spec-draft-n-max 2 -b 2048 -ub 2048`
- 档位：`quality`（默认）= `D:\models\qwen3.6-35b-a3b-apex-mtp\Qwen3.6-35B-A3B-APEX-MTP-I-Quality.gguf`，所需可用内存 16 GB；`compact` = 同目录 `...-I-Compact.gguf`，所需可用内存 8 GB
- 空闲关闭 10 分钟；加载失败重试 1 次再降档
- 采样：开思考 temperature 0.6 / top_p 0.95 / top_k 20；关思考 0.7 / 0.8 / 20；思考开关用 `chat_template_kwargs.enable_thinking`
- 单次请求输入预算 24000 token（估算：字符数 / 3）
- JSON 解析失败重试 3 次；`local_implement` 默认最多 3 轮；命令超时 300 秒
- `local_digest` 输出少于 2000 token 时不调用模型，原样返回
- 任务目录 `<root>/.local-coder/`（内含 `.gitignore` 内容 `*`），日志 `<root>/.local-coder/log.jsonl`
- 全局状态目录 `%LOCALAPPDATA%\local-coder\`：`job.lock`、`last_used`、`server.json`
- 读写黑名单默认：`.env`、`*.pem`、`*.key`、`.ssh`、`AppData`、`.git`
- 禁止任何收集云端输出做训练数据的功能
- 命令只来自工具参数，模型输出绝不当命令执行

## Review Focus

1. **CRLF 文件**：Windows 下文件是 `\r\n`，模型给的 search 是 `\n` → 应能匹配，写回时保留原换行风格（测试加在 Task 2）
2. **命令卡死或输出是 GBK/乱码**：超时要杀掉整个进程树，输出用 `errors="replace"` 解码，不能抛异常（Task 3）
3. **模型越权**：edit 指向白名单外文件、`..`、绝对路径 → 拒绝并作为一轮失败反馈，不写盘（Task 2）
4. **local_read 碰到二进制 / 超大 / 黑名单文件**：跳过并在结果中列出跳过了什么（Task 6）
5. **两个 CC 会话同时调用**：第二个立即返回 `busy`，不等待；已在运行的 llama-server 被复用而不是重复启动（Task 4）

---

## File Structure

| 文件 | 职责 |
|---|---|
| `pyproject.toml` | 包定义，入口 `local-coder = local_coder.server:main` |
| `config.toml` | 所有可调配置（档位、端口、超时、黑名单） |
| `src/local_coder/config.py` | 读 config.toml → `Config` |
| `src/local_coder/safety.py` | 路径解析与黑名单 |
| `src/local_coder/jobs.py` | 任务目录、备份、编辑应用、diff、还原 |
| `src/local_coder/proc.py` | 跑命令（超时、杀进程树、安全解码） |
| `src/local_coder/state.py` | 全局锁、last_used、server.json |
| `src/local_coder/server_mgr.py` | llama-server 启动/复用/降档/空闲关闭 |
| `src/local_coder/llm.py` | llama 客户端 |
| `src/local_coder/stats.py` | 任务日志与 token 统计 |
| `src/local_coder/tools/digest.py` / `read.py` / `implement.py` | 三个核心工具逻辑 |
| `src/local_coder/server.py` | FastMCP 注册 5 个工具 |
| `integrations/local-delegate.md` | Claude Code 子代理定义 |
| `integrations/claude-md-snippet.md` | 委托规则片段 |
| `README.md` | 启动、配置、注册说明 |

---

### Task 1: 脚手架、配置、路径安全

**Files:**
- Create: `pyproject.toml`, `config.toml`, `src/local_coder/__init__.py`, `src/local_coder/config.py`, `src/local_coder/safety.py`
- Test: `tests/test_config.py`, `tests/test_safety.py`

**Interfaces:**
- Produces:
  - `Profile(name: str, model: Path, min_free_gb: float)` dataclass
  - `Config(llama_bin: Path, host: str, port: int, common_args: list[str], profiles: dict[str, Profile], default_profile: str, idle_minutes: int, input_budget_tokens: int, json_retries: int, max_attempts: int, cmd_timeout_s: int, digest_passthrough_tokens: int, deny_patterns: list[str], state_dir: Path)`
  - `load_config(path: Path | None = None) -> Config`（默认读项目根 `config.toml`；`state_dir` 默认 `%LOCALAPPDATA%\local-coder`）
  - `class PathError(ValueError)`
  - `resolve_in_root(root: Path, rel: str) -> Path`：拒绝绝对路径、`..` 跳出、黑名单命中，抛 `PathError`
  - `is_denied(path: Path, patterns: list[str]) -> bool`：按任一路径分段 fnmatch

- [ ] **Step 1:** `uv init --package --name local-coder`（或手写 pyproject），依赖 `mcp`、`httpx`、`psutil`，dev 依赖 `pytest`；`git init`；`.gitignore` 加 `.venv/ .local-coder/ __pycache__/`
- [ ] **Step 2: 写失败测试**

```python
def test_load_default_config():
    cfg = load_config()
    assert cfg.default_profile == "quality"
    assert cfg.profiles["quality"].min_free_gb == 16
    assert cfg.profiles["compact"].min_free_gb == 8
    assert cfg.port == 8080 and cfg.idle_minutes == 10 and cfg.max_attempts == 3
    assert "--load-mode" in cfg.common_args and "2048" in cfg.common_args

@pytest.mark.parametrize("rel", ["../x.py", "C:/Windows/x", "a/../../b", ".env", "sub/.ssh/id", "k.pem"])
def test_resolve_rejects(tmp_path, rel):
    with pytest.raises(PathError):
        resolve_in_root(tmp_path, rel)

def test_resolve_ok(tmp_path):
    assert resolve_in_root(tmp_path, "src/a.py") == (tmp_path / "src/a.py").resolve()
```
- [ ] **Step 3:** `uv run pytest tests/test_config.py tests/test_safety.py -q` → FAIL（模块不存在）
- [ ] **Step 4:** 写 `config.toml`（值全部来自 Global Constraints）、`config.py`（tomllib）、`safety.py`
- [ ] **Step 5:** 同一命令 → PASS
- [ ] **Step 6:** commit `feat: scaffold, config and path safety`

### Task 2: 任务目录、编辑应用、diff、还原

**Files:**
- Create: `src/local_coder/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Consumes: `resolve_in_root`, `PathError`
- Produces:
  - `Edit(path: str, search: str, replace: str)`、`NewFile(path: str, content: str)` dataclasses
  - `class Job`：`Job.create(root: Path, allowed: list[str]) -> Job`（生成 `job_id` = `YYYYmmdd-HHMMSS-xxxx`，建 `<root>/.local-coder/jobs/<id>/before/`，备份已存在的白名单文件，记录哪些原本不存在，写 `.local-coder/.gitignore`）
  - `Job.apply(edits: list[Edit], new_files: list[NewFile]) -> list[str]`：返回错误列表；**任一错误则整批不写盘**
  - `Job.diff() -> str`：备份 vs 当前，unified diff（difflib），新文件对 `/dev/null`
  - `Job.revert() -> None`；`Job.load(root: Path, job_id: str) -> Job`

匹配规则：比较前把文件内容和 search 都规范成 `\n`；search 在文件中出现次数必须 == 1；写回时若原文件用 `\r\n` 则把结果转回 `\r\n`。

- [ ] **Step 1: 写失败测试**

```python
def test_apply_unique_edit_and_diff(tmp_path): ...  # 改一行，diff 含 "-old" "+new"
def test_ambiguous_search_rejected(tmp_path):        # 出现 2 次 → 错误含 "matches 2 times"，文件不变
def test_missing_search_rejected(tmp_path):          # 0 次 → 错误含 "not found"，文件不变
def test_edit_outside_allowlist_rejected(tmp_path):  # path 不在 allowed → 错误含 "not allowed"
def test_traversal_rejected(tmp_path):               # "../evil.py" → 错误，磁盘上不存在 evil.py
def test_batch_atomic(tmp_path):                     # 两个 edit 一对一错 → 两个文件都不变
def test_crlf_preserved(tmp_path):
    p = tmp_path / "a.py"; p.write_bytes(b"x = 1\r\ny = 2\r\n")
    job = Job.create(tmp_path, ["a.py"])
    assert job.apply([Edit("a.py", "x = 1\ny = 2", "x = 3\ny = 2")], []) == []
    assert p.read_bytes() == b"x = 3\r\ny = 2\r\n"
def test_new_file_and_revert(tmp_path):              # 新建 + 修改后 revert → 新文件消失、旧文件复原
```
- [ ] **Step 2:** `uv run pytest tests/test_jobs.py -q` → FAIL
- [ ] **Step 3:** 实现 `jobs.py`
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** commit `feat: jobs with backup, atomic edits, diff and revert`

### Task 3: 跑命令

**Files:**
- Create: `src/local_coder/proc.py`
- Test: `tests/test_proc.py`

**Interfaces:**
- Produces: `CmdResult(exit_code: int | None, output: str, timed_out: bool, seconds: float)`；`run_cmd(cmd: str, cwd: Path, timeout_s: int) -> CmdResult`

用 `subprocess.Popen(cmd, shell=True, stdout=PIPE, stderr=STDOUT)` 读字节；超时用 psutil 杀整个子进程树；解码顺序 utf-8 → gbk，都失败用 utf-8 `errors="replace"`。

- [ ] **Step 1: 写失败测试**

```python
def test_exit_code_and_output(tmp_path):   # python -c "print('hi'); raise SystemExit(3)" → 3, "hi" in output
def test_timeout_kills_tree(tmp_path):     # 子进程再起一个 sleep 30 的孙进程，timeout_s=2 → timed_out True，2 秒后孙进程不存在
def test_gbk_output(tmp_path):             # 输出 "失败".encode("gbk") 的原始字节 → output 含 "失败"
def test_garbage_bytes_no_crash(tmp_path): # 输出 b"\xff\xfe\x00" → 不抛异常
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现；**Step 4:** → PASS
- [ ] **Step 5:** commit `feat: run_cmd with tree-kill timeout and safe decoding`

### Task 4: 全局状态与 llama-server 管理

**Files:**
- Create: `src/local_coder/state.py`, `src/local_coder/server_mgr.py`
- Test: `tests/test_state.py`, `tests/test_server_mgr.py`, `tests/test_server_live.py`（`@pytest.mark.slow`）

**Interfaces:**
- Consumes: `Config`, `Profile`
- Produces:
  - `class Busy(RuntimeError)`；`job_lock(state_dir: Path)`：上下文管理器，用 `msvcrt.locking` 非阻塞加锁，拿不到立刻抛 `Busy`
  - `touch_last_used(state_dir)`、`read_last_used(state_dir) -> float`
  - `ServerInfo(profile: str, base_url: str, pid: int | None, owned: bool, note: str)`
  - `class ServerError(RuntimeError)`
  - `choose_profile(cfg: Config, available_gb: float, forced: str | None = None) -> tuple[str, str]`：返回（档位名, 说明）；强制档位内存不够也照用但说明里写警告；默认档位不够就按 `min_free_gb` 从大到小找第一个够的；都不够抛 `ServerError`
  - `ensure_server(cfg: Config, forced_profile: str | None = None) -> ServerInfo`：先 GET `/health`，ok 则复用（`owned=False`，profile 从 `server.json` 读，读不到为 `"external"`）；否则选档 → 启动（隐藏窗口，stderr 写 `state_dir/server.log`）→ 轮询 health 最多 180 秒 → 失败重试 1 次 → 再失败降一档；启动成功写 `server.json {profile, pid}`，并起一个守护线程：每 30 秒检查 `now - last_used > idle_minutes*60` 且自己是 owner → 结束 llama-server
  - `stop_server(cfg)`

- [ ] **Step 1: 写失败测试**

```python
def test_lock_second_holder_busy(tmp_path):
    with job_lock(tmp_path):
        with pytest.raises(Busy):
            with job_lock(tmp_path): pass
def test_lock_cross_process(tmp_path):  # 子进程持锁 3 秒，主进程立即 Busy
def test_choose_default_when_enough(cfg):   assert choose_profile(cfg, 18.0)[0] == "quality"
def test_choose_fallback(cfg):              name, note = choose_profile(cfg, 10.0); assert name == "compact" and "10.0" in note
def test_choose_none(cfg):                  with pytest.raises(ServerError): choose_profile(cfg, 5.0)
def test_reuse_running_server(cfg, fake_health_ok):  # 已有 /health ok → owned False，不调用 Popen
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现（`fake_health_ok` 用 monkeypatch 替换 httpx 调用）；**Step 4:** → PASS
- [ ] **Step 5（slow，真模型）:** `test_server_live.py`：`ensure_server` 启动 → health ok → `stop_server` → 进程消失。运行 `uv run pytest -m slow tests/test_server_live.py -q`，期望 PASS 且日志里能看到所选档位
- [ ] **Step 6:** commit `feat: global lock and llama-server manager with fallback and idle shutdown`

### Task 5: LLM 客户端与统计

**Files:**
- Create: `src/local_coder/llm.py`, `src/local_coder/stats.py`
- Test: `tests/test_llm.py`, `tests/test_stats.py`

**Interfaces:**
- Consumes: `Config`, `ensure_server`, `touch_last_used`
- Produces:
  - `ChatResult(content: str, reasoning: str, prompt_tokens: int, gen_tokens: int, seconds: float, finish: str)`
  - `class LLMError(RuntimeError)`
  - `class LlamaClient(cfg: Config, transport: httpx.BaseTransport | None = None)`
    - `chat(messages: list[dict], think: bool, max_tokens: int = 16000) -> ChatResult`
    - `chat_json(messages: list[dict], schema: dict, think: bool) -> tuple[dict, ChatResult]`：`response_format={"type":"json_schema","json_schema":{"name":"out","schema":schema}}`；解析失败把错误追加为 user 消息重试，共 `json_retries` 次后抛 `LLMError`
    - 每次调用前 `ensure_server`，调用后 `touch_last_used`；累加 `self.totals = {"prompt": int, "gen": int, "calls": int}`
  - `estimate_tokens(text: str) -> int`（`len(text)//3 + 1`）
  - `log_job(root: Path, record: dict) -> None`（追加 JSONL）、`summary(root: Path) -> dict`（总调用数、本地 prompt/gen token 合计）

- [ ] **Step 1: 写失败测试**（用 `httpx.MockTransport`，`ensure_server` monkeypatch 为返回假 `ServerInfo`）

```python
def test_think_flag_sent(): ...            # 请求体 chat_template_kwargs.enable_thinking == True/False，采样值符合 Global Constraints
def test_json_retry_then_ok(): ...         # 第 1 次返回 "not json"，第 2 次合法 → 返回 dict，请求了 2 次
def test_json_retry_exhausted(): ...       # 3 次都坏 → LLMError
def test_totals_accumulate(): ...          # timings.prompt_n/predicted_n 累加进 totals
def test_log_and_summary(tmp_path): ...    # 写两条记录 → summary 合计正确
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现；**Step 4:** → PASS
- [ ] **Step 5:** commit `feat: llama client with schema retries and job stats`

### Task 6: local_digest 与 local_read

**Files:**
- Create: `src/local_coder/tools/__init__.py`, `src/local_coder/tools/digest.py`, `src/local_coder/tools/read.py`
- Test: `tests/test_digest.py`, `tests/test_read.py`

**Interfaces:**
- Consumes: `LlamaClient`, `run_cmd`, `resolve_in_root`, `is_denied`, `estimate_tokens`
- Produces:
  - `DIGEST_SCHEMA`：`{"ok": bool, "failures": [{"id","reason","location"}], "summary": str}`
  - `digest(client, cfg, root: Path, cmd: str | None, text: str | None, focus: str | None) -> dict`：返回 `{"exit_code", "timed_out", "passthrough": bool, "result"}`；输入少于 `digest_passthrough_tokens` → `passthrough=True`、`result` 为原文，不调用模型；超出输入预算 → 保留头 20% + 尾 80%，中间注明截断
  - `read(client, cfg, root: Path, paths: list[str], question: str, max_answer_words: int = 300) -> dict`：返回 `{"answer", "sources": [str], "skipped": [{"path","reason"}], "chunks": int}`
    - 收集文件：目录递归，跳过黑名单、`.local-coder`、`.git`、`node_modules`、`.venv`、二进制（前 8KB 含 `\0`）、单文件 > 2MB；每个跳过都进 `skipped`
    - 内容带行号前缀；总量 ≤ 预算一次问答；否则按文件切块（单文件过大则按行切），每块提取要点（关思考，JSON `{"points":[{"text","source"}]}`），再汇总一次
    - 全程关思考

- [ ] **Step 1: 写失败测试**（用假 client，记录收到的 messages）

```python
def test_digest_passthrough_small(): ...        # 短输出 → passthrough True，假 client 未被调用
def test_digest_runs_cmd_and_summarizes(): ...  # 长输出 → 调用 1 次，返回假 client 的 JSON
def test_read_single_shot(tmp_path): ...        # 两个小文件 → chunks == 1，messages 里含 "1| " 行号
def test_read_map_reduce(tmp_path): ...         # cfg.input_budget_tokens 调小 → chunks > 1，最后有一次汇总调用
def test_read_skips(tmp_path): ...              # 含 .env、二进制、3MB 文件 → 三者都在 skipped，内容不出现在 messages
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现；**Step 4:** → PASS
- [ ] **Step 5:** commit `feat: local_digest and local_read`

### Task 7: local_implement

**Files:**
- Create: `src/local_coder/tools/implement.py`
- Test: `tests/test_implement.py`

**Interfaces:**
- Consumes: `Job`, `Edit`, `NewFile`, `run_cmd`, `digest`, `LlamaClient.chat_json`, `job_lock`, `log_job`
- Produces:
  - `EDIT_SCHEMA`：`{"edits":[{"path","search","replace"}], "new_files":[{"path","content"}], "notes": str}`
  - `implement(client, cfg, root: Path, spec: str, files: list[str], test_cmd: str, context_files: list[str] = [], max_attempts: int | None = None) -> dict`：返回 `{"status": "passed"|"failed"|"error"|"busy", "job_id", "attempts", "diff", "tests": dict, "notes", "profile", "local_tokens": {"prompt","gen"}, "error"?: str}`

流程（每轮）：提示 = 规格 + 白名单文件当前全文（带路径头）+ 参考文件（超预算时截断参考文件并在 notes 注明）+ 上一轮反馈；开思考调用 `chat_json`；`apply` 有错误 → 把错误作为反馈进入下一轮（算一轮）；无错误 → `run_cmd(test_cmd)`；退出码 0 → `passed`；否则用 `digest(text=输出)` 得到失败清单 + 当前 diff 作为反馈。`finish == "length"` 时反馈"思考过长，请直接给出编辑"。整个过程持有 `job_lock`，拿不到返回 `busy`。结束时 `log_job` 一条记录。**不自动还原**。

- [ ] **Step 1: 写失败测试**（假 client 按顺序返回脚本化 JSON；test_cmd 用 `python -c` 检查文件内容）

```python
def test_passes_first_try(tmp_path): ...        # status passed, attempts 1, diff 含改动
def test_fix_after_test_failure(tmp_path): ...  # 第 1 轮改错 → 测试失败 → 第 2 轮改对 → passed, attempts 2, 第 2 次 messages 含失败信息
def test_bad_edit_counts_as_attempt(tmp_path):  # 第 1 轮 search 不匹配 → 第 2 轮对 → attempts 2
def test_gives_up_and_keeps_changes(tmp_path):  # 3 轮都失败 → status failed，文件保留最后一次改动，Job.revert 能还原
def test_busy(tmp_path): ...                    # 外部持有 job_lock → status busy，文件未变
def test_rejects_write_outside_files(tmp_path): # 模型试图改未列出的文件 → 该文件不变
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现；**Step 4:** → PASS
- [ ] **Step 5:** commit `feat: local_implement with self-test loop`

### Task 8: 长期记忆

**Files:**
- Create: `src/local_coder/memory.py`
- Modify: `src/local_coder/tools/read.py`, `src/local_coder/tools/implement.py`（接入记忆上下文与 `memory_candidates`）
- Test: `tests/test_memory.py`

**Interfaces:**
- Consumes: `resolve_in_root`, `estimate_tokens`
- Produces:
  - `class MemoryStore(root: Path)`，目录 `<root>/.local-coder/memory/`
    - `save(name: str, content: str, description: str, sources: list[str] = []) -> None`：name 只允许 `[a-z0-9-]{1,60}`；内容含 `sk-`、`-----BEGIN` 或任一来源命中黑名单 → `ValueError`；同名覆盖并更新 `updated`；重写 `MEMORY.md`
    - `list() -> list[dict]`：`{"name","description","stale": bool,"updated"}`
    - `get(name) -> str`；`delete(name) -> None`
    - `context_for(files: list[str], budget_tokens: int = 3000) -> str`：索引 + 来源与 files 有交集且未过期的记忆全文，超预算按 updated 新到旧截取
  - `CANDIDATES_FIELD = {"memory_candidates": {"type":"array","items":{"type":"string"},"maxItems":3}}`：并入 read 的汇总 schema 和 `EDIT_SCHEMA`
  - `read(...)` 新增参数 `remember: str | None = None`，返回值新增 `memory_candidates`；`implement(...)` 返回值新增 `memory_candidates`

- [ ] **Step 1: 写失败测试**

```python
def test_save_list_get(tmp_path): ...              # save 后 list 有该项 stale False，MEMORY.md 有一行 "- [n](n.md) — d"
def test_stale_when_source_changes(tmp_path): ...  # 改来源文件 → stale True，context_for 不再附全文
def test_rejects_secrets(tmp_path): ...            # 内容含 "sk-abc" → ValueError；sources 含 ".env" → ValueError
def test_bad_name(tmp_path): ...                   # "../x" / "A B" → ValueError
def test_context_budget(tmp_path): ...             # 5 条大记忆，budget 小 → 只含最新的几条
def test_read_remember_saves(tmp_path): ...        # read(..., remember="api-layout") → 记忆存在且 sources 为读取的文件
def test_prompts_include_memory_index(tmp_path):   # 有记忆时 read/implement 发给模型的消息含 MEMORY.md 内容
```
- [ ] **Step 2:** → FAIL；**Step 3:** 实现并接入 read / implement；**Step 4:** `uv run pytest -q` 全部 → PASS
- [ ] **Step 5:** commit `feat: Claude-led long-term memory`

### Task 9: MCP 服务、Claude Code 接入、真模型验收

**Files:**
- Create: `src/local_coder/server.py`, `integrations/local-delegate.md`, `integrations/claude-md-snippet.md`, `README.md`, `tests/test_server_tools.py`, `tests/test_acceptance_live.py`（slow）, `tests/fixtures/sample_proj/`（含 bench 的 merge_buggy 与 duration 题）

**Interfaces:**
- Consumes: 全部前序
- Produces: MCP 工具 `local_implement(spec, files, test_cmd, context_files=[], max_attempts=3, root=None, profile=None)`、`local_read(paths, question, max_answer_words=300, root=None)`、`local_digest(cmd=None, text=None, focus=None, root=None)`、`local_revert(job_id, root=None)`、`local_status(root=None)`、`local_memory(action, name=None, content=None, description=None, sources=[], root=None)`；`local_read` 另加 `remember=None`；`main()` 以 stdio 运行（共 6 个工具，下文"5 个"均指这 6 个）

工具描述（docstring）要写清"何时用、返回什么、接受前必须看 diff"，这是 CC 决定是否委托的依据。`root` 缺省 = 进程 cwd。`local_status` 返回 server 是否在线、当前档位、可用内存 GB、`nvidia-smi` 显存、`summary(root)`。

- [ ] **Step 1:** 写 `test_server_tools.py`：用 FastMCP 的进程内调用列出工具，断言 5 个工具名和参数齐全；`local_revert` 对未知 job_id 返回错误而不是抛异常；`ensure_server` 被 monkeypatch 成抛 `ServerError("可用内存 5.0GB")` 时，三个模型工具都返回 `{"status": "error", "error": 含 "5.0GB"}` 而不是抛异常 → FAIL → 实现 `server.py`（每个工具外包一层，捕获 `ServerError` / `LLMError` / `PathError`）→ PASS
- [ ] **Step 2:** 写子代理 `integrations/local-delegate.md`（frontmatter：`name: local-delegate`，`model: haiku`，`tools` 列出 5 个 `mcp__local-coder__*` 工具和 Read）与 `claude-md-snippet.md`（委托规则照设计第 8 节）；README 写注册命令：
  `claude mcp add --scope user local-coder -- uv run --project D:\PythonProject\qwen local-coder`
- [ ] **Step 3（slow，真模型）:** `test_acceptance_live.py`：在 `sample_proj` 副本上调用 `implement` 修 merge bug → `passed`；故意给错规格 → `failed` → `revert` 后文件与原始一致；`read` 问 `qwen.py` 有哪些顶层函数 → 答案含 21 个名字中的至少 19 个；`digest` 跑一个失败的 pytest → failures 数 == 5。运行 `uv run pytest -m slow -q` → PASS
- [ ] **Step 4（人工，在 Claude Code 里）:** 注册 MCP 后新开会话：① `/mcp` 能看到 local-coder 5 个工具；② 让 CC 用 `local_implement` 修 sample_proj 的 bug，确认中途不被工具超时打断（若被打断，按 README 设置 `MCP_TOOL_TIMEOUT=900000` 后重试并记录）；③ 把 local-delegate 复制到 `~/.claude/agents/`，让 CC 用子代理做同样的事，确认子代理能调到工具
- [ ] **Step 5:** commit `feat: MCP server, Claude Code integration and acceptance tests`
