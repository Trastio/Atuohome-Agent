## 1. Agent 核心循环

- [x] 1.1 实现 AgentLoop 类：接收 messages + tools → 调用 LLM → 解析 tool_calls → 执行工具 → 回填结果 → 循环直到 LLM 返回文本响应
- [x] 1.2 实现 LLM 客户端适配层（封装 DashScope Chat Completions API，支持 function calling + streaming）
- [x] 1.3 实现工具调用错误处理：工具返回 error 时自动将错误信息反馈给模型，连续3次工具错误时终止循环
- [x] 1.4 实现 SSE 事件流生成器：将 Agent 循环中的 token、tool_call、tool_result、error 事件转换为 SSE 格式
- [x] 1.5 实现上下文压缩（`_maybe_compress`）：对话过长时截断旧消息生成摘要

## 2. 工具注册表

- [x] 2.1 定义工具函数签名规范：ToolFunc = Callable[..., Awaitable[dict]]，附 name/description/parameters JSON Schema
- [x] 2.2 实现 ToolRegistry 类：注册/注销/遍历工具，生成 Function Calling 兼容的工具描述数组，支持按 mode tag 过滤
- [x] 2.3 为所有工具实现参数校验 wrapper（`validate_params`）
- [x] 2.4 删除 sub_agent.py——当前所有模式共享同一 AgentLoop，无需子 Agent 隔离

## 3. 四种 Agent 模式

- [x] 3.1 定义四种 System Prompt 模板（对话/对比/决策/市场分析），每种模式都提及 `generate_report` 工具
- [x] 3.2 实现轻量意图分类器：基于关键词 + 规则将用户消息映射到 Agent 模式，优先级：对比 → 决策 → 报告 → 市场 → 默认对话
- [x] 3.3 实现 AgentRouter：根据意图分类结果创建对应 System Prompt 和工具调用策略

## 4. 会话管理

- [x] 4.1 新增 Conversation ORM 模型（session_id, messages JSON, created_at, last_active_at, is_expired）
- [x] 4.2 新增 UserPreference ORM 模型（user_id, budget_max, segments, energy_types, dimension_weights JSON）
- [x] 4.3 实现会话生命周期管理：create/resume/expire 操作，24 小时自动过期逻辑，每6小时定时清理
- [x] 4.4 实现上下文窗口管理：`_maybe_compress` 方法，tool-chain 完整性保护
- [x] 4.5 实现偏好自动加载和更新

## 5. 发现与搜索工具

- [x] 5.1 实现 `search_cars` 工具：搜索链：汽车之家内部API → Playwright站内搜索 → 外部搜索引擎
- [x] 5.2 实现 `get_model_detail` 工具：优先使用内部API，降级到 crawl4ai
- [x] 5.3 实现 `AutohomeAPI` 客户端（`src/api/autohome_api.py`）：封装汽车之家内部JSON API，支持品牌列表、车系搜索、车型详情、配置参数获取

## 6. 车型谱系与配置工具

- [x] 6.1 实现 `get_trims` 工具：从 option_data 的 speclist 提取版本列表
- [x] 6.2 实现 `find_trim` 工具：基于价格排序的模糊匹配
- [x] 6.3 `get_segment` 工具已从注册表移除（页面解析未实现）
- [x] 6.4 实现 `get_config` 工具：通过内部API获取 paramtypeitems + configtypeitems，自动清除反爬HTML标签
- [x] 6.5 实现 `compare_configs` 工具：生成差异矩阵，相同项省略

## 7. 口碑工具

- [x] 7.1 实现 `fetch_reviews` 工具：AJAX API + HTML解析双通道采集，采集时自动提取关键词标签
- [x] 7.2 实现 `get_review_analysis` 工具：ReviewTag 为空时自动从原文实时提取关键词标签作为降级
- [x] 7.3 实现 `search_reviews` 工具：在 OwnerReview 表中全文搜索

## 8. 资讯与价格工具

- [x] 8.1 实现 `search_news` 工具：搜索汽车之家资讯频道
- [x] 8.2 实现 `get_dealer_price` 工具：通过汽车之家内部API查询经销商报价

## 9. 决策支持工具

- [x] 9.1 实现 `elicit_preferences` 工具：返回偏好收集问题（5维度）
- [x] 9.2 实现 `score_models` 工具：基于偏好权重 + 口碑标签加权打分，ReviewTag 为空时自动降级
- [x] 9.3 实现 `explain_decision` 工具：生成推荐理由

## 10. 市场研究工具

- [x] 10.1 实现 `get_sales_data` 工具：优先汽车之家销量排行API，降级到第三方数据源，不可用时给出明确提示
- [x] 10.2 实现 `get_review_trends` 工具：计算口碑数量/情感/标签趋势
- [x] 10.3 实现 `get_competitive_matrix` 工具：竞品对比矩阵
- [x] 10.4 实现 `export_data` 工具：导出为 CSV/JSON/Excel
- [x] 10.5 实现 `schedule_task` 工具：存根实现
- [x] 10.6 实现 `generate_report` 工具：生成完整购车分析报告（六大板块）

## 11. API 层

- [x] 11.1 新增 `POST /chat/send` 端点：SSE 流式返回
- [x] 11.2 新增 `POST /chat/sessions` 端点：创建新会话
- [x] 11.3 新增 `GET /chat/sessions/{id}` 端点：获取会话信息
- [x] 11.4 新增 `GET /health` 端点：健康检查
- [x] 11.5 新增 `GET /chat` 端点：聊天页面
- [x] 11.6 更新 main.py：lifespan 模式初始化，CORS 配置

## 12. 前端聊天 UI

- [x] 12.1 实现 `src/web/templates/chat.html`：对话界面 + SSE EventSource

## 13. 集成与端到端验证

- [x] 13.1 验证搜索链路：search_cars → get_model_detail → get_config
- [x] 13.2 验证对比链路：search_cars → get_trims → compare_configs
- [x] 13.3 验证口碑采集：fetch_reviews（AJAX API + HTML解析双通道）
- [x] 13.4 验证购车报告：generate_report（六大板块完整输出）
- [ ] 13.5 E2E 决策流完整验证：elicit_preferences → score_models → explain_decision → generate_report
