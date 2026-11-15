# local-coder：给 Claude Code 用的本地模型 MCP 服务 — 设计

日期：2026-11-15　状态：已批准（默认模型改为 I-Quality，带内存保护和降级）

## 1. 意图

用户用 Claude Code（订阅）做开发，想**节省云端 token**。做法是让云端 Claude 负责
"高判断、低吞吐"的部分（设计、写规格和测试、审 diff、验收），把"低判断、高吞吐"的部分
（读大文件、写代码、跑测试看日志）交给本机的 Qwen3.6-35B-A3B。

试验依据见 `docs/bench-2026-11-15.md`：I-Compact + MTP 在本机生成约 90 tok/s、读取约 1250 tok/s；
开思考时能按明确规格写对代码，错误集中在"规格细节没读准"，所以**必须有测试兜底、由云端验收**。

## 2. 目标 / 非目标 / 反目标

目标
- Claude Code 能通过 MCP 工具把三类活交给本地：写代码（带自测）、读材料回答问题、压缩命令输出
- 返回给云端的内容尽量短：diff + 测试摘要 / 结论 / 失败清单
- 本地模型按需启动、空闲自动退出，不长期占用显卡
- 能看到每次委托在本地处理了多少 token（判断省没省）
- Codex 等其他支持 MCP 的客户端也能用

非目标（本期不做）
- 个人助理（笔记/待办/提醒/Telegram）——原始需求暂缓，以后复用本项目的 llama 客户端层
- 自动决定"该不该委托"的智能路由——由 Claude Code 按 CLAUDE.md 规则自己判断
- 多 GPU、多并发任务

反目标（做了也算失败）
- 本地模型改了请求范围之外的文件，或改坏了却没法还原
- 返回给云端的内容比云端自己做还长（省不了 token）
- 收集云端输出做训练数据（明确禁止）
- 让云端在未看 diff 和测试结果的情况下接受本地代码

## 3. 约束

- 硬件：RTX 5070 12GB、24GB 内存（用户计划加内存）。任何时刻只跑一个模型、一个任务
- **默认模型：I-Quality**（用户决定）。它在内存放 14.1GB，现有 24GB 下只剩 1.5–2.7GB，开其他程序就跑不动；
  加内存后才能常用。I-Compact（内存 6.3GB）作为备用档位保留
- 模型上下文 32K（显存/内存决定），单次请求输入要控制在约 24K token 以内
- 读取速度约 1250 tok/s：一次 20K token 的输入要 16 秒左右
- Windows 11；Python 3.13 + uv；llama.cpp b12399 位于 `D:\models\llama.cpp\b12399\bin`
- llama-server 必须用：`--load-mode none -ub 2048 --spec-type draft-mtp --reasoning-budget 8192`（见 bench 记录）

## 4. 考虑过的方案

| 方案 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| **A. MCP 工具** | 本地 MCP 服务暴露工具，CC 调用，CC 验收 | 复用 CC 的规划/提问/权限，代码量最小；委托时机靠 CLAUDE.md 引导 | **选用** |
| B. 子代理直连本地模型 | 用路由把 CC 子代理请求转给 llama-server | 每轮要读 1.5–2 万 token 的 CC 系统提示（约 15 秒）；35B 处理 CC 工具协议未验证；依赖第三方路由 | 否 |
| C. 自写编排器 | Python 循环，`claude -p` 做设计验收 | 要重造 CC 已有能力，代码量数倍 | 否（循环部分留给以后的个人助理） |

用户选择 A，并要求看子代理能否直接用 A → 见第 7 节。

## 5. 组件

```
Claude Code (云端 Claude)
   │  MCP (stdio)
   ▼
local-coder MCP 服务 (Python, FastMCP)
   ├── tools: local_implement / local_read / local_digest / local_revert / local_status
   ├── job runner: 单任务锁、超时、日志
   ├── llama 客户端: OpenAI 兼容接口、json_schema 约束、重试 3 次、思考开关
   └── server 管理: 按需启动 llama-server、健康检查、空闲 N 分钟后关闭
          ▼
   llama-server (Qwen3.6-35B-A3B APEX-MTP，默认 I-Quality，备用 I-Compact)
```

### 5.1 模型档位与内存保护

> 更新（2026-11-15）：短 / 中 / 长三个案例的交叉评审（Claude + GPT）显示 I-Quality 没有可见优势，
> 且多占约 8GB 内存、需要关闭 pinned 内存才能加载。用户决定**默认改为 compact，并卸载 I-Quality**。
> 档位与降档机制保留，供以后加内存时再加更大的档位。下文保留原设计供参考。
- `config.toml` 里定义多个档位，每个档位写明模型路径、启动参数、**启动所需可用内存**：
  - `quality`（默认）：I-Quality，所需可用内存 16GB（14.1GB 模型 + 约 2GB 余量）
  - `compact`：I-Compact，所需可用内存 8GB
- 启动 llama-server 前检查系统可用内存：
  - 够默认档位 → 用默认档位
  - 不够、但够 `compact` → 自动降级到 `compact`，并在工具结果里写明"本次用的是 compact，原因：可用内存 X GB"
  - 都不够 → 返回 `error`，让 CC 自己做
- 加载失败（如之前遇到的一次 CUDA error）自动重试 1 次，仍失败则按上面规则降一档
- `local_status` 显示当前档位；可通过工具参数 `profile` 或配置强制指定档位

代码放在 `D:\PythonProject\qwen`，包名 `local_coder`，用 uv 管理。配置集中在 `config.toml`。

## 6. 工具设计

### 6.1 `local_implement(spec, files, test_cmd, context_files=[], max_attempts=3)`
- `spec`：云端写的规格（要改什么、输入输出、边界情况）
- `files`：**允许修改/新建**的文件列表（相对项目根）。本地模型只能动这些文件
- `test_cmd`：验收命令（如 `uv run pytest tests/test_x.py -q`），在项目根执行
- `context_files`：只读参考文件

流程：
1. 备份 `files` 当前内容到 `.local-coder/jobs/<job_id>/before/`
2. 组装提示：spec + 允许修改文件的当前内容 + 参考文件（超出预算则截断参考文件并在结果里注明）
3. 开思考调用模型，输出用 JSON schema 约束为编辑列表：
   `{"edits":[{"path","search","replace"}], "new_files":[{"path","content"}], "notes"}`
   - `search` 必须在文件中**唯一精确匹配**；不匹配或路径不在 `files` 里 → 当作一次失败，把原因反馈给模型重试
4. 应用编辑，运行 `test_cmd`（超时默认 300 秒）
5. 测试失败 → 用 `local_digest` 的同一逻辑把输出压缩成失败清单，连同当前 diff 一起反馈，进入下一轮；最多 `max_attempts` 轮
6. 返回：`status`（passed / failed / error）、统一 diff、测试摘要、轮数、本地 token 统计、`job_id`
- 不论成败**都不自动还原**：由云端看 diff 决定接受还是调用 `local_revert(job_id)`

### 6.2 `local_read(paths, question, max_answer_words=300)`
- `paths` 可以是文件或目录（目录按 .gitignore 过滤、跳过二进制）
- 总量在预算内：一次问答；超出：按文件切块逐块提取要点，再汇总（map-reduce）
- 关思考；返回答案 + 引用的文件:行号 + 本地 token 统计

### 6.3 `local_digest(cmd=None, text=None, focus=None)`
- 二选一：执行命令（项目根，超时 300 秒）或直接给文本
- 关思考，JSON 输出：`{"ok", "failures":[{"id","reason","location"}], "summary"}`
- 输出很短时（< 2K token）不调用模型，直接原样返回，省时间

### 6.4 `local_revert(job_id)` / `local_status()`
- revert：用备份还原该任务动过的文件，删除它新建的文件
- status：llama-server 是否在线、显存/内存占用、最近任务、累计本地 token

### 6.5 长期记忆 `local_memory(action, name=None, content=None, description=None, sources=[])`

用户要求：像 Claude 的记忆一样，单独一个文件夹存长期记忆，合适的内容才存，**由 Claude 主导**。

- 位置：`<root>/.local-coder/memory/`，每条记忆一个 `<name>.md`（frontmatter：name、description、sources 及每个来源文件的 sha256、created、updated），外加索引 `MEMORY.md`（每条一行：`- [name](name.md) — description`）
- 谁来写：**只有 Claude 通过 `local_memory(action="save")` 写入**。本地模型不直接写
  - `local_read` 和 `local_implement` 的结果里附带 `memory_candidates`：本地模型认为值得记住的 0–3 条短句（如"项目的测试入口是 X"、"模块 A 负责 B"），由 Claude 决定存不存、怎么改写
  - `local_read` 增加参数 `remember: str | None`：Claude 给出名字时，把这次的答案连同来源文件哈希直接存为记忆
- 怎么用：
  - `action="list"` 返回索引，并标出**过期**的条目（任一来源文件的哈希变了）
  - `action="get"` 返回全文；`"delete"` 删除
  - 本地模型的每次调用自动带上 `MEMORY.md` 索引（只是一行行描述，很短）；来源文件和本次请求涉及的文件有交集、且未过期的记忆，自动附上全文
- 预算：自动附带的记忆合计不超过 3000 token，超出按更新时间取最新的
- 不存：密钥、黑名单文件内容、单次任务的临时信息（保存时若内容命中黑名单模式中的文件名或像密钥的字符串 `sk-`/`-----BEGIN`，拒绝保存）

### 6.6 审查—打回—学习闭环（用户追加要求）

Claude 拿到 `local_implement` 的结果后**必须审查**：正确性（是否满足规格、边界情况、测试是否真的覆盖）
和规范性（命名、结构、项目约定、多余改动）。不满意时：

1. **打回**：`local_revise(job_id, feedback, max_attempts=3)`
   - 在**同一个任务**上继续：沿用原规格、允许修改的文件、测试命令、参考文件（存在任务的 meta.json 里）
   - 提示 = 原规格 + "审查意见（必须逐条落实）" + 当前 diff + 当前文件内容
   - 同样自测循环，返回新的 diff（相对**最初状态**），`local_revert(job_id)` 仍然回到最初状态
   - 每次打回记一轮 `revisions`，写入任务日志
2. **学习**：审查中发现的、以后也适用的规则（如"函数要有类型注解"、"不要吞异常"、"本项目用 pathlib"），
   由 Claude 写入记忆：
   - **不关联来源文件的记忆 = 全项目通用规则，每次调用本地模型都完整附上**（仍受 3000 token 总预算限制，通用规则优先）
   - `local_memory(action="append", name, content)`：往已有记忆末尾追加一条（如一条 `review-lessons` 记忆持续积累）；
     不存在则新建（此时需要 description）
3. 循环直到 Claude 接受，或 Claude 判断本地做不好时自己接手（并 `local_revert` 或在本地结果上自己改）

## 7. 子代理能不能直接用 A

能。Claude Code 的子代理默认继承主会话的 MCP 工具，也可以在定义里只列出 `mcp__local-coder__*`。
提供 `.claude/agents/local-delegate.md`：
- 用途：主代理把"规格 + 测试命令"交给它，它负责调用 `local_implement`、看结果、必要时补一轮更清楚的规格，
  最后只把"通过/失败 + diff 摘要"交回主代理，让主会话上下文保持干净
- 模型：Haiku（便宜）；主代理也可以不用子代理、直接调工具
- 实现时要实测确认：子代理里 MCP 工具可见、长时间工具调用不会被超时打断

## 8. Claude Code 侧的引导

在使用项目的 CLAUDE.md（或用户级 CLAUDE.md）加一段委托规则：
- 需要读 > 300 行的文件/目录只为回答一个问题 → `local_read`
- 跑测试/构建只为看失败原因 → `local_digest`
- 能写出明确规格 + 测试命令的实现/修 bug/重构 → `local_implement`（或 local-delegate 子代理）
- 设计、跨模块决策、安全相关代码、最终验收 → 云端自己做
- 接受本地代码前必须看 diff 和测试结果

## 9. 错误处理

- llama-server 起不来 / 显存不足：工具立即返回 `error` 和原因，CC 自己做，不卡住
- 模型输出 JSON 解析失败：重试 3 次后返回 `error`
- 思考超长（到达预算）：按当轮失败处理并反馈"请直接给出结果"
- 任务锁被占用：返回 `busy`，不排队等待（避免 CC 长时间挂起）

## 10. 安全

- 只写 `files` 白名单内、且位于项目根之下的路径；拒绝 `..` 和绝对路径
- 只读工具遵循同一黑名单（`.env`、`*.pem`、`*.key`、`.ssh`、`AppData` 等），可在 config.toml 增补
- 命令只来自 CC 的参数，本地模型的输出不会被当作命令执行
- llama-server 只监听 127.0.0.1

## 11. 测试

- 单元测试：编辑应用（唯一匹配/不匹配/越界路径）、备份还原、预算切块、配置加载
- 集成测试（需本地模型，标记为慢）：用 bench 的 t1–t5 跑一遍三个工具
- 验收场景：在一个示例 Python 项目里，CC 给出规格和测试 → `local_implement` 通过 → CC 审 diff 接受；
  再故意给错规格 → 失败 → `local_revert` 还原干净

## 12. 实现前补充的决定（设计者的判断，可推翻）

- **项目根**：每个工具都有可选参数 `root`（绝对路径），默认取 MCP 服务进程的工作目录；CLAUDE.md 要求 CC 传绝对路径
- **不依赖 git**：diff 由备份和当前文件用 difflib 生成，非 git 项目也能用
- **任务目录**：`<root>/.local-coder/`，首次创建时在里面放一个内容为 `*` 的 .gitignore，避免被提交
- **多个 CC 会话同时开**：每个会话会各起一个 MCP 服务进程。约定：
  - 启动前先探测 8080 端口健康，已在运行就复用，不重复启动
  - 任务锁用全局文件锁 `%LOCALAPPDATA%\local-coder\job.lock`，跨进程互斥
  - 最近使用时间写入 `%LOCALAPPDATA%\local-coder\last_used`；只有启动 llama-server 的那个进程负责空闲关闭，它读这个时间戳判断
- **注册方式**：用户级注册（所有项目可用），命令为 `uv run --project D:\PythonProject\qwen local-coder`
- **思考预算**：llama-server 全局 `--reasoning-budget 8192`；按请求只切换开/关思考

## 13. 留给实现时决定

- FastMCP 与 Claude Code 的工具超时配置（`MCP_TOOL_TIMEOUT`），需要实测
- 空闲关闭时间默认 10 分钟，可配
- token 预算的具体切分比例
- 日志格式（JSONL，位于 `.local-coder/log.jsonl`）
