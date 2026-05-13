# Task Management Specification

## Purpose
定义跨会话的任务状态管理机制。Task System 管"什么状态"——管理任务的生命周期、依赖关系、持久化。不关心任务如何执行。

## Requirements

### Requirement: 任务 CRUD

系统 SHALL 提供 TaskManager 类，支持任务的创建、读取、更新、删除。

每个任务 SHALL 至少包含以下字段：id（整数自增）、subject（描述）、status、priority（high/medium/low）、user_id、created_at、updated_at。

任务 SHALL 持久化到 `.tasks/task_{id}.json` 文件。

TaskManager 初始化时 SHALL 扫描 `.tasks/` 目录，恢复已有任务，确定 next_id。

#### Scenario: 创建任务

- **WHEN** 主 Agent 调用 `create_task(subject="15万纯电SUV分析")`
- **THEN** 系统创建 task_1.json，status=pending，返回任务 id

#### Scenario: 列出用户任务

- **WHEN** 主 Agent 调用 `task_list`
- **THEN** 返回用户所有任务，按优先级排序：high > medium > low

### Requirement: 任务状态流转

任务 SHALL 支持以下状态：pending → in_progress → completed | failed | skipped | cancelled。

当任务状态更新为 completed 时，系统 SHALL 自动从所有其他任务的 blocked_by 列表中移除该任务 id。

#### Scenario: 依赖任务自动解锁

- **WHEN** task_2 blocked_by=[1]，task_1 状态变为 completed
- **THEN** task_2 的 blocked_by 自动变为 []

### Requirement: 依赖关系

系统 SHALL 支持任务间的阻塞依赖关系（blocked_by / blocks）。

设置依赖关系时 SHALL 双向同步：A blocks B 意味着 B blocked_by A。

依赖关系更新 SHALL 持久化到 JSON 文件。

#### Scenario: 创建依赖链

- **WHEN** 主 Agent 创建任务链：搜索(1) → 对比(2) → 建议(3)
- **THEN** task_2.blocked_by=[1]，task_3.blocked_by=[2]

### Requirement: 子任务分解

系统 SHALL 支持将复杂任务分解为子任务，通过 parent_id 字段关联。

取消主任务时 SHALL 级联取消所有子任务。

#### Scenario: 分解购车分析任务

- **WHEN** 主 Agent 创建"15万纯电SUV全面分析"主任务
- **THEN** 可创建子任务：搜索车型、获取配置、采集口碑、生成建议

### Requirement: 任务优先级

系统 SHALL 支持三级优先级：high、medium、low。

task_list 工具 SHALL 按优先级排序返回任务列表。

#### Scenario: 多任务优先级排序

- **WHEN** 用户有 high 优先级的"15万纯电SUV分析"和 low 优先级的"20万插混轿车调研"
- **THEN** task_list 先返回 high 优先级任务

### Requirement: 任务超时

系统 SHALL 支持为任务设置超时时间（timeout 字段，单位秒）。

系统 SHALL 提供超时检查方法，检测 in_progress 状态超过 timeout 的任务。

#### Scenario: 任务超时检测

- **WHEN** task_1.status=in_progress，started_at 趝今超过 300 秒，timeout=300
- **THEN** check_timeout(task_1) 返回 True

### Requirement: 失败处理

任务 SHALL 包含 failed_reason 字段（字符串，记录失败原因）。

任务 SHALL 包含 skipped_reason 字段（字符串，记录跳过原因）。

失败处理策略 SHALL NOT 编码在 TaskManager 中，而是交给 LLM 决策。LLM 读取 failed_reason 后自主判断：阻塞等待重试 / 跳过继续 / 级联标记失败。

#### Scenario: LLM 决策失败传播

- **WHEN** task_1 失败（failed_reason="429 Too Many Requests"），task_2 依赖 task_1
- **THEN** Task System 仅记录状态，LLM 读取原因后自主决定 task_2 的处理方式

### Requirement: 进程重启恢复

系统 SHALL 在 TaskManager 初始化时扫描 `.tasks/` 目录恢复所有任务。

对于状态为 in_progress 的任务（可能因进程中断而未完成），系统 SHALL 保持其状态不变，由 LLM 决策后续处理。

#### Scenario: 进程重启后恢复

- **WHEN** 进程重启，存在 task_1.json（status=in_progress）
- **THEN** TaskManager 加载该任务，LLM 可查询并决定是否重试或标记失败
