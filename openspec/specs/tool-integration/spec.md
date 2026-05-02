# tool-integration Specification

## Purpose
TBD - created by archiving change agent-architecture. Update Purpose after archive.
## Requirements
### Requirement: 工具注册表

系统 SHALL 维护一个工具注册表，包含所有可用工具的函数签名和 JSON Schema 描述。Agent 循环从注册表获取工具列表，组装为 Function Calling 参数发给模型。

工具定义 SHALL 包含：工具名、功能描述（中文）、参数列表（名称+类型+可选值+描述）、返回格式说明。

#### Scenario: 注册工具并暴露给模型

- **WHEN** Agent 循环初始化
- **THEN** 从注册表加载所有已注册工具，生成 Function Calling 兼容的工具描述数组

### Requirement: 发现与搜索工具

系统 SHALL 提供 `search_cars` 工具，支持按价格区间、级别（SUV/轿车/MPV）、能源类型（纯电/混动/燃油）、品牌等条件筛选在售车型。

系统 SHALL 提供 `get_model_detail` 工具，返回指定车型的核心信息摘要（名称、指导价、级别、能源类型、在售版本数）。

#### Scenario: 按条件搜索车型

- **WHEN** Agent 调用 search_cars(filters={"price_max": 150000, "energy": "纯电", "segment": "SUV"})
- **THEN** 返回符合条件的车型列表，每项含 model_id、名称、指导价区间、口碑数

### Requirement: 配置查询工具

系统 SHALL 提供 `get_config` 工具，返回指定车型的完整配置表：动力系统、尺寸空间、底盘悬挂、安全装备、智能驾驶、座舱配置、外观灯光等分类参数。

系统 SHALL 提供 `compare_configs` 工具，接收 2-4 个 model_id，返回配置差异矩阵（相同项省略，仅展示差异项）。

#### Scenario: 获取车型完整配置

- **WHEN** Agent 调用 get_config(model_id="56321")
- **THEN** 返回结构化配置数据，按分类组织，每项含参数名和参数值

#### Scenario: 横向对比配置差异

- **WHEN** Agent 调用 compare_configs(model_ids=["56321", "56322", "56323"])
- **THEN** 返回差异矩阵，三个车型共有的配置不展示，仅展示存在差异的参数行

### Requirement: 车型谱系工具

系统 SHALL 提供 `get_trims` 工具，返回指定车系下所有配置版本列表，含版本名、指导价、核心差异摘要。

系统 SHALL 提供 `find_trim` 工具，接收模糊描述（"入门款""最低配""顶配""智驾版"），匹配最接近的具体版本名。

系统 SHALL 提供 `get_segment` 工具，返回指定车型所在细分市场信息（级别、价格带、主要竞品车型列表）。

#### Scenario: 查看车系全版本

- **WHEN** Agent 调用 get_trims(series_id="56321")
- **THEN** 返回元UP 2025款所有在售版本列表：活力版、智驾版、旗舰版，含各自指导价

#### Scenario: 模糊匹配版本

- **WHEN** Agent 调用 find_trim(series_id="56321", description="基础款")
- **THEN** 匹配到活力版（最低配），返回版本名和 model_id

### Requirement: 口碑分析工具

系统 SHALL 提供 `fetch_reviews` 工具，触发某车型口碑采集（调用已有 ReviewCollector），返回采集条数和任务状态。

系统 SHALL 提供 `get_review_analysis` 工具，返回已有分析结果：买点 Top-N、槽点 Top-N、词云数据。

系统 SHALL 提供 `search_reviews` 工具，在已采集口碑中搜索特定关键词（如"空间""续航""隔音"），返回相关原文片段。

#### Scenario: 搜索口碑关键词

- **WHEN** Agent 调用 search_reviews(model_id="56321", keyword="高速隔音")
- **THEN** 返回所有包含"高速隔音"相关内容的口碑片段，标注车主昵称和来源

### Requirement: 资讯与价格工具

系统 SHALL 提供 `search_news` 工具，搜索车型相关评测文章、新车新闻，返回标题、摘要、发布时间和链接。

系统 SHALL 提供 `get_dealer_price` 工具，查询某车型各地经销商报价（指导价 vs 经销商参考价），可选按城市筛选。

#### Scenario: 查询经销商报价

- **WHEN** Agent 调用 get_dealer_price(model_id="56321", city="北京")
- **THEN** 返回北京地区各经销商对该车型的报价列表，含指导价、经销商参考价、优惠幅度

### Requirement: 决策支持工具

系统 SHALL 提供 `elicit_preferences` 工具，生成偏好收集提示——列出续航、安全性、舒适性、外观颜值、性价比 5 个维度，请求用户排序（可在多轮对话中逐步完成）。

系统 SHALL 提供 `score_models` 工具，基于用户偏好权重 + 车型配置数据 + 口碑标签信心度，对候选车型进行加权打分排序。

系统 SHALL 提供 `explain_decision` 工具，生成推荐理由——引用具体配置差异和口碑标签作为证据。

#### Scenario: 偏好引出

- **WHEN** Agent 识别到购车决策需求，调用 elicit_preferences()
- **THEN** 返回偏好收集问题，引导用户对 5 个维度排序，存储到 UserPreference

#### Scenario: 加权打分推荐

- **WHEN** 用户偏好为"续航>性价比>安全>舒适>颜值"，候选车型为元UP 智驾版和启源Q05 基础版
- **THEN** score_models 按偏好权重计算各车得分，返回排序结果

#### Scenario: 推荐理由

- **WHEN** Agent 给出购车推荐
- **THEN** explain_decision 引用"元UP续航比启源Q05多80km（配置数据）"和"元UP车主普遍认可续航表现（口碑）"等具体证据

### Requirement: 市场研究工具

系统 SHALL 提供 `get_sales_data` 工具，获取车型月度销量数据和同级排名。

系统 SHALL 提供 `get_review_trends` 工具，基于已有数据库中的多次采集记录，计算口碑数量/情感/标签的时间趋势。

系统 SHALL 提供 `get_competitive_matrix` 工具，生成某细分市场全车型对比矩阵（价格+销量+口碑评分+配置亮点）。

系统 SHALL 提供 `export_data` 工具，将任意查询结果导出为 CSV 或 Excel 格式，返回下载链接。

系统 SHALL 提供 `schedule_task` 工具，创建周期性采集/分析任务（如每周自动爬取某车型最新口碑）。

#### Scenario: 竞品矩阵

- **WHEN** Agent 调用 get_competitive_matrix(segment="15-20万纯电SUV")
- **THEN** 返回该细分市场所有在售车型的矩阵：车型名、指导价、近3月销量、口碑评分、核心配置差异

#### Scenario: 数据导出

- **WHEN** Agent 调用 export_data(data={"type": "reviews", "model_id": "56321"}, format="xlsx")
- **THEN** 生成 Excel 文件保存到 data/exports/ 目录，返回文件路径和下载链接

#### Scenario: 周期调度

- **WHEN** 用户通过 Agent 创建周期任务"每周采集元UP新口碑"
- **THEN** schedule_task 注册一个每周执行的定时任务，返回 task_id 供后续管理

