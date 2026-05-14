# config-comparison Specification

## Purpose
定义车型配置查询与对比的规范，包括版本列表查询、模糊匹配版本名、跨车型/跨版本配置差异矩阵。数据来源为汽车之家内部API的 paramtypeitems + configtypeitems。

## Requirements
### Requirement: 车型版本列表查询

系统 SHALL 根据车系 ID 返回该车系在售的全部配置版本（trim）列表，从 option_data 的 speclist 提取，每项含版本名（spec_name）、指导价、spec_id。

#### Scenario: 获取完整版本列表

- **WHEN** 用户查询"元UP有哪些配置版本"
- **THEN** 系统返回：活力版 ¥7.98万、智驾版 ¥8.98万、旗舰版 ¥9.98万等，附各版本 spec_id

### Requirement: 版本名模糊匹配

系统 SHALL 支持将用户的模糊描述（"入门款""低配""基础版""顶配""最高配""智驾版"）映射到具体版本名，优先使用价格排序匹配。

#### Scenario: 基础款匹配最低配

- **WHEN** 用户说"元UP基础款"
- **THEN** 系统匹配到活力版（全系价格最低版本），返回具体版本名和 spec_id

#### Scenario: 顶配匹配最高配

- **WHEN** 用户说"元UP顶配"
- **THEN** 系统匹配到旗舰版（全系价格最高版本），返回具体版本名和 spec_id

### Requirement: 配置数据获取

系统 SHALL 提供指定车型的完整配置参数，通过汽车之家内部API获取。参数来源于两个JSON变量：
- `paramtypeitems`：基本参数（车身、发动机、电动机、变速箱、底盘转向、车轮制动等）
- `configtypeitems`：配置参数（安全装备、操控配置、外部配置、内部配置、座椅配置、多媒体配置等）

系统 SHALL 自动清除参数名和参数值中的反爬HTML标签（如 `<span class='hs_kw43_configpp'></span>`）。

#### Scenario: 获取配置用于对比

- **WHEN** Agent 调用 get_config(spec_id="56321")
- **THEN** 返回结构化配置数据，所有参数值已清洗反爬标签，按分类组织

### Requirement: 跨车型/跨版本配置对比

系统 SHALL 支持 2-4 个车型的横向配置对比，生成差异矩阵。

差异矩阵规则：
- 所有车型共有的配置（值相同）默认不展示
- 存在差异的参数行全部展示，标注差异值
- 一方有、一方无的配置明确标注

#### Scenario: 同车系版本对比

- **WHEN** 用户要求对比"元UP活力版 和 智驾版"
- **THEN** 系统获取两版本配置，输出差异矩阵，高亮智驾版多出的配置和差价

#### Scenario: 跨品牌竞品对比

- **WHEN** 用户要求对比"元UP智驾版 和 启源Q05基础版"
- **THEN** 系统获取两车配置，输出差异矩阵，囊括动力、尺寸、安全、智驾、座舱全维度
