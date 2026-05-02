## Why

当前的 `collect-owner-reviews` 是一个固定流程的管道——用户手动触发采集，系统按部就班执行爬取→分析→存储→可视化。这不是 Agent，无法理解用户意图、自主规划步骤、调用工具并整合结果。我们需要将其重构为真正的智能 Agent：用户用自然语言表达需求，Agent 自主决定调用哪些工具、以何种顺序、如何组合结果来回答问题。

目标用户有两类：(1) 购车消费者——查询配置、对比车型、寻求购买建议；(2) 市场分析人员——全量数据采集、竞品分析、市场研究报告。

## What Changes

- 新增 Agent 编排层：4 个 Agent（对话、对比、决策、市场分析），共享工具集，各自有不同的编排逻辑
- 新增 8 组约 20 个工具函数，覆盖车型发现、配置查询、口碑分析、资讯价格、车型谱系、决策支持、市场研究
- 新增多轮会话管理，支持对话历史持久化、偏好记忆
- 新增 SSE 流式返回，Agent 思考过程和工具调用实时可见
- 新增后台任务系统，支持长时间运行的分析任务和周期调度
- 新增配置对比能力：车型谱系查询、跨款/跨车型横向对比矩阵
- 新增购车决策能力：偏好引出→加权打分→推荐解释
- 新增市场研究能力：销量数据、口碑趋势、车主画像、数据导出、周期采集
- 已有口碑采集管道（爬虫、解析器、LLM 打标、可视化）全部复用，包装为 Agent 工具

## Capabilities

### New Capabilities

- `agent-orchestration`: Agent 核心循环——接收消息、模型规划、工具调用、结果整合、流式返回。包含四个 Agent 子模式（对话/对比/决策/市场分析）的编排逻辑。
- `tool-integration`: 8 组工具的函数签名定义与实现——发现搜索、配置查询、车型谱系、口碑分析、资讯价格、决策支持、市场研究、报告生成。工具以 JSON Schema 描述暴露给模型。
- `conversation-management`: 多轮对话管理——会话创建/恢复、对话历史持久化、用户偏好记忆（预算、偏好维度权重等）、上下文窗口管理。
- `config-comparison`: 车型配置查询与对比——车系下各配置版本（trim）列表、模糊匹配版本名（基础款/顶配）、跨款配置差异矩阵。
- `purchase-decision`: 购车决策支持——偏好维度引出（续航/安全/舒适/颜值/性价比排序）、基于偏好权重+配置+口碑的多车型打分、推荐理由生成。
- `market-analysis`: 市场分析能力——销量数据获取、口碑趋势分析、价格走势、竞品矩阵、车主画像、数据导出(CSV/Excel)、周期采集调度。

### Modified Capabilities

无。已有口碑采集能力（`owner-review-collection`、`review-sentiment-analysis`、`review-visualization`）作为工具复用，不修改其 spec 行为。

## Impact

- 新增 `src/agent/` 模块：Agent 循环、工具注册表、编排逻辑
- 新增 `src/tools/` 模块：8 组工具实现
- 新增 `src/conversation/` 模块：会话管理、偏好记忆
- 扩展 `src/api/routes.py`：新增 `/chat/send`（SSE）、`/tasks/*` 端点
- 新增 `src/web/templates/chat.html`：对话 UI
- 已有模块 `src/scraper/`、`src/nlp/`、`src/visualization/`、`src/models/`、`src/storage/` 代码层面不变，通过工具层间接调用
- 新增依赖：可能引入 `openpyxl`（Excel 导出）、`apscheduler`（周期调度）
