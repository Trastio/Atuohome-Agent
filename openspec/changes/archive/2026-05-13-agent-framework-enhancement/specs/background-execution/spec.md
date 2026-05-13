# Background Execution Specification

## Purpose
定义耗时操作的异步执行机制。Background Task 管"怎么执行"——管理并发、重试、超时。不关心业务含义。

## Requirements

### Requirement: 后台任务提交

系统 SHALL 提供 BackgroundManager，支持提交异步执行的任务。

每个后台任务 SHALL 包含：task_id（UUID）、task_type（执行器名称）、params（参数 dict）、status、priority、created_at。

提交任务时 SHALL 立即返回 task_id，不阻塞调用者。

#### Scenario: 提交口碑采集任务

- **WHEN** Agent 调用 `background_run(task_type="fetch_reviews", params={"model_id": "7538"})`
- **THEN** 系统立即返回 task_id，采集在后台线程/协程中执行

### Requirement: 并发控制

系统 SHALL 使用 Semaphore 限制同时运行的后台任务数量。主 Agent 的 BackgroundManager 并发限制 SHALL 为 5。

系统 SHALL 使用优先级队列（heapq）管理待执行任务，high 优先级任务优先执行。

#### Scenario: 并发限制

- **WHEN** 已有 5 个后台任务运行中，第 6 个任务提交
- **THEN** 第 6 个任务在优先级队列中等待，直到有任务完成释放信号量

### Requirement: 任务执行器注册

系统 SHALL 支持通过 `register_executor(task_type, executor_fn)` 注册任务类型对应的执行函数。

执行函数 SHALL 为 async 函数，接收 params dict 作为参数，返回结果 dict。

#### Scenario: 注册执行器

- **WHEN** 应用启动时调用 `register_executor("fetch_reviews", fetch_reviews_executor)`
- **THEN** 后续提交 task_type="fetch_reviews" 的任务将使用该执行器执行

### Requirement: 分级重试 + 指数退避

系统 SHALL 支持可配置的重试策略：max_retries（默认3）、backoff 策略（exponential）、initial_delay（默认1秒）、max_delay（默认60秒）。

指数退避时间计算：`min(initial_delay * 2^attempt, max_delay)`。

重试次数用尽后，任务 SHALL 标记为 failed。

#### Scenario: API 限流后重试

- **WHEN** fetch_reviews 执行器返回 429 错误
- **THEN** 系统等待 1s → 2s → 4s 后重试，3次重试用尽后标记 failed

### Requirement: 可配置超时 + 优雅终止

系统 SHALL 支持为每个任务类型配置超时时间。

任务执行超过超时时间后 SHALL 被取消（asyncio.wait_for），并标记为 failed（failed_reason="Timeout"）。

超时后 SHALL 释放信号量并清理资源。

#### Scenario: 任务超时取消

- **WHEN** fetch_reviews 执行超过 300 秒（配置的超时时间）
- **THEN** asyncio.wait_for 抛出 TimeoutError，任务标记为 failed，释放信号量

### Requirement: 状态持久化

系统 SHALL 将运行中任务的注册表持久化到 `.tasks/background_registry.json`。

每次任务状态变更时 SHALL 更新注册表文件。

#### Scenario: 任务状态持久化

- **WHEN** 任务从 pending 变为 running
- **THEN** background_registry.json 中该任务的状态更新为 running

### Requirement: 进程重启恢复

系统 SHALL 在 BackgroundManager 初始化时读取 background_registry.json。

对于状态为 running 的任务（进程中断前未完成），系统 SHALL 将其标记为 failed（failed_reason="进程中断"），由 Task System 或 LLM 决定后续处理。

#### Scenario: 恢复中断的任务

- **WHEN** 进程重启，存在 running 状态的后台任务
- **THEN** 系统将其标记为 failed，释放信号量配额

### Requirement: 与 Task System 的软协同

BackgroundManager SHALL NOT 直接调用 TaskManager。

BackgroundManager 完成任务后 SHALL 通过回调通知外部组件（如 TaskManager）。

TaskManager 可订阅 BackgroundManager 的完成/失败事件，自动更新对应的任务状态。

两者之间的连接 SHALL 在应用启动时配置，而非硬编码在任一组件内部。

#### Scenario: 软协同流程

- **WHEN** BackgroundManager 完成 fetch_reviews 任务
- **THEN** BackgroundManager 调用注册的回调函数（如 TaskManager 的 _on_bg_completed）
- **THEN** TaskManager 更新对应任务的状态为 completed

### Requirement: Subagent 的独立 BackgroundManager

Subagent SHALL 使用独立的 BackgroundManager 实例，与主 Agent 隔离。

Subagent 的 BackgroundManager 并发限制 SHALL 为 Semaphore(2)。

Subagent 的 BackgroundManager SHALL NOT 持久化到文件（Subagent 生命周期短）。

#### Scenario: Subagent 并行采集

- **WHEN** Subagent 需要采集 3 款车型的口碑
- **THEN** Subagent 通过独立 BackgroundManager（Semaphore(2)）并行提交，最多 2 个同时执行
