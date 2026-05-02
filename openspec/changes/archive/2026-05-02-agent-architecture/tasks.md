## 1. Agent 核心循环

- [x] 1.1 实现 AgentLoop 类：接收 messages + tools → 调用 LLM → 解析 tool_calls → 执行工具 → 回填结果 → 循环直到 LLM 返回文本响应
- [x] 1.2 实现 LLM 客户端适配层（封装 DashScope Chat Completions API，支持 function calling + streaming）
- [x] 1.3 实现工具调用错误处理：工具返回 error 时自动将错误信息反馈给模型重试一次
- [x] 1.4 实现 SSE 事件流生成器：将 Agent 循环中的 token、tool_call、tool_result、error 事件转换为 SSE 格式
- [x] 1.5 编写 Agent 循环单元测试（mock LLM 和工具，验证循环终止条件、工具调用/重试/错误处理）

## 2. 工具注册表

- [x] 2.1 定义工具函数签名规范：ToolFunc = Callable[..., Awaitable[dict]]，附 name/description/parameters JSON Schema
- [x] 2.2 实现 ToolRegistry 类：注册/注销/遍历工具，生成 Function Calling 兼容的工具描述数组
- [x] 2.3 为所有工具实现参数校验 wrapper：参数不合法时返回结构化错误而非抛异常
- [x] 2.4 编写工具注册表单元测试

## 3. 四种 Agent 模式

- [x] 3.1 定义四种 System Prompt 模板（对话/对比/决策/市场分析）
- [x] 3.2 实现轻量意图分类器：基于关键词 + 规则将用户消息映射到 Agent 模式
- [x] 3.3 实现 AgentRouter：根据意图分类结果创建对应 System Prompt 和工具调用策略
- [x] 3.4 编写意图分类和路由的单元测试

## 4. 会话管理

- [x] 4.1 新增 Conversation ORM 模型（session_id, messages JSON, created_at, last_active_at, is_expired）
- [x] 4.2 新增 UserPreference ORM 模型（user_id, budget_max, segments, energy_types, dimension_weights JSON）
- [x] 4.3 实现会话生命周期管理：create/resume/expire 操作，24 小时自动过期逻辑
- [x] 4.4 实现上下文窗口管理：消息数量截断、tool-chain 完整性保护（MAX_MESSAGES=40）
- [x] 4.5 实现偏好自动加载和更新：每次 Agent 运行时注入 System Prompt，决策 Agent 收集到新偏好后 upsert
- [x] 4.6 编写会话管理和偏好存储的单元测试

## 5. 发现与搜索工具

- [x] 5.1 实现 `search_cars` 工具：爬取汽车之家车型筛选页，支持价格区间、级别、能源类型、品牌等条件组合
- [x] 5.2 实现 `get_model_detail` 工具：爬取车型首页获取核心信息摘要（名称、指导价区间、级别、能源类型、口碑数、在售版本数）
- [x] 5.3 编写工具单元测试（mock HTTP，验证参数校验和返回结构）

## 6. 车型谱系与配置工具

- [x] 6.1 实现 `get_trims` 工具：爬取车型配置页获取全版本列表（版本名、指导价、核心差异标签）
- [x] 6.2 实现 `find_trim` 工具：基于价格排序的模糊匹配（"入门款"→最低价，"顶配"→最高价，"智驾版"→名称包含匹配）
- [x] 6.3 实现 `get_segment` 工具：~~返回车型级别、价格带、竞品列表~~ → 页面解析未实现，返回占位数据，已从工具注册表移除（`src/tools/config.py:85-94`）
- [x] 6.4 实现 `get_config` 工具：爬取车型配置详情页，按分类（动力/尺寸/安全/智驾/座舱/外观）组织返回
- [x] 6.5 实现 `compare_configs` 工具：接收 2-4 个 model_id，生成差异矩阵（相同项略过，差异项高亮，单方独有项标注）
- [x] 6.6 编写工具单元测试 → `tests/test_tools_config.py`

## 7. 口碑工具（封装已有代码）

- [x] 7.1 实现 `fetch_reviews` 工具：封装已有 ReviewCollector.collect()，返回采集条数和 status
- [x] 7.2 实现 `get_review_analysis` 工具：封装已有 ReviewTagger + bar_chart_to_json()，返回买点/槽点 Top-N + 词云数据
- [x] 7.3 实现 `search_reviews` 工具：在 OwnerReview 表中全文搜索关键词（best_review_text + worst_review_text），返回相关片段
- [x] 7.4 编写工具单元测试（使用已有测试数据库）

## 8. 资讯与价格工具

- [x] 8.1 实现 `search_news` 工具：搜索汽车之家资讯频道，返回标题、摘要、时间、链接
- [x] 8.2 实现 `get_dealer_price` 工具：爬取经销商报价页，返回指导价 vs 经销商参考价，支持城市筛选
- [ ] 8.3 编写工具单元测试 → 暂缺：这两个工具强依赖外部页面解析，mock 测试价值有限，建议通过 E2E 验证

## 9. 决策支持工具

- [x] 9.1 实现 `elicit_preferences` 工具：返回偏好收集问题（5维度），支持逐步收集和跳过默认等权
- [x] 9.2 实现 `score_models` 工具：基于偏好权重 + 口碑标签置信度加权对候选车型打分排序
- [x] 9.3 实现 `explain_decision` 工具：生成推荐理由，引用配置数据和口碑标签作为证据
- [x] 9.4 编写打分逻辑和推荐理由生成的单元测试

## 10. 市场研究工具

- [x] 10.1 实现 `get_sales_data` 工具：爬取销量排行页，获取车型月度销量和同级排名
- [x] 10.2 实现 `get_review_trends` 工具：从已有数据库查询多次采集的时间序列数据，计算口碑数量/情感/标签趋势
- [x] 10.3 实现 `get_competitive_matrix` 工具：指定细分市场 → 获取车型列表 → asyncio.gather 并发聚合分析
- [x] 10.4 实现 `export_data` 工具：将结构化数据导出为 CSV/JSON/Excel（openpyxl），保存到 data/exports/
- [x] 10.5 实现 `schedule_task` 工具：创建/查询/暂停/删除周期性任务（存根实现，后台调度待开发）
- [ ] 10.6 编写工具单元测试 → 暂缺：市场工具强依赖外部爬虫，建议通过 E2E 验证

## 11. API 层

- [x] 11.1 新增 `POST /chat/send` 端点：接收 {session_id?, message, mode?}，返回 SSE 流
- [x] 11.2 新增 `POST /chat/sessions` 端点：创建新会话，返回 session_id
- [x] 11.3 新增 `GET /chat/sessions/{id}` 端点：获取会话信息和对话历史
- [x] 11.4 新增 `POST /tasks/submit` 端点：提交后台分析任务，返回 task_id
- [x] 11.5 新增 `GET /tasks/{id}` 端点：查询任务状态和进度
- [x] 11.6 新增 `GET /tasks/download/{filename}` 端点：下载任务产出文件
- [x] 11.7 更新 main.py：lifespan 模式初始化 Agent + 调度器，注册路由，CORS 配置
- [x] 11.8 编写 API 集成测试（TestClient + 测试数据库）→ `tests/test_api.py` + `tests/test_integration.py`

## 12. 前端聊天 UI

- [x] 12.1 实现 `src/web/templates/chat.html`：对话界面（消息列表 + 输入框 + SSE EventSource 接收）
- [x] 12.2 实现消息渲染：用户消息、Agent 文本（逐字追加）、工具调用状态卡片（工具名 + 进度）、错误提示
- [x] 12.3 实现会话管理 UI：新建对话按钮、历史对话列表
- [x] 12.4 实现后台任务进度条和状态轮询

## 13. 集成与端到端验证

- [ ] 13.1 E2E 对话流：用户问"元UP续航多少"→ Agent 调工具 → 返回信息
- [ ] 13.2 E2E 对比流：用户问"元UP活力版 vs 智驾版"→ Agent 调 get_trims + compare_configs → 返回差异
- [ ] 13.3 E2E 决策流：用户问"15万SUV推荐"→ Agent 引出偏好 → 搜索车型 → 打分 → 推荐理由
- [ ] 13.4 E2E 后台任务流：提交全量采集 → 轮询状态 → 任务完成 → 下载报告
- [ ] 13.5 手动冒烟测试：使用真实汽车之家数据验证全链路（车型搜索 → 配置查询 → 口碑分析 → 决策推荐）
