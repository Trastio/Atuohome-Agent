# agent-orchestration Specification

## Purpose
定义 Agent 核心循环、四种模式路由（含年款查询）、SSE 流式返回、LLM 客户端管理的规范。Agent 接收用户消息后通过意图分类选择模式，在 AgentLoop 中通过 LLM Function Calling 自主调用工具，直到生成最终回答。

## Requirements
### Requirement: Agent 核心循环

系统 SHALL 实现 Agent 核心循环，接收用户消息后依次执行：理解意图 → 规划步骤 → 调用工具（可多次）→ 整合结果 → 返回响应。循环持续直到模型判断任务完成。

系统 SHALL 支持工具调用失败时自动重试，并将错误信息反馈给模型以调整下一步行动。连续3次工具错误时自动终止循环。

系统 SHALL 限制单次对话中工具调用总次数不超过 MAX_TOOL_CALLS（默认12次）。超过限制时，系统注入一条用户消息"请基于以上已获取的数据直接生成最终回答，不要再调用任何工具"，引导模型基于已有数据生成回答，而非直接终止。

系统 SHALL 正确处理 LLM 返回的 `finish_reason=length` 情况。当模型因 max_tokens 限制被截断时，系统保存已生成的内容并返回给用户，附加截断提示，而非继续循环导致内容重复生成。

系统 SHALL 在流式响应的所有退出路径（正常完成、异常中断）中正确处理异常，包括 LLM 流初始化失败和流迭代中的连接中断。异常发生时返回用户友好的错误提示，而非让连接挂起。

#### Scenario: 单工具调用完成查询

- **WHEN** 用户问"元UP 2025款的续航是多少"
- **THEN** 系统调用 `search_cars` → `get_model_detail` → `get_config` 工具获取配置数据，从配置中提取续航信息，生成自然语言回答

#### Scenario: 多工具调用完成对比

- **WHEN** 用户问"元UP活力版和智驾版差在哪"
- **THEN** 系统先后调用 `search_cars` → `get_trims` → `compare_configs` 获取差异，整合为对比结果返回

#### Scenario: 工具调用失败自动处理

- **WHEN** 某工具调用返回错误（如 403 反爬拦截）
- **THEN** 系统将错误信息反馈给模型，模型决定是否尝试替代方案或告知用户

#### Scenario: 工具调用次数超限

- **WHEN** Agent 在单次对话中累计调用工具超过 MAX_TOOL_CALLS 次
- **THEN** 系统注入提示消息，引导模型基于已获取数据生成最终回答，而非继续调用工具

#### Scenario: LLM 回复被 max_tokens 截断

- **WHEN** LLM 因 max_tokens 限制返回 finish_reason=length
- **THEN** 系统保存已生成的部分内容返回给用户，附加"回复内容过长，已截断"提示，不进入下一轮循环

#### Scenario: SSE 连接中断处理

- **WHEN** 流式响应过程中发生 ReadError 或 RemoteProtocolError
- **THEN** 系统关闭当前 Response 对象，返回用户友好的错误提示，而非让连接挂起

### Requirement: 四种 Agent 模式

系统 SHALL 支持四种 Agent 模式，通过不同的 System Prompt 和工具调用策略区分行为。

- **对话 Agent（chat）**：自由问答，快速响应用户的单次查询或追问
- **对比 Agent（compare）**：识别对比意图后，自动拉取涉及车型的完整数据再做对比
- **决策 Agent（decision）**：识别购车建议意图后，主动引出用户偏好，加权打分后给出推荐
- **市场分析 Agent（market_analysis）**：识别深入分析意图后，判断是否为后台任务

意图分类基于关键词匹配（`router.py`），按优先级依次检查：对比关键词 → 决策关键词 → 年款关键词 → 报告关键词 → 市场关键词 → 默认对话模式。

系统 SHALL 支持年款查询意图识别。当用户消息包含"年款""改款""换代""第几代"等关键词时，系统路由到对话 Agent 模式，使用 search_cars 和 get_model_detail 工具获取车型年款信息。

每种模式的 System Prompt SHALL 包含工具调用输出规则：调用工具时不输出文字说明，直接调用工具；工具返回数据后直接生成最终回答，不重复之前说过的内容。

#### Scenario: 对比意图自动切换

- **WHEN** 用户消息包含对比意图（如"相比""哪个好""差别""版型对比"等关键词）
- **THEN** 系统切换为对比 Agent 模式，确保先获取所有车型数据再生成对比结果

#### Scenario: 购车建议意图自动切换

- **WHEN** 用户消息明确询问购车推荐（如"买哪个""推荐哪款""购车决策"）
- **THEN** 系统切换为决策 Agent 模式，响应中先询问用户的偏好维度排序

#### Scenario: 年款查询意图识别

- **WHEN** 用户消息包含"年款""改款""换代"等关键词
- **THEN** 系统路由到对话 Agent 模式，使用工具获取车型年款信息

#### Scenario: 报告生成意图切换

- **WHEN** 用户消息包含"报告""购车报告""生成报告"等关键词
- **THEN** 系统切换为市场分析模式，可调用 `generate_report` 生成完整购车分析报告

### Requirement: SSE 流式返回

系统 SHALL 通过 Server-Sent Events 协议流式返回 Agent 的响应内容，包括文本 token、工具调用状态（工具名 + 进度）、错误信息。

系统 SHALL 在检测到 LLM 同时输出 content 和 tool_calls 时，发送 `event: clear_text` 事件清除前端已显示的中间思考文字，避免工具调用前的思考文字残留在最终回复中。

#### Scenario: 流式返回文本和工具状态

- **WHEN** Agent 在处理过程中调用工具
- **THEN** 系统先发送 `event: tool_call` 包含工具名和参数，工具完成后发送 `event: tool_result` 包含结果摘要，最后发送 `event: text` 包含模型生成的回复文本

#### Scenario: 连续工具错误终止

- **WHEN** Agent 连续3次工具调用均返回错误
- **THEN** 系统终止当前 Agent 循环，返回"当前搜索和抓取工具暂时不可用"提示

#### Scenario: 工具调用前清除中间文字

- **WHEN** LLM 在流式输出中先输出了文字内容，随后又输出了 tool_calls
- **THEN** 系统发送 `event: clear_text` 事件，前端收到后清空已显示的文字内容

### Requirement: 意图识别与模式路由

系统 SHALL 在收到用户消息后，首先进行轻量意图分类（查询/对比/推荐/年款/分析），然后路由到对应的 Agent 模式。分类失败时默认使用对话 Agent。

#### Scenario: 模糊意图默认对话模式

- **WHEN** 用户消息意图不明确（无法判断要查询、对比还是推荐）
- **THEN** 系统默认使用对话 Agent，自然回答并追问用户意图

### Requirement: LLM 客户端管理

系统 SHALL 实现多提供商 LLM 客户端，支持主提供商 + 降级提供商自动切换。

系统 SHALL 在流式响应的所有退出路径（正常完成、异常中断）中正确关闭 httpx Response 对象，防止连接泄漏。

系统 SHALL 支持推理模型适配：检测模型名称中的推理模型特征（如 deepseek-r1、o1），自动禁用 temperature 参数。

系统 SHALL 对推理模型正确处理 reasoning_content 字段。当使用推理模型时，assistant 消息中的 reasoning_content 必须保留并传回 API；当使用非推理模型时，reasoning_content 必须从消息中移除，避免 API 返回 400 错误。

系统 SHALL 对非工具调用的 LLM 请求实现 TTL 内存缓存（5分钟），减少重复调用。

系统 SHALL 在发送消息给 LLM 前验证消息序列完整性，确保所有包含 tool_calls 的 assistant 消息后都有对应的 tool result 消息。缺失的 tool result 应自动补全为错误消息，避免 API 返回 "insufficient tool messages" 错误。

#### Scenario: 主提供商失败自动降级

- **WHEN** 主 LLM 提供商返回错误或连接超时
- **THEN** 系统自动切换到降级提供商重试请求

#### Scenario: 流式响应连接中断

- **WHEN** 流式响应过程中发生 ReadError 或 RemoteProtocolError
- **THEN** 系统关闭当前 Response 对象，尝试下一个提供商重新发起请求

#### Scenario: 推理模型 reasoning_content 处理

- **WHEN** 使用 DeepSeek-R1 等推理模型，assistant 消息包含 reasoning_content
- **THEN** 系统保留 reasoning_content 字段并传回 API，满足推理模型的上下文要求

#### Scenario: 非推理模型 reasoning_content 清理

- **WHEN** 使用非推理模型，assistant 消息包含 reasoning_content
- **THEN** 系统移除 reasoning_content 字段，避免 API 返回 400 Bad Request

#### Scenario: 消息序列完整性验证

- **WHEN** 上下文压缩后，某条 assistant 消息包含 tool_calls 但后续缺少对应的 tool result
- **THEN** 系统自动补全缺失的 tool result 消息（内容为"工具结果已因上下文压缩而丢失"），确保消息序列完整
