# Subagent System Specification

## Purpose
定义复杂任务的隔离执行机制。Subagent 是主 Agent 的"临时助手"——独立上下文运行，返回摘要。内置 Todo Write + Nag Reminder + 独立三层压缩 + 独立 Background Manager。

## Requirements

### Requirement: Subagent 创建与执行

系统 SHALL 提供 `spawn_subagent` 工具，主 Agent 可调用以创建子 Agent 执行复杂任务。

Subagent SHALL 在独立上下文中运行（messages=[]），不共享主 Agent 的对话历史。

Subagent SHALL 使用与主 Agent 相同的 LLM 客户端和工具注册表。

Subagent 的最大迭代次数 SHALL 为 20（可配置）。

Subagent 完成后 SHALL 仅返回摘要文本，不返回完整对话历史。主 Agent 的上下文保持干净。

#### Scenario: 复杂调研任务

- **WHEN** 用户要求"详细分析10-15万纯电SUV市场"
- **THEN** 主 Agent 调用 `spawn_subagent(task="调研10-15万纯电SUV...", focus="市场调研", mode="market_analysis")`，Subagent 独立运行并返回摘要

#### Scenario: 简单查询不触发 Subagent

- **WHEN** 用户问"元UP续航多少"
- **THEN** 主 Agent 直接使用 get_config 工具回答，不创建 Subagent

### Requirement: Todo Write 机制

Subagent SHALL 内置 TodoManager，用于规划工作步骤。

TodoManager SHALL 在内存中存储 todo 列表（不持久化——"它是执行者的便利贴"）。

每个 todo 项 SHALL 包含：id（字符串）、text（描述）、status（pending/in_progress/completed）。

TodoManager SHALL 限制最多 20 个 todo 项。

TodoManager SHALL 限制同一时间只有 1 个 todo 项为 in_progress 状态。

TodoManager 的 `render()` 方法 SHALL 返回结构化的进度视图，包含完成计数。

#### Scenario: Subagent 规划调研步骤

- **WHEN** Subagent 开始执行"调研3款车型"
- **THEN** Subagent 调用 `todo` 工具更新步骤：
  [ ] #1: 搜索元UP配置
  [ ] #2: 搜索启源Q05配置
  [ ] #3: 对比配置差异
  [>] #4: 生成对比摘要

### Requirement: Nag Reminder 机制

Subagent 的 AgentLoop SHALL 跟踪 `rounds_since_todo` 计数器。

当 `rounds_since_todo >= 3` 时，系统 SHALL 注入一条提醒消息，包含当前任务目标，强制 Subagent 保持规划意识。

Subagent 调用 `todo` 工具后，`rounds_since_todo` SHALL 重置为 0。

#### Scenario: Subagent 忘记更新 todo

- **WHEN** Subagent 连续 3 轮工具调用未使用 `todo` 工具
- **THEN** 系统注入 `<reminder>Update your todos. You are working on: [任务描述]</reminder>` 消息

### Requirement: 压缩与 Todo 的协调

当 Subagent 触发 auto_compact 时，系统 SHALL 在截断前将当前 TodoManager 的快照注入 messages（`<todo_snapshot>` 标签）。

auto_compact 执行后，系统 SHALL 重置 `rounds_since_todo` 为 0。

这两个操作 SHALL 同时执行，确保压缩不会导致 todo 信息和 reminder 计数同时失效。

#### Scenario: 压缩保护 todo 状态

- **WHEN** Subagent 的消息数超过 8 条，触发 auto_compact
- **THEN** 系统在截断前注入 todo 快照，截断后重置 rounds_since_todo

### Requirement: Subagent 的 Background Manager

Subagent SHALL 使用独立的 BackgroundManager 实例，与主 Agent 的 BackgroundManager 隔离。

Subagent 的 BackgroundManager 并发限制 SHALL 为 Semaphore(2)。

Subagent 内部使用 Background Task 是"同步壳内的并行加速器"——不改变 Subagent 对主 Agent 的阻塞契约，只是内部更快。

#### Scenario: Subagent 并行采集

- **WHEN** Subagent 需要采集 3 款车型的口碑
- **THEN** Subagent 通过独立 BackgroundManager 并行提交 3 个 fetch_reviews 任务，等待全部完成后继续
