## 本地模型委托（local-coder MCP）

本机有本地模型（Qwen3.6-35B-A3B），通过 `local-coder` MCP 工具调用，用来节省云端 token。所有调用都传 `root`（项目绝对路径）。

何时委托：
- 需要读 > 300 行的文件或整个目录，只为回答一个具体问题 → `local_read`
- 跑测试 / 构建 / lint 只为看哪里失败 → `local_digest(cmd=...)`
- 能写出明确规格（名字、输入输出、边界情况）+ 测试命令的实现、修 bug、局部重构 → `local_implement`
  （或交给 `local-delegate` 子代理，让主会话上下文更干净）

自己做：
- 设计、跨模块决策、安全相关代码、写规格和测试、最终验收

规则：
- 接受本地代码前必须看 diff 和测试结果；不满意就 `local_revert(job_id)`
- 本地模型最常见的错误是漏掉规格里的细节，所以规格要逐条写清楚，并让测试覆盖这些细节
- 工具返回 `busy` 或 `error` 时自己做，不要反复重试
- 长期记忆由你维护：结果里的 `memory_candidates` 只是建议；值得长期保留的（架构、约定、怎么运行）用
  `local_memory(action="save")` 存，`local_read(..., remember="名字")` 可直接把答案存为记忆；不存密钥和临时信息
