# Context Compression Specification

## Purpose
定义三层差异化上下文压缩机制。主 Agent 和 Subagent 采用不同策略，在保证对话质量的前提下最大化上下文利用率。

## Requirements

### Requirement: 主 Agent 三层压缩

系统 SHALL 为主 Agent 实现三层压缩策略：micro_compact → auto_compact → manual_compact。

每层压缩 SHALL 在前一层无法解决上下文超限时触发。

#### Layer 1: micro_compact（每轮执行）

系统 SHALL 每轮 AgentLoop 迭代前执行 micro_compact。

micro_compact SHALL 替换超过 `MICRO_COMPACT_MIN_LENGTH`（500字符）的旧 tool_result 为占位符，保留最近 `MICRO_COMPACT_KEEP_RECENT`（5）个完整 tool_result。

占位符格式：`[Previous: {tool_name} executed, result was {n} chars, now compacted]`。

#### Layer 2: auto_compact（阈值触发）

当 messages 的 token 估算超过 `AUTO_COMPACT_THRESHOLD`（100k tokens）时，系统 SHALL 触发 auto_compact。

auto_compact SHALL 先将完整对话保存到 `.transcripts/main_{timestamp}.jsonl`。

auto_compact SHALL 使用 LLM 生成对话摘要，包含：用户主要需求、已完成操作、当前讨论重点、需记住的关键信息。

auto_compact SHALL 用摘要消息替换旧对话，保留最近 `AUTO_COMPACT_KEEP_RECENT`（15）条完整消息。

#### Layer 3: manual_compact（LLM 主动调用）

系统 SHALL 提供 `compact_conversation` 工具，LLM 可主动调用触发压缩。

manual_compact 的行为与 auto_compact 相同（保存 transcript + LLM 摘要 + 保留近期消息）。

#### Scenario: 主 Agent 上下文逐步压缩

- **WHEN** 主 Agent 累积了大量对话历史
- **THEN** 系统按 micro → auto → manual 顺序依次触发压缩

### Requirement: Subagent 三层压缩

系统 SHALL 为 Subagent 实现简化的三层压缩策略。

#### Subagent Layer 1: micro_compact

保留最近 `MICRO_COMPACT_KEEP_RECENT`（2）个 tool result，超过 `MICRO_COMPACT_MIN_LENGTH`（300字符）的替换为 `[Previous result: {tool_name}]`。

#### Subagent Layer 2: auto_compact（简单截断）

当 messages 数量超过 `AUTO_COMPACT_MAX_MESSAGES`（8）时触发。

系统 SHALL 保留 system 消息 + 最近 `AUTO_COMPACT_KEEP_LAST`（4）条消息，其余直接截断。

Subagent 的 auto_compact SHALL NOT 保存 transcript 文件。

Subagent 的 auto_compact SHALL NOT 使用 LLM 生成摘要（直接截断）。

#### Subagent Layer 3: 无 manual_compact

Subagent SHALL NOT 提供 manual_compact 工具（生命周期太短，不需要 LLM 主动压缩）。

#### Scenario: Subagent 激进压缩

- **WHEN** Subagent 消息数超过 8 条
- **THEN** 系统截断旧消息，保留 system + 最近 4 条，不保存 transcript

### Requirement: 压缩保持 tool_calls 消息对完整

所有压缩策略（micro/auto/manual）SHALL 保持 assistant + tool_calls 消息与其对应的 tool result 消息的配对完整性。

当截断位置落在 assistant 消息（含 tool_calls）和其对应的 tool result 之间时，系统 SHALL 将截断点前移到该 assistant 消息之前。

压缩后 SHALL 清理孤立的 tool result 消息（没有对应 assistant tool_calls 的 tool result）。

#### Scenario: 截断保持消息对完整

- **WHEN** auto_compact 截断位置落在 assistant(tool_calls) 和 tool result 之间
- **THEN** 系统将截断点前移到该 assistant 消息之前，确保配对不分离

### Requirement: Subagent 压缩与 Todo 协调

当 Subagent 触发 auto_compact 时，系统 SHALL 在截断前将 TodoManager 的当前状态快照注入 messages（`<todo_snapshot>` 标签）。

auto_compact 执行后，系统 SHALL 重置 `rounds_since_todo` 计数器为 0。

这两个操作 SHALL 作为同一次压缩流程的原子操作，确保不会出现 todo 信息和 reminder 计数同时失效的情况。

#### Scenario: 压缩保护 todo 状态

- **WHEN** Subagent 触发 auto_compact
- **THEN** 系统注入 `<todo_snapshot>[ ] #1: 搜索... [>] #2: 对比...</todo_snapshot>`，截断后重置 rounds_since_todo=0

### Requirement: 差异化配置

| 参数 | 主 Agent | Subagent |
|------|---------|----------|
| micro 保留数 | 5 个 tool result | 2 个 tool result |
| micro 最小长度 | 500 字符 | 300 字符 |
| auto 触发阈值 | 100k tokens | 8 条消息 |
| auto 保留数量 | 15 条消息 | 4 条消息 |
| auto 保存 transcript | 是 | 否 |
| auto LLM 摘要 | 是 | 否 |
| manual 工具 | 是 | 否 |
