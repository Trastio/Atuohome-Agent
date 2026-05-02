# conversation-management Specification

## Purpose
TBD - created by archiving change agent-architecture. Update Purpose after archive.
## Requirements
### Requirement: 会话生命周期管理

系统 SHALL 支持创建新会话、恢复已有会话、结束会话。每个会话有唯一 ID，包含对话历史、创建时间、最后活跃时间。

系统 SHALL 在会话创建超过 24 小时无活动后自动标记为过期，不再加载到上下文。

#### Scenario: 创建新会话

- **WHEN** 用户首次打开聊天界面
- **THEN** 系统创建新会话，返回 session_id，初始化 System Prompt

#### Scenario: 恢复已有会话

- **WHEN** 用户携带 session_id 发送消息
- **THEN** 系统加载该会话的对话历史，追加新消息后继续 Agent 循环

#### Scenario: 会话过期

- **WHEN** 用户尝试恢复超过 24 小时无活动的会话
- **THEN** 系统返回"会话已过期"，建议创建新会话

### Requirement: 对话历史存储

系统 SHALL 持久化存储每轮对话的消息记录，包括：角色（user/assistant/tool）、内容、时间戳、关联的工具调用记录。

系统 SHALL 在加载会话时将历史消息转换为模型可接受的 messages 格式。

#### Scenario: 对话记录完整恢复

- **WHEN** 用户恢复 3 轮对话的会话
- **THEN** 系统加载全部 6 条消息（3 user + 3 assistant + 任何 tool 消息），重新组装为 messages 数组

### Requirement: 上下文窗口管理

系统 SHALL 在对话历史过长时（预估 token 数超过模型的 80% 上下文窗口），截断最早的消息，保留最近 N 轮完整对话和系统消息。

系统 SHALL 对较旧消息生成摘要，作为上下文前缀保留，确保 Agent 不丢失关键信息。

#### Scenario: 上下文超限截断

- **WHEN** 会话累积 15+ 轮对话，预估总 token 超过模型窗口的 80%
- **THEN** 系统保留最近 5 轮完整对话，对前 10 轮生成摘要（"之前用户问了...Agent 回答了..."），将摘要作为系统消息前缀

### Requirement: 用户偏好记忆

系统 SHALL 存储用户明确的偏好信息：预算范围、车型级别偏好、能源类型偏好、评价维度权重排序（续航/安全/舒适/颜值/性价比）。

系统 SHALL 在每次对话 Agent 运行时自动加载用户偏好，注入到 System Prompt 中。
系统 SHALL 在决策 Agent 收集到新偏好后自动更新存储。

#### Scenario: 自动加载偏好

- **WHEN** 已有偏好的用户（预算15万、偏好纯电SUV、续航优先）发起新会话问"推荐什么车"
- **THEN** System Prompt 自动注入"用户偏好：预算15万以内、纯电SUV、续航权重最高"，Agent 直接基于偏好筛选推荐

#### Scenario: 偏好更新

- **WHEN** 用户在对话中说"其实我预算可以到20万"
- **THEN** 系统更新 UserPreference 中预算上限为 20 万，后续查询按新预算执行

