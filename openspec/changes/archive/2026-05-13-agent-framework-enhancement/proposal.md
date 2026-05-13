## Proposal: Agent 框架增强

### Problem
当前 Agent 架构基于 `classify_intent()` 关键词匹配确定 mode，再给定固定 System Prompt 创建 Agent。这导致：
1. **意图过早锁定** — `classify_intent()` 替 LLM 做了意图决策，LLM 只能在 mode 的笼子里执行，系统是 workflow 而非 agent
2. **缺乏任务跟踪** — 无法管理跨会话的复杂多步骤任务
3. **长时间操作阻塞** — 口碑采集等耗时操作阻塞用户对话
4. **上下文管理粗糙** — 简单字符数截断，不区分主 Agent 和子 Agent

### Solution
两项根本性变革 + 五个正交增强组件：

**变革1：废弃 classify_intent() 和 mode 机制**
- 移除 `classify_intent()` 和四种 mode（chat/compare/decision/market_analysis）
- 统一 System Prompt：告诉 LLM 能做什么，不规定应该从什么角度做
- 全量工具暴露：所有工具对 LLM 可见，不按 mode tag 过滤
- LLM 自主判断意图并选择工具组合——意图识别从"代码逻辑"变为"LLM 思考"

**变革2：五个正交增强组件（可独立启用/降级）**
1. **Skill Loading** — 按需加载专业知识模块，增强分析能力而不限制思维方向
2. **Subagent System** — 复杂任务隔离执行，内置 Todo Write + Nag Reminder
3. **Task Management** — 跨会话任务状态管理，支持依赖关系和子任务分解
4. **Background Execution** — 耗时操作异步执行，含重试/超时/并发控制
5. **Context Compression** — 三层差异化压缩，主 Agent 和 Subagent 采用不同策略

### Impact
- 系统从 workflow 变为真正的 agent——LLM 自主决定意图、策略、工具组合
- LLM 可根据同一问题的不同表述，自主选择不同分析角度和工具路径
- 复杂购车分析可分解为子任务、异步执行、跨会话追踪
- 长时间操作不再阻塞用户交互
- 上下文管理精细化，支持长对话和多步骤任务

### Design Principles
- **LLM 自主决策** — 意图识别、工具选择、失败处理策略全部交给 LLM，代码只做执行和状态记录
- **软协同** — Task System 管"什么状态"，Background Task 管"怎么执行"，通过事件回调连接而非硬编码
- **组件隔离** — 组件初始化失败不传染，独立降级，LLM 通过 System Prompt 感知可用能力
- **冗余设计** — Subagent 需要 Nag Reminder（3轮），需要独立 Background Manager，确保复杂场景下的鲁棒性
