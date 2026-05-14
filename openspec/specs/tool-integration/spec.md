# tool-integration Specification

## Purpose
定义 Agent 可调用的所有工具函数的规范，包括工具注册表、按模式过滤的工具集、参数校验。当前共 20 个工具函数，按 8 组分类，通过 tag 机制实现按模式加载。

## Requirements
### Requirement: 工具注册表

系统 SHALL 维护一个工具注册表（`ToolRegistry`），包含所有可用工具的函数签名和 JSON Schema 描述。Agent 循环从注册表获取工具列表，组装为 Function Calling 参数发给模型。

工具定义 SHALL 包含：工具名、功能描述（中文）、参数列表（名称+类型+描述）、返回格式说明、模式标签（tags）。

工具注册 SHALL 在应用启动时一次性完成（`init_tools()`），通过 `@_registry.register(fn, tags={...})` 注册。

#### Scenario: 注册工具并暴露给模型

- **WHEN** Agent 循环初始化
- **THEN** 从注册表加载对应模式的工具，生成 Function Calling 兼容的工具描述数组

### Requirement: 发现与搜索工具

系统 SHALL 提供 `search_cars` 工具，支持按关键词搜索车型，搜索链：汽车之家内部API → Playwright站内搜索 → 外部搜索引擎（Tavily/DuckDuckGo）。

系统 SHALL 在 `search_cars` 中实现价格过滤功能。当调用者提供 `price_min` 和/或 `price_max` 参数时，系统对搜索结果中的指导价进行解析和过滤，仅返回价格在指定范围内的车型。价格解析支持"XX-XX万"格式，自动提取数值进行比较。

系统 SHALL 在 `search_cars` 中支持按车型级别（segment）和能源类型（energy）过滤搜索结果。当调用者提供 segment 参数（如"SUV""轿车"）时，仅返回匹配级别的车型；当提供 energy 参数（如"纯电""插混"）时，仅返回匹配能源类型的车型。

系统 SHALL 在 `search_cars` 中将 price_min、price_max、segment、energy 参数传递给底层 search_series API，在API层面进行过滤以提高搜索精度。

系统 SHALL 提供 `get_model_detail` 工具，返回指定车型的核心信息摘要（名称、指导价、级别、能源类型、在售版本数），优先使用内部API，降级到 crawl4ai。

系统 SHALL 提供 `get_similar_models` 工具，返回指定车型的竞品车型列表，用于对比和推荐场景。

#### Scenario: 按关键词搜索车型

- **WHEN** Agent 调用 search_cars(keyword="元UP")
- **THEN** 返回匹配的车型列表，每项含 series_id、名称、指导价区间

#### Scenario: 按价格范围过滤搜索结果

- **WHEN** Agent 调用 search_cars(keyword="新能源", price_min=10, price_max=15)
- **THEN** 返回匹配的车型列表，仅包含指导价区间与 [10万, 15万] 有交集的车型

#### Scenario: 按级别和能源类型过滤

- **WHEN** Agent 调用 search_cars(keyword="", segment="SUV", energy="纯电", price_min=8, price_max=10)
- **THEN** 返回8-10万纯电SUV车型列表，如启源Q05、元UP、几何E萤火虫等

### Requirement: 配置查询工具

系统 SHALL 提供 `get_config` 工具，返回指定车型的完整配置表（通过汽车之家内部API获取 paramtypeitems + configtypeitems）。

系统 SHALL 提供 `compare_configs` 工具，接收 2-4 个 spec_id，返回配置差异矩阵（相同项省略，仅展示差异项）。

`compare_configs` SHALL 在内部并行获取所有车型的配置数据和车系信息，使用 `asyncio.gather` 同时发起 `get_series_specs` 和 `get_series_info` 请求，避免串行等待。

`compare_configs` SHALL 预获取各 spec_id 对应的车型名称（model_names），在差异矩阵中显示具体车型名而非 spec_id。

#### Scenario: 获取车型完整配置

- **WHEN** Agent 调用 get_config(spec_id="56321")
- **THEN** 返回结构化配置数据，按分类组织（基本参数、车身、发动机、电动机、变速箱、底盘转向、车轮制动等22个分类）

#### Scenario: 横向对比配置差异

- **WHEN** Agent 调用 compare_configs(spec_ids=["56321", "56322"])
- **THEN** 返回差异矩阵，仅展示存在差异的参数行，列头显示车型名称

### Requirement: 车型谱系工具

系统 SHALL 提供 `get_trims` 工具，返回指定车系下所有配置版本列表（从 option_data 的 speclist 提取），含版本名、指导价。

系统 SHALL 提供 `find_trim` 工具，接收模糊描述（"入门款""最低配""顶配""智驾版"），匹配最接近的具体版本名。

#### Scenario: 查看车系全版本

- **WHEN** Agent 调用 get_trims(series_id="7538")
- **THEN** 返回元UP所有在售版本列表，含各自指导价

#### Scenario: 模糊匹配版本

- **WHEN** Agent 调用 find_trim(series_id="7538", description="基础款")
- **THEN** 匹配到活力版（最低配），返回版本名和 spec_id

### Requirement: 口碑分析工具

系统 SHALL 提供 `fetch_reviews` 工具，触发某车型口碑采集（通过 AJAX API + HTML解析双通道），返回采集条数。

系统 SHALL 提供 `get_review_analysis` 工具，返回已有分析结果：买点 Top-N、槽点 Top-N。当 ReviewTag 为空时，自动从 OwnerReview 原文实时提取关键词标签。

系统 SHALL 提供 `search_reviews` 工具，在已采集口碑中搜索特定关键词，返回相关原文片段。当 jieba 分词库未安装时，系统 SHALL 回退到原始关键词匹配，不抛出 ImportError 异常。

#### Scenario: 搜索口碑关键词

- **WHEN** Agent 调用 search_reviews(model_id="7538", keyword="高速隔音")
- **THEN** 返回所有包含"高速隔音"相关内容的口碑片段

#### Scenario: jieba 未安装时降级

- **WHEN** jieba 库未安装，Agent 调用 search_reviews
- **THEN** 系统使用原始关键词匹配代替分词搜索，返回结果

### Requirement: 资讯与价格工具

系统 SHALL 提供 `search_news` 工具，搜索车型相关评测文章、新车新闻。

系统 SHALL 提供 `get_dealer_price` 工具，通过汽车之家内部API查询某车型经销商报价，返回指导价和经销商参考价。

#### Scenario: 查询经销商报价

- **WHEN** Agent 调用 get_dealer_price(spec_id="56321")
- **THEN** 返回该车型的指导价和经销商参考价列表

### Requirement: 决策支持工具

系统 SHALL 提供 `elicit_preferences` 工具，生成偏好收集提示——列出续航、安全性、舒适性、外观颜值、性价比 5 个维度。当用户未提供偏好时，返回 must_wait_for_user=True 标志和偏好提问，确保 Agent 等待用户回复后再继续。

系统 SHALL 提供 `score_models` 工具，基于用户偏好权重 + 车型配置数据 + 口碑标签信心度 + 独特配置加分，对候选车型进行加权打分排序。

`score_models` SHALL 支持通过可选参数 `analysis` 和 `config` 接受预获取的口碑分析和配置数据，避免在打分过程中重复调用 `get_review_analysis` 和 `get_config`。当这些参数未提供时，`score_models` 自行获取所需数据。

`score_models` SHALL 计算独特配置加分（unique_config_bonus）：识别其他候选车型没有的高价值配置（如激光雷达+3.0分、双零重力座椅+2.5分等），给予额外加分。

`score_models` SHALL 返回 recommendation 字段，包含明确的推荐说明和排名理由，Agent 应直接引用该字段生成推荐。

`score_models` SHALL 返回 unique_highlights 字段，包含每款车型的独特配置亮点列表。

系统 SHALL 提供 `explain_decision` 工具，生成推荐理由——引用具体配置差异、口碑标签和独特配置亮点作为证据。

#### Scenario: 加权打分推荐

- **WHEN** 用户偏好为"续航>性价比>安全>舒适>颜值"
- **THEN** score_models 按偏好权重计算各车得分，包含独特配置加分，返回排序结果和推荐说明

#### Scenario: 使用预获取数据打分

- **WHEN** generate_report 已获取口碑分析和配置数据，调用 score_models 时传入 analysis 和 config 参数
- **THEN** score_models 直接使用传入的数据进行打分，不再重复调用 get_review_analysis 和 get_config

#### Scenario: 偏好收集等待用户回复

- **WHEN** 用户首次提出购车需求，未提供偏好排序
- **THEN** elicit_preferences 返回 must_wait_for_user=True 和偏好提问，Agent 将提问展示给用户后等待回复

### Requirement: 市场研究工具

系统 SHALL 提供 `get_sales_data` 工具，获取车型月度销量数据（优先汽车之家销量排行API，降级到第三方数据源）。

系统 SHALL 提供 `get_review_trends` 工具，基于已有数据库中的多次采集记录，计算口碑数量/情感/标签的时间趋势。

系统 SHALL 提供 `get_competitive_matrix` 工具，生成某细分市场全车型对比矩阵。该工具 SHALL 使用 Semaphore（默认并发限制4）控制对汽车之家API的并发请求数，防止在分析多款车型时产生过多并发请求。

`get_competitive_matrix` SHALL 对 segment 参数进行关键词验证，确保传入有效的细分市场名称。当搜索结果为空时，返回明确的空结果提示而非错误状态。

系统 SHALL 提供 `export_data` 工具，将任意查询结果导出为 CSV/JSON/Excel 格式。

系统 SHALL 提供 `schedule_task` 工具，创建周期性采集/分析任务（存根实现）。

系统 SHALL 提供 `generate_report` 工具，生成完整购车分析报告，包含车型概览、版本价格、口碑分析、配置参数、综合评分、购买建议六大板块。`generate_report` SHALL 在内部预获取口碑分析和配置数据，并将这些数据传递给 `score_models`，避免重复API调用。

#### Scenario: 生成购车报告

- **WHEN** Agent 调用 generate_report(series_id="7538")
- **THEN** 返回包含六大板块的完整购车分析报告

#### Scenario: 竞品矩阵并发控制

- **WHEN** Agent 调用 get_competitive_matrix 分析10款竞品车型
- **THEN** 系统最多同时发起4个API请求，其余请求排队等待

#### Scenario: 竞品矩阵参数验证

- **WHEN** Agent 调用 get_competitive_matrix 传入无效的 segment 参数
- **THEN** 系统返回参数验证错误提示，而非返回 ERR 状态

#### Scenario: 数据导出

- **WHEN** Agent 调用 export_data(data={"type": "reviews", "model_id": "7538"}, format="xlsx")
- **THEN** 生成 Excel 文件保存到 data/exports/ 目录，返回文件路径
