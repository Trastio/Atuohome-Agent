# agent-orchestration Specification

## Purpose
TBD - created by archiving change agent-architecture. Update Purpose after archive.
## Requirements
### Requirement: Agent 核心循环

系统 SHALL 实现 Agent 核心循环，接收用户消息后依次执行：理解意图 → 规划步骤 → 调用工具（可多次）→ 整合结果 → 返回响应。循环持续直到模型判断任务完成。

系统 SHALL 支持工具调用失败时自动重试一次，并将错误信息反馈给模型以调整下一步行动。

#### Scenario: 单工具调用完成查询

- **WHEN** 用户问"元UP 2025款的续航是多少"
- **THEN** 系统调用 `get_config` 工具获取配置数据，从配置中提取续航信息，生成自然语言回答

#### Scenario: 多工具调用完成对比

- **WHEN** 用户问"元UP活力版和智驾版差在哪"
- **THEN** 系统先后（或并行）调用 `get_trims` 获取版本信息，再调用 `compare_configs` 获取差异，整合为对比结果返回

#### Scenario: 工具调用失败自动处理

- **WHEN** 某工具调用返回错误（如 403 反爬拦截）
- **THEN** 系统将错误信息反馈给模型，模型决定是否尝试替代方案或告知用户

### Requirement: 四种 Agent 模式

系统 SHALL 支持四种 Agent 模式，通过不同的 System Prompt 和工具调用策略区分行为。

- **对话 Agent**：自由问答，快速响应用户的单次查询或追问
- **对比 Agent**：识别对比意图后，自动拉取涉及车型的完整数据再做对比
- **决策 Agent**：识别购车建议意图后，主动引出用户偏好，加权打分后给出推荐
- **市场分析 Agent**：识别深入分析意图后，判断是否为后台任务（耗时>30s 则切换为任务模式）

#### Scenario: 对比意图自动切换

- **WHEN** 用户消息包含对比意图（如"相比""哪个好""差别"等关键词）且涉及 2+ 车型
- **THEN** 系统切换为对比 Agent 模式，确保先获取所有车型数据再生成对比结果

#### Scenario: 购车建议意图自动切换

- **WHEN** 用户消息明确询问购车推荐（如"买哪个""推荐哪款""15万选什么"）
- **THEN** 系统切换为决策 Agent 模式，响应中先询问用户的偏好维度排序

#### Scenario: 分析任务判断为后台任务

- **WHEN** 用户请求全量采集某车型口碑或多车型竞品分析
- **THEN** 系统返回任务 ID 和初始状态，转为后台任务模式执行

### Requirement: SSE 流式返回

系统 SHALL 通过 Server-Sent Events 协议流式返回 Agent 的响应内容，包括文本 token、工具调用状态（工具名 + 进度）、错误信息。

#### Scenario: 流式返回文本和工具状态

- **WHEN** Agent 在处理过程中调用工具
- **THEN** 系统先发送 `event: tool_call` 包含工具名和参数，工具完成后发送 `event: tool_result` 包含结果摘要，最后发送 `event: text` 包含模型生成的回复文本

#### Scenario: 用户中途取消

- **WHEN** 用户在 Agent 执行过程中发送取消请求
- **THEN** 系统终止当前 Agent 循环，保留已完成的部分结果，返回"已取消"

### Requirement: 意图识别与模式路由

系统 SHALL 在收到用户消息后，首先进行轻量意图分类（查询/对比/推荐/分析），然后路由到对应的 Agent 模式。分类失败时默认使用对话 Agent。

#### Scenario: 模糊意图默认对话模式

- **WHEN** 用户消息意图不明确（无法判断要查询、对比还是推荐）
- **THEN** 系统默认使用对话 Agent，自然回答并追问用户意图

