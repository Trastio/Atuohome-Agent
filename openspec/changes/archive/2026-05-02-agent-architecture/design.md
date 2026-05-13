## Architecture

### Overview

将原有单一口碑采集管道重构为智能 Agent 架构。核心设计：**轻量 Python Agent 循环 + LLM Function Calling**，复用已有 Playwright 爬虫、LLM 标签提取、可视化模块。

```
用户请求 → API (FastAPI + SSE)
         → Intent Classifier (关键词规则)
         → AgentLoop (LLM 决策 + 工具调用循环)
         → Tool Registry → 8组20个工具 → 汽车之家内部API / 外部数据源
         → Session Manager (SQLite 持久化)
```

### Key Design Decisions

**1. 为什么不用 LangChain/AutoGPT**
项目已有成熟爬虫和 NLP 模块，LangChain 抽象层引入不必要的复杂度。自建 AgentLoop 完全可控，tool 定义用原生 Python 函数签名 + docstring → JSON Schema 自动转换。

**2. LLM 客户端统一**
`BaseLLMClient` 基础类处理 HTTP 传输、429 重试、流式/非流式调用。`LLMClient`（口碑分析）和 `AgentLoop`（对话）共享同一传输层，消除重复代码。

**3. 意图分类：关键词 + LLM 双路径**
轻量关键词分类器做初始路由选择 System Prompt，LLM 通过 Function Calling 自主决定实际调用的工具。分类器只是 prompt 建议，不限制 Agent 行为。当前关键词按优先级：对比 → 决策 → 报告 → 市场 → 默认对话。

**4. 数据源：汽车之家内部API优先**
搜索和配置数据优先使用汽车之家内部JSON API（`car-web-api.autohome.com.cn`），降级到 Playwright 页面抓取，最后兜底到外部搜索引擎（Tavily/DuckDuckGo）。口碑采集使用 AJAX API + HTML解析双通道。

**5. 会话持久化策略**
Conversation 和 UserPreference 存储在 SQLite（复用已有数据库），24h 自动过期。消息上下文截断通过 `_maybe_compress` 方法实现，保护 tool-chain 完整性。

**6. 工具错误处理模式**
工具函数统一返回 `{"error": str(e), ...}` 而非抛异常。AgentLoop 检测到 error 字段后自动将错误信息反馈给 LLM。连续3次工具错误时自动终止循环。

**7. 口碑标签提取：关键词匹配 + LLM 双通道**
采集时自动通过关键词匹配提取买点/槽点标签（`extract_tags`），无需等待 LLM 分析。`get_review_analysis` 在 ReviewTag 为空时自动从原文实时提取关键词标签作为降级方案。

### Module Map

| 模块 | 职责 | 关键文件 |
|------|------|----------|
| `src/agent/` | Agent 循环、意图路由、SSE 事件、System Prompts | loop.py, router.py, sse.py, prompts.py, types.py |
| `src/tools/` | 8组20个工具函数，工具注册表与参数校验 | registry.py, params.py, search.py, config.py, reviews.py, news_price.py, decision.py, market.py |
| `src/api/` | FastAPI 路由、请求/响应 Schema、汽车之家API客户端 | chat_routes.py, schemas.py, autohome_api.py |
| `src/conversation/` | 会话生命周期、偏好管理 | manager.py |
| `src/nlp/` | LLM 客户端基类、口碑标签提取 | llm_client.py, tagger.py |
| `src/storage/` | SQLAlchemy 引擎、session 工厂 | db.py |
| `src/models/` | ORM 模型：Review, Tag, Conversation, Preference | orm.py |
| `src/scraper/` | Playwright 爬虫、口碑采集、页面解析 | fetcher.py, collector.py, parser.py, searcher.py, selectors.py |
| `src/search/` | 多引擎搜索降级链（Tavily + DuckDuckGo） | engine.py |
| `src/web/` | 前端聊天界面 | templates/chat.html |

### Data Flow (SSE Streaming)

```
POST /chat/send
  → classify_intent() 选择 System Prompt
  → SessionManager 恢复/创建会话
  → AgentLoop.run_streaming()
    → BaseLLMClient.chat_stream() → SSE chunks
    → 解析 tool_calls delta → 组装完整 ToolCall
    → asyncio.wait_for(tool_fn(**args), 60s)
    → 工具结果回填 messages
    → _maybe_compress() 上下文压缩
    → 继续循环直到 LLM 返回纯文本或连续3次工具错误
  → SessionManager.save_messages()
  → SSE events: meta → text/tool_call/tool_result → done
```

### Trade-offs

- **关键词分类器** 快速但粗糙，LLM 有最终决定权
- **内存 + SQLite** 存储方案简单可靠，适合单机部署，不适合多实例水平扩展
- **销量数据** 依赖外部数据源，当前不可靠，返回明确不可用提示
- **定时任务** `schedule_task` 为存根实现，仅记录配置不实际执行
- **sub_agent.py** 已删除——当前所有模式共享同一 AgentLoop，无需子 Agent 隔离
