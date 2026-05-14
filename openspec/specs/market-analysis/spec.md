# market-analysis Specification

## Purpose
定义市场分析能力的规范，包括销量数据获取、口碑趋势分析、竞品矩阵生成、数据导出、周期调度和购车报告生成。市场分析 Agent 面向深度分析用户，支持长时间运行的后台任务。

## Requirements
### Requirement: 后台分析任务

系统 SHALL 支持将耗时超过 30 秒的分析操作转为后台任务执行。提交后立即返回 task_id，用户可通过状态查询接口轮询进度。

后台任务支持的状态流转：pending → running → completed | failed。

#### Scenario: 提交全量采集任务

- **WHEN** 用户提交"采集启源Q05全部口碑"
- **THEN** 系统判断预计耗时超过 30 秒，转为后台任务，返回 task_id

### Requirement: 销量数据获取

系统 SHALL 提供指定车型的月度销量数据，优先使用汽车之家销量排行API（`car-web-api.autohome.com.cn/car/rank/getList`），降级到第三方数据源。

当前状态：汽车之家销量排行API和第三方数据源均不稳定，可能返回空数据。系统 SHALL 在数据不可用时给出明确提示和建议。

#### Scenario: 查询销量走势

- **WHEN** Agent 调用 get_sales_data(model_id="7538", months=6)
- **THEN** 返回近 6 个月月度销量列表（如数据可用），或返回不可用提示

#### Scenario: 销量数据不可用

- **WHEN** 所有销量数据源均无法访问
- **THEN** 返回 status="unavailable"，建议用户访问汽车之家网站查看销量排行

### Requirement: 口碑趋势分析

系统 SHALL 基于数据库中多次采集的时序数据，计算以下趋势指标：
- 口碑发布数量随时间的变化
- 情感趋势（正面/负面标签比例的变化）
- 标签趋势（特定标签的出现频次变化）

#### Scenario: 分析口碑情感趋势

- **WHEN** Agent 调用 get_review_trends(model_id="7538", metric="sentiment", period="6m")
- **THEN** 返回近 6 个月正面/负面标签比例变化数据

### Requirement: 竞品矩阵生成

系统 SHALL 支持指定细分市场或指定车型列表，生成竞品对比矩阵。矩阵包含：车型名、指导价、口碑评分、核心优势标签、核心短板标签。

#### Scenario: 生成细分市场全景矩阵

- **WHEN** 市场分析人员要求"15-20万纯电SUV市场竞争格局"
- **THEN** 系统先获取该细分市场车型列表，逐个拉取配置摘要+口碑分析，整合为矩阵

### Requirement: 数据导出

系统 SHALL 支持将任意分析结果导出为 CSV、JSON 或 Excel（.xlsx）格式。导出文件保存到 `data/exports/` 目录，系统返回文件路径。

#### Scenario: 导出竞品矩阵为 Excel

- **WHEN** 用户请求"把竞品矩阵导出为 Excel"
- **THEN** 系统生成 .xlsx 文件，保存到 data/exports/

### Requirement: 周期调度任务

系统 SHALL 支持创建周期性的数据采集或分析任务。当前为存根实现，仅记录配置不实际执行后台调度。

#### Scenario: 创建周期任务

- **WHEN** 用户说"每周一自动采集元UP新口碑"
- **THEN** 系统记录周期任务配置，返回 task_id

### Requirement: 购车报告生成

系统 SHALL 提供 `generate_report` 工具，一键生成完整购车分析报告。报告整合车型概览、版本价格、口碑分析、配置参数、综合评分、购买建议六大板块。

该工具在所有四种 Agent 模式下均可使用（tags 包含 chat, compare, decision, market_analysis）。

#### Scenario: 生成购车报告

- **WHEN** Agent 调用 generate_report(series_id="7538")
- **THEN** 返回包含六大板块的完整购车分析报告
