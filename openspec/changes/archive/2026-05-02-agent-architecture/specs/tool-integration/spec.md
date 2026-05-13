## ADDED Requirements

### Requirement: 工具注册表

系统 SHALL 维护一个工具注册表（`ToolRegistry`），包含所有可用工具的函数签名和 JSON Schema 描述。Agent 循环从注册表获取工具列表，组装为 Function Calling 参数发给模型。

工具定义 SHALL 包含：工具名、功能描述（中文）、参数列表（名称+类型+描述）、返回格式说明、模式标签（tags）。

工具注册 SHALL 在应用启动时一次性完成（`init_tools()`），通过 `@_registry.register(fn, tags={...})` 注册。

#### Scenario: 注册工具并暴露给模型

- **WHEN** Agent 循环初始化
- **THEN** 从注册表加载对应模式的工具，生成 Function Calling 兼容的工具描述数组

### Requirement: 发现与搜索工具

系统 SHALL 提供 `search_cars` 工具，支持按关键词搜索车型，搜索链：汽车之家内部API → Playwright站内搜索 → 外部搜索引擎（Tavily/DuckDuckGo）。

系统 SHALL 提供 `get_model_detail` 工具，返回指定车型的核心信息摘要（名称、指导价、级别、能源类型、在售版本数），优先使用内部API，降级到 crawl4ai。

#### Scenario: 按关键词搜索车型

- **WHEN** Agent 调用 search_cars(keyword="元UP")
- **THEN** 返回匹配的车型列表，每项含 series_id、名称、指导价区间

### Requirement: 配置查询工具

系统 SHALL 提供 `get_config` 工具，返回指定车型的完整配置表（通过汽车之家内部API获取 paramtypeitems + configtypeitems）。

系统 SHALL 提供 `compare_configs` 工具，接收 2-4 个 spec_id，返回配置差异矩阵（相同项省略，仅展示差异项）。

#### Scenario: 获取车型完整配置

- **WHEN** Agent 调用 get_config(spec_id="56321")
- **THEN** 返回结构化配置数据，按分类组织（基本参数、车身、发动机、电动机、变速箱、底盘转向、车轮制动等22个分类）

#### Scenario: 横向对比配置差异

- **WHEN** Agent 调用 compare_configs(spec_ids=["56321", "56322"])
- **THEN** 返回差异矩阵，仅展示存在差异的参数行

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

系统 SHALL 提供 `search_reviews` 工具，在已采集口碑中搜索特定关键词，返回相关原文片段。

#### Scenario: 搜索口碑关键词

- **WHEN** Agent 调用 search_reviews(model_id="7538", keyword="高速隔音")
- **THEN** 返回所有包含"高速隔音"相关内容的口碑片段

### Requirement: 资讯与价格工具

系统 SHALL 提供 `search_news` 工具，搜索车型相关评测文章、新车新闻。

系统 SHALL 提供 `get_dealer_price` 工具，通过汽车之家内部API查询某车型经销商报价，返回指导价和经销商参考价。

#### Scenario: 查询经销商报价

- **WHEN** Agent 调用 get_dealer_price(spec_id="56321")
- **THEN** 返回该车型的指导价和经销商参考价列表

### Requirement: 决策支持工具

系统 SHALL 提供 `elicit_preferences` 工具，生成偏好收集提示——列出续航、安全性、舒适性、外观颜值、性价比 5 个维度。

系统 SHALL 提供 `score_models` 工具，基于用户偏好权重 + 车型配置数据 + 口碑标签信心度，对候选车型进行加权打分排序。

系统 SHALL 提供 `explain_decision` 工具，生成推荐理由——引用具体配置差异和口碑标签作为证据。

#### Scenario: 加权打分推荐

- **WHEN** 用户偏好为"续航>性价比>安全>舒适>颜值"
- **THEN** score_models 按偏好权重计算各车得分，返回排序结果

### Requirement: 市场研究工具

系统 SHALL 提供 `get_sales_data` 工具，获取车型月度销量数据（优先汽车之家销量排行API，降级到第三方数据源）。

系统 SHALL 提供 `get_review_trends` 工具，基于已有数据库中的多次采集记录，计算口碑数量/情感/标签的时间趋势。

系统 SHALL 提供 `get_competitive_matrix` 工具，生成某细分市场全车型对比矩阵。

系统 SHALL 提供 `export_data` 工具，将任意查询结果导出为 CSV/JSON/Excel 格式。

系统 SHALL 提供 `schedule_task` 工具，创建周期性采集/分析任务（存根实现）。

系统 SHALL 提供 `generate_report` 工具，生成完整购车分析报告，包含车型概览、版本价格、口碑分析、配置参数、综合评分、购买建议六大板块。

#### Scenario: 生成购车报告

- **WHEN** Agent 调用 generate_report(series_id="7538")
- **THEN** 返回包含六大板块的完整购车分析报告

#### Scenario: 数据导出

- **WHEN** Agent 调用 export_data(data={"type": "reviews", "model_id": "7538"}, format="xlsx")
- **THEN** 生成 Excel 文件保存到 data/exports/ 目录，返回文件路径
