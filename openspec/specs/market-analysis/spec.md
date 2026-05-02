# market-analysis Specification

## Purpose
TBD - created by archiving change agent-architecture. Update Purpose after archive.
## Requirements
### Requirement: 后台分析任务

系统 SHALL 支持将耗时超过 30 秒的分析操作转为后台任务执行。提交后立即返回 task_id，用户可通过状态查询接口轮询进度。

后台任务支持的状态流转：pending → running → completed | failed。每个状态变更记录时间戳和进度描述。

#### Scenario: 提交全量采集任务

- **WHEN** 用户提交"采集启源Q05全部口碑"
- **THEN** 系统判断预计耗时超过 30 秒，转为后台任务，返回 task_id 和初始状态 "pending"，前端显示进度条

#### Scenario: 轮询任务状态

- **WHEN** 用户查询 task_id 的状态
- **THEN** 系统返回当前状态（running/completed/failed）、进度描述（如"第 3/12 页""已完成 45% 口碑 LLM 分析"）、已耗时

### Requirement: 销量数据获取

系统 SHALL 提供指定车型的月度销量数据，包含：月销量、同级排名、环比变化、年度累计。支持查询近 12 个月的销量走势。

#### Scenario: 查询销量走势

- **WHEN** Agent 调用 get_sales_data(model_id="56321", months=6)
- **THEN** 返回近 6 个月月度销量列表和走势摘要（上升/下降/平稳）

### Requirement: 口碑趋势分析

系统 SHALL 基于数据库中多次采集的时序数据，计算以下趋势指标：
- 口碑发布数量随时间的变化（新口碑发布频率）
- 情感趋势（正面/负面标签比例的月度变化）
- 标签趋势（特定标签的出现频次变化，如"高速隔音差"近 3 个月提及率上升）

#### Scenario: 分析口碑情感趋势

- **WHEN** Agent 调用 get_review_trends(model_id="56321", metric="sentiment", period="6m")
- **THEN** 返回近 6 个月正面/负面标签比例变化数据，标注趋势方向

### Requirement: 竞品矩阵生成

系统 SHALL 支持指定细分市场（如"15-20万纯电SUV"）或指定车型列表，生成竞品对比矩阵。矩阵包含：车型名、指导价、近 3 月销量、口碑评分（好评率）、核心优势标签、核心短板标签。

#### Scenario: 生成细分市场全景矩阵

- **WHEN** 市场分析人员要求"15-20万纯电SUV市场竞争格局"
- **THEN** 系统先获取该细分市场车型列表，逐个拉取配置摘要+口碑分析，整合为矩阵表单

### Requirement: 数据导出

系统 SHALL 支持将任意分析结果导出为 CSV 或 Excel（.xlsx）格式。导出文件保存到 `data/exports/` 目录，系统返回文件路径。

导出内容可包括：口碑原始数据、分析结果（买点/槽点标签表单）、竞品矩阵、销量数据、配置对比表。

#### Scenario: 导出竞品矩阵为 Excel

- **WHEN** 用户请求"把竞品矩阵导出为 Excel"
- **THEN** 系统生成 .xlsx 文件，每个车型一行，多列包含销量/评分/核心标签，保存到 data/exports/

### Requirement: 周期调度任务

系统 SHALL 支持创建周期性的数据采集或分析任务。用户指定任务类型（采集口碑/分析口碑/生成报告）、目标车型、执行频率（每天/每周/每月）。

系统 SHALL 保存周期任务定义，支持查询、暂停、恢复、删除周期任务。

#### Scenario: 创建每周采集任务

- **WHEN** 用户说"每周一自动采集元UP新口碑"
- **THEN** 系统创建周期任务：每周一 08:00 执行采集，返回 task_id，此后每周自动运行

#### Scenario: 查询和暂停周期任务

- **WHEN** 用户查询"我有多少周期任务在跑"，然后说"暂停元UP的每周采集"
- **THEN** 系统列出所有活跃周期任务，然后暂停指定任务

