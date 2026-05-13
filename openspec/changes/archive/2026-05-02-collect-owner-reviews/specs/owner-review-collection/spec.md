## ADDED Requirements

### Requirement: 按车型获取车主口碑

系统应从汽车之家获取指定车型的车主口碑数据，采用 AJAX API 优先 + HTML 解析降级双通道策略。

AJAX API 通道：直接调用 `club.app.autohome.com.cn` 口碑列表 API 获取结构化 JSON 数据。

HTML 解析降级通道：AJAX API 不可用时，使用 Playwright 渲染 Next.js SPA 页面后解析。URL 格式为 `/{series_id}/`（已移除 `/koubei/` 路径段）。

系统应将每条口碑解析为结构化字段：口碑 ID（review_id）、车主昵称（owner_id）、车型全称（model_full_name）、购车日期、最满意原文（best_review_text）、最不满意原文（worst_review_text）、各维度评分。

系统应在多次采集间通过 review_id 进行去重。

#### Scenario: 正常获取口碑（AJAX API）

- **WHEN** 用户以有效车型 ID 请求口碑，AJAX API 可用
- **THEN** 系统通过 API 获取结构化 JSON 数据，解析为口碑列表，每条包含完整字段

#### Scenario: AJAX API 不可用时降级

- **WHEN** AJAX API 返回错误或超时
- **THEN** 系统降级到 Playwright HTML 解析，使用更新后的 CSS 选择器提取口碑数据

#### Scenario: 车主昵称缺失

- **WHEN** 某条口碑的车主昵称在页面上未显示（匿名发布）
- **THEN** 系统将其 owner_id 设置为"匿名车主_<序号>"并正常存储，不中断采集

#### Scenario: 车型不存在时返回空结果

- **WHEN** 用户请求的车型 ID 在汽车之家上不存在
- **THEN** 系统返回空结果集，并给出用户友好的提示说明未找到该车型

#### Scenario: 触发反爬保护

- **WHEN** 汽车之家返回验证页面或 403 状态码
- **THEN** 系统执行指数退避重试（最多3次），若仍然被拦截则返回明确错误信息

### Requirement: 口碑增量更新

系统应支持增量更新，仅获取并存储指定日期之后发布的新口碑。

#### Scenario: 增量采集

- **WHEN** 用户以指定 `since` 时间戳请求口碑采集
- **THEN** 系统仅采集该时间之后发布的口碑，不重复获取或存储已有口碑

### Requirement: 自动关键词标签提取

系统应在采集时自动通过关键词匹配提取买点/槽点标签（`extract_tags` 函数），无需等待 LLM 分析。

关键词匹配使用预定义的词典，支持情感过滤：正面标签不出现在槽点中，负面标签不出现在买点中。

当 `get_review_analysis` 工具发现 ReviewTag 为空时，应自动从 OwnerReview 原文实时提取关键词标签作为降级方案。

#### Scenario: 采集时自动提取标签

- **WHEN** 口碑"最满意"部分包含"用电带来的极致省心和低成本"，"最不满意"部分包含"高速行驶时胎噪和风噪就比较明显了"
- **THEN** 系统自动提取买点标签["用车成本低"]和槽点标签["高速隔音差"]

#### Scenario: 情感过滤

- **WHEN** 口碑"最不满意"部分包含"空间表现同样让人惊喜"
- **THEN** 该正面标签不会出现在槽点标签列表中

### Requirement: 礼貌爬取限速

系统应在每次页面请求之间强制执行 2-5 秒的随机延迟。

#### Scenario: 限速生效

- **WHEN** 连续采集多页口碑
- **THEN** 每两次 HTTP 请求之间间隔不少于 2000ms 且不超过 5000ms 的随机时长
