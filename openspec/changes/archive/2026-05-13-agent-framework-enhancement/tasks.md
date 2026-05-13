## 0. Mode 机制废弃

- [ ] 0.1 废弃 `src/agent/router.py` 中的 classify_intent() 函数及相关关键词列表
- [ ] 0.2 合并 `src/agent/prompts.py` 中的四种 mode prompt 为统一 System Prompt：告知 LLM 全部能力（搜索、对比、分析、推荐、报告），不限定视角
- [ ] 0.3 修改 `src/api/chat_routes.py`：移除 mode 参数依赖，使用统一 System Prompt
- [ ] 0.4 修改 `src/api/schemas.py`：移除 ChatRequest 中的 mode 字段
- [ ] 0.5 修改工具注册：主 Agent 不再按 mode tag 过滤工具，全量工具暴露给 LLM
- [ ] 0.6 验证：同一问题（如"15万纯电SUV推荐"）不同表述产生不同工具路径，LLM 自主决定分析角度

## 1. Skill Loading

- [ ] 1.1 实现 SkillLoader 类：扫描 `skills/*/SKILL.md`，解析 YAML frontmatter，建立 name→{meta, body} 映射
- [ ] 1.2 实现 `get_descriptions()` 方法：返回技能索引列表（name + description）
- [ ] 1.3 实现 `get_content(name)` 方法：返回技能完整内容，技能不存在时返回错误并列出可用技能
- [ ] 1.4 创建技能文件：`skills/automotive/SKILL.md`（电池续航计算、性能参数解读、配置要点分析）
- [ ] 1.5 创建技能文件：`skills/market/SKILL.md`（市场分析方法、竞品对比框架、销量数据解读）
- [ ] 1.6 创建技能文件：`skills/config/SKILL.md`（配置对比维度、差异识别方法、关键参数说明）
- [ ] 1.7 创建技能文件：`skills/decision/SKILL.md`（购车决策框架、评分标准、推荐逻辑）
- [ ] 1.8 实现 `load_skill` 工具函数：调用 SkillLoader.get_content，注册到 ToolRegistry
- [ ] 1.9 更新工具描述：引导信息只在工具描述中，System Prompt 不包含 skill 相关引导
- [ ] 1.10 验证：不同表述的相似问题，LLM 的工具调用路径存在自然变化，不出现路径固化

## 2. Subagent System

- [ ] 2.1 实现 SubagentRunner 类：独立上下文（messages=[]），独立 LLM 客户端，共享 ToolRegistry
- [ ] 2.2 实现 `spawn_subagent` 工具函数：创建 Subagent，传入 task/focus 参数，返回摘要
- [ ] 2.3 实现 TodoManager 类：内存存储，支持 update(items) 和 render()，最多 20 项，仅 1 个 in_progress
- [ ] 2.4 实现 `todo` 工具函数：调用 TodoManager.update，返回渲染后的进度视图
- [ ] 2.5 实现 Nag Reminder：跟踪 rounds_since_todo 计数器，>=3 时注入提醒消息（含当前任务目标）
- [ ] 2.6 实现 Subagent 的独立 BackgroundManager：Semaphore(2)，不持久化，与主 Agent 隔离
- [ ] 2.7 实现压缩与 Todo 协调：auto_compact 前注入 todo_snapshot，截断后重置 rounds_since_todo
- [ ] 2.8 验证：Subagent 执行复杂任务时，todo 规划正确，nag reminder 生效，摘要完整返回

## 3. Task Management

- [ ] 3.1 实现 TaskManager 类：CRUD 操作，持久化到 `.tasks/task_{id}.json`
- [ ] 3.2 实现依赖关系：blocked_by / blocks 双向同步，completed 时自动解锁依赖任务
- [ ] 3.3 实现子任务分解：parent_id 字段，取消主任务时级联取消子任务
- [ ] 3.4 实现任务优先级：high/medium/low 三级，task_list 按优先级排序
- [ ] 3.5 实现任务超时：timeout 字段，check_timeout 方法
- [ ] 3.6 实现失败处理：failed_reason、skipped_reason、retry_count、max_retries 字段
- [ ] 3.7 实现 skipped 状态：LLM 可通过 update_task 设置 skipped 状态和 skipped_reason
- [ ] 3.8 实现进程重启恢复：初始化时扫描 `.tasks/` 目录，加载已有任务
- [ ] 3.9 注册 Task 工具到 ToolRegistry：create_task、task_list、task_get、task_update、task_cancel
- [ ] 3.10 验证：创建依赖链 → 完成 task_1 → task_2 自动解锁 → 取消主任务 → 子任务级联取消

## 4. Background Execution

- [ ] 4.1 实现 BackgroundManager 类：提交任务、管理运行中任务、并发控制
- [ ] 4.2 实现优先级队列：heapq + Semaphore(5)，high 优先级任务优先执行
- [ ] 4.3 实现分级重试 + 指数退避：RetryPolicy（max_retries, backoff, initial_delay, max_delay）
- [ ] 4.4 实现可配置超时：asyncio.wait_for + 优雅终止 + 资源清理
- [ ] 4.5 实现执行器注册：register_executor(task_type, executor_fn) 模式
- [ ] 4.6 实现状态持久化：background_registry.json，每次状态变更时更新
- [ ] 4.7 实现进程重启恢复：读取 registry，将 running 状态标记为 failed（进程中断）
- [ ] 4.8 实现与 Task System 的软协同：完成/失败时回调通知，TaskManager 订阅并更新状态
- [ ] 4.9 注册 Background 工具到 ToolRegistry：background_run、check_background
- [ ] 4.10 注册默认执行器：fetch_reviews、competitive_matrix、export_data 等
- [ ] 4.11 验证：提交任务 → 立即返回 task_id → 后台执行 → 重试退避 → 持久化 → 重启恢复

## 5. Context Compression

- [ ] 5.1 实现主 Agent 的 micro_compact：保留最近 5 个 tool result，超 500 字符的替换为占位符
- [ ] 5.2 实现主 Agent 的 auto_compact：100k tokens 阈值，保存 transcript + LLM 摘要 + 保留 15 条
- [ ] 5.3 实现主 Agent 的 manual_compact：compact_conversation 工具，LLM 主动调用触发
- [ ] 5.4 实现 Subagent 的 micro_compact：保留最近 2 个 tool result，超 300 字符替换
- [ ] 5.5 实现 Subagent 的 auto_compact：8 条消息阈值，直接截断保留 system + 最近 4 条，不保存 transcript
- [ ] 5.6 实现消息对完整性保护：截断时保持 assistant+tool_calls 和 tool result 的配对
- [ ] 5.7 实现孤立 tool result 清理：删除没有对应 assistant tool_calls 的 tool result 消息
- [ ] 5.8 验证：长对话逐步触发 micro → auto → manual，消息对始终保持完整

## 6. 集成与组件生命周期

- [ ] 6.1 实现组件初始化顺序：TaskManager 先起（保证状态安全）→ BackgroundManager 后起（可选降级）
- [ ] 6.2 实现组件失败不传染：每个组件初始化 try/except，失败时标记不可用
- [ ] 6.3 实现动态 System Prompt：根据可用组件动态添加能力描述
- [ ] 6.4 实现动态工具列表：根据可用组件动态注册/注销工具
- [ ] 6.5 验证：禁用 BackgroundManager 后，主 Agent 仍可正常使用同步工具

## 7. 端到端验证

- [ ] 7.1 验证 Mode 废弃：同一问题产生不同工具路径，LLM 自主选择分析角度
- [ ] 7.2 验证 Skill Loading：用户问专业问题 → LLM 自主加载 skill → 回答包含专业知识
- [ ] 7.3 验证 Subagent：用户提复杂需求 → spawn_subagent → 内部 todo + nag + 压缩 → 返回摘要
- [ ] 7.4 验证 Task System：创建依赖任务链 → 逐步完成 → 查询进度 → 取消级联
- [ ] 7.5 验证 Background Task：提交耗时操作 → 立即返回 → 后台执行 → 查询结果
- [ ] 7.6 验证三层压缩：主 Agent 长对话 → micro → auto → manual 逐步触发
- [ ] 7.7 验证组件降级：模拟 BackgroundManager 初始化失败 → 主 Agent 正常运行
- [ ] 7.8 验证进程重启：运行中任务 → 重启 → 恢复任务状态 → 继续或重试
