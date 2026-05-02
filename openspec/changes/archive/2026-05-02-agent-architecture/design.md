## Architecture

### Overview

将原有单一口碑采集管道重构为智能 Agent 架构。核心设计：**轻量 Python Agent 循环 + Qwen3-Max Function Calling**，复用已有 Playwright 爬虫、jieba 分词、可视化模块。

```
用户请求 → API (FastAPI + SSE)
         → Intent Classifier (关键词规则)
         → AgentLoop (LLM 决策 + 工具调用循环)
         → Tool Registry → 8组20个工具 → 外部数据源
         → Session Manager (SQLite 持久化)
```

### Key Design Decisions

**1. 为什么不用 LangChain/AutoGPT**
项目已有成熟爬虫和 NLP 模块，LangChain 抽象层引入不必要的复杂度。自建 120 行 AgentLoop 完全可控，tool 定义用原生 Python 函数签名 + docstring → JSON Schema 自动转换。

**2. LLM 客户端统一**
`BaseLLMClient` 基础类处理 HTTP 传输、429 重试、流式/非流式调用。`LLMClient`（口碑分析）和 `AgentLoop`（对话）共享同一传输层，消除重复代码。

**3. 意图分类：关键词 + LLM 双路径**
轻量关键词分类器做初始路由选择 System Prompt，LLM 通过 Function Calling 自主决定实际调用的工具。分类器只是 prompt 建议，不限制 Agent 行为。

**4. 会话持久化策略**
Conversation 和 UserPreference 存储在 SQLite（复用已有数据库），24h 自动过期。消息上下文截断按 MAX_MESSAGES=40 滑动窗口，保护 tool-chain 完整性（不在 tool_call/tool_result 中间截断）。

**5. 工具错误处理模式**
工具函数统一返回 `{"error": str(e), ...}` 而非抛异常。AgentLoop 检测到 error 字段后自动将错误信息反馈给 LLM，给模型一次修正机会。

**6. 并发控制**
- `asyncio.Semaphore(3)` 控制 LLM 打标并发
- `asyncio.Lock` 保护共享组件初始化（fetcher, tool registry, session manager）
- `asyncio.gather` 并发执行独立工具调用（compare_configs, competitive_matrix）

### Module Map

| 模块 | 职责 | 关键文件 |
|------|------|----------|
| `src/agent/` | Agent 循环、意图路由、SSE 事件、System Prompts | loop.py, router.py, sse.py, prompts.py |
| `src/tools/` | 8组20个工具函数，工具注册表与参数校验 | registry.py, params.py, search.py, config.py, reviews.py, news_price.py, decision.py, market.py |
| `src/api/` | FastAPI 路由、请求/响应 Schema、任务存储 | chat_routes.py, routes.py, schemas.py, task_store.py |
| `src/conversation/` | 会话生命周期、偏好管理、上下文截断 | manager.py |
| `src/nlp/` | LLM 客户端基类、口碑标签提取 | llm_client.py, tagger.py |
| `src/storage/` | SQLAlchemy 引擎、session 工厂 | db.py |
| `src/models/` | ORM 模型：Review, Tag, Conversation, Preference, Task | orm.py |
| `src/scraper/` | Playwright 爬虫、口碑采集、车型搜索 | fetcher.py, collector.py, searcher.py |
| `src/visualization/` | 图表生成、词云、Dashboard 数据 | dashboard.py, bar_chart.py, wordcloud_gen.py |

### Data Flow (SSE Streaming)

```
POST /chat/send
  → classify_intent() 选择 System Prompt
  → SessionManager 恢复/创建会话
  → AgentLoop.run_streaming()
    → BaseLLMClient.chat_stream() → SSE chunks from DashScope
    → 解析 tool_calls delta → 组装完整 ToolCall
    → asyncio.wait_for(tool_fn(**args), 60s)
    → 工具结果回填 messages
    → 继续循环直到 LLM 返回纯文本
  → SessionManager.save_messages()
  → SSE events: meta → text/tool_call/tool_result → done
```

### Trade-offs

- **关键词分类器** 快速但粗糙，LLM 有最终决定权
- **内存 + SQLite** 存储方案简单可靠，适合单机部署，不适合多实例水平扩展
- **SSE 单向流** 比 WebSocket 简单，不支持客户端中途取消（当前实现）
- **定时任务** `schedule_task` 为存根实现，仅记录配置不实际执行
