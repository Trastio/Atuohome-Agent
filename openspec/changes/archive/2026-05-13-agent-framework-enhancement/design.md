## Architecture

### Overview

在现有 AgentLoop + ToolRegistry + SessionManager 架构上，进行两项根本性变革：（1）废弃 classify_intent() 和 mode 机制，改为统一 System Prompt + 全量工具 + LLM 自主决策；（2）新增五个正交增强组件，每个组件可独立启用/降级。

```
用户请求 → API (FastAPI + SSE)
         → 统一 System Prompt + 全量工具
         → AgentLoop（LLM 自主判断意图并选择策略）
           ├─ 直接工具调用（search_cars, get_config, ...）
           ├─ Skill Loading（按需加载专业知识）
           ├─ Task Management（创建/查询持久化任务）
           ├─ Background Execution（提交耗时操作）
           ├─ Subagent（隔离执行复杂调研）
           │   ├─ Todo Write + Nag Reminder
           │   ├─ 独立 Background Manager
           │   └─ 独立三层压缩
           └─ Context Compression（三层差异化压缩）
         → Tool Registry → 20+工具 → 汽车之家API / 外部数据源
         → Session Manager (SQLite 持久化)
```

### Key Design Decisions

**0. 废弃 classify_intent()，让 LLM 自己判断意图（路径C）**

原有架构通过 `classify_intent()` 关键词匹配确定 mode，再给定固定 System Prompt。这导致意图过早锁定——LLM 被限制在单一视角，系统变成 workflow 而非 agent。

新架构废弃这一机制：
- **移除 classify_intent()** 和四种 mode（chat/compare/decision/market_analysis）
- **统一 System Prompt**：告诉 LLM 它能做什么（搜索、对比、分析、推荐、报告），但不规定它应该从什么角度做
- **全量工具暴露**：所有工具对 LLM 可见，不按 mode tag 过滤。LLM 根据用户问题自主选择工具组合
- **LLM 自主意图判断**：意图识别不再由代码完成，而是 LLM 理解用户消息后自主决策。同一问题不同表述可能产生不同工具路径——这是特性而非缺陷

这意味着 router.py 中的 classify_intent() 函数将被废弃，prompts.py 中的四种 mode prompt 将合并为一个统一的 prompt。ToolRegistry 的 tag 过滤机制保留（用于按需缩减工具集），但主 Agent 不再使用 tag 过滤。

**1. 为什么选择 Skill + Subagent 而非 Agent Team**

Agent Team（协调器 + 4个并行专业 Agent）理论上最优，但成本增加4倍，实现复杂度高。分析用户问题分布：70% 简单查询、20% 需要知识增强、10% 需要深度调研。Skill Loading 解决 90% 场景（成本≈0），Subagent 解决 10% 复杂场景（成本 2-3x），整体投入产出比远优于 Agent Team。Agent Team 暂不实施，等 Skill + Subagent 验证后再考虑。

**2. Skill Loading 为什么不放在 System Prompt 中引导**

在 System Prompt 中写"遇到续航问题→load_skill(automotive)"会导致与 mode 机制相同的锁定问题——LLM 被强制按固定路径使用工具。正确做法：System Prompt 保持简洁，引导信息只放在工具描述中，LLM 通过 Function Calling 机制看到描述后自主决定是否调用。

**3. Task System 管"什么状态"，Background Task 管"怎么执行"**

两者不是选择关系而是叠加关系。需要状态追踪就加 Task System，需要非阻塞就加 Background Task，两者可同时使用。连接方式为事件回调（软协同），不硬编码调用关系。

**4. Subagent 使用独立的 Background Manager**

隔离原则：Subagent 的并发资源不与主 Agent 争抢。主 Agent Semaphore(5)，Subagent Semaphore(2)。Subagent 内部的 Background Task 是"同步壳内的并行加速器"——不改变 Subagent 对主 Agent 的阻塞契约，只是内部更快。

**5. 失败处理交给 LLM 决策**

Task System 不编码失败传播策略，只做状态记录和事件透传。新增 `skipped` 状态和 `failed_reason` 字段，LLM 读取原因后自主判断：阻塞等待重试 / 跳过继续 / 级联标记失败。

**6. 三层压缩差异化策略**

主 Agent 生命周期长（数小时），需要精细压缩：micro_compact（保留5个tool result）→ auto_compact（100k tokens 阈值，保存 transcript + LLM 摘要）→ manual_compact（LLM 主动调用）。Subagent 生命周期短（数分钟），激进压缩：micro_compact（保留2个）→ auto_compact（8条消息阈值，直接截断不保存 transcript）→ 无 manual_compact。

**7. 组件初始化：落盘先、执行后，失败不传染**

Task System 先启动保证状态安全，Background Task 后启动可降级。每个组件失败不阻塞其他组件。LLM 通过 System Prompt 感知当前可用能力，自行选择用同步工具还是后台任务。

### Module Map（变更模块）

| 模块 | 变更 | 关键文件 |
|------|------|----------|
| `src/agent/router.py` | **废弃** classify_intent()，不再使用 | router.py |
| `src/agent/prompts.py` | **合并**四种 mode prompt 为统一 System Prompt | prompts.py |
| `src/agent/loop.py` | 增强 AgentLoop，支持 Skill/Subagent/Task/Background | loop.py |
| `src/agent/skills.py` | **新增**：技能扫描、frontmatter 解析、按需加载 | skills.py |
| `src/agent/subagent.py` | **新增**：SubagentRunner、独立 AgentLoop、Todo/Nag/压缩 | subagent.py |
| `src/agent/task_manager.py` | **新增**：TaskManager CRUD、依赖关系、持久化 | task_manager.py |
| `src/agent/background.py` | **新增**：BackgroundManager、重试/超时/并发、registry 持久化 | background.py |
| `src/agent/compression.py` | **新增**：三层压缩策略、主 Agent/Subagent 差异化配置 | compression.py |
| `src/api/chat_routes.py` | **修改**：移除 mode 参数依赖，使用统一 prompt + 全量工具 | chat_routes.py |
| `src/tools/registry.py` | **修改**：保留 tag 机制但主 Agent 不再按 tag 过滤 | registry.py |
| `skills/` | **新增**：技能文件目录 | SKILL.md 文件 |
| `.tasks/` | **新增**：任务 JSON 持久化目录 | task_*.json |
| `.transcripts/` | **新增**：主 Agent 压缩 transcript 保存目录 | *.jsonl |

### Data Flow（重设后）

```
POST /chat/send
  → SessionManager 恢复/创建会话
  → 检查可用组件，动态构建工具列表
    ├─ skill_loader 可用？→ 加入 load_skill 工具
    ├─ task_manager 可用？→ 加入 create_task/task_list 等工具
    ├─ background_manager 可用？→ 加入 background_run/check_background 工具
    └─ 其他工具全部可见（不按 mode 过滤）
  → 构建统一 System Prompt（告知 LLM 的全部能力，不限定视角）
  → AgentLoop.run_streaming()
    → LLM 读取用户消息，自主判断意图和策略
    → LLM 自主选择工具组合：
      ├─ 简单查询 → search_cars + get_config 直接回答
      ├─ 需要专业知识 → load_skill + 工具调用
      ├─ 复杂调研 → spawn_subagent（独立上下文 + Todo/Nag/压缩）
      ├─ 耗时操作 → background_run（异步执行 + 返回 task_id）
      └─ 需要跟踪 → create_task（跨会话状态管理）
    → 三层压缩（精细策略）
  → SessionManager.save_messages()
  → SSE events: meta → text/tool_call/tool_result → done
```

### Trade-offs

- **统一 Prompt vs 专用 Prompt** — 统一 Prompt 不限制 LLM 视角，但可能不如专用 Prompt 在特定场景下精准。通过 Skill Loading 弥补专业知识不足
- **全量工具 vs 按需加载** — 20+工具全部暴露可能影响工具选择精度，但避免了 mode 锁定。如后续发现精度问题，可引入按需工具加载（LLM 自主调用 load_tools）
- **Skill Loading 灵活性 vs 一致性** — LLM 自主决定是否用 skill，不同表述可能选择不同路径，但避免了锁定
- **Subagent 隔离 vs 上下文共享** — Subagent 独立上下文保证干净，但无法直接访问主 Agent 的对话历史
- **Task System 单用户** — 当前 SQLite 设计仅支持单用户，未来如需多用户需迁移到 PostgreSQL
- **Background Task 单进程** — 基于 asyncio 的并发，非分布式。适合当前单机部署场景
- **Todo 不持久化** — Subagent 的 Todo 是"执行者的便利贴"，进程崩溃丢失可接受
- **失败策略由 LLM 决定** — 灵活但不可预测，依赖 LLM 的判断能力
