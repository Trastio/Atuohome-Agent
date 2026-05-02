## 1. 项目初始化

- [ ] 1.1 创建 Python 项目骨架：pyproject.toml + 虚拟环境
- [ ] 1.2 安装核心依赖：FastAPI、uvicorn、Playwright、SQLAlchemy、httpx、jieba、pyecharts、matplotlib、wordcloud
- [ ] 1.3 安装 Playwright Chromium 浏览器：`playwright install chromium`
- [ ] 1.4 创建模块目录结构：`src/scraper/`、`src/nlp/`、`src/api/`、`src/models/`、`src/storage/`、`src/visualization/`、`src/web/`

## 2. 数据模型与存储

- [ ] 2.1 定义 OwnerReview ORM 模型（review_id, owner_id, model_full_name, model_id, purchase_date, best_review_text, worst_review_text, raw_json, fetched_at）
- [ ] 2.2 定义 ReviewTag ORM 模型（review_id FK, owner_id, model_full_name, tag_name, sentiment 枚举: pro/con, source_text, confidence）
- [ ] 2.3 实现 SQLite 存储引擎（SQLAlchemy 自动建表，upsert 去重写入）

## 3. 汽车之家爬虫

- [ ] 3.1 定义 SelectorConfig 类，映射汽车之家口碑页 DOM 选择器（车主昵称、车型全称、口碑卡片、分页器、各字段）
- [ ] 3.2 实现 Playwright 页面抓取器，配置反检测参数（无头模式、随机窗口尺寸、UA 轮换池）
- [ ] 3.3 实现口碑列表解析器：提取单页所有口碑卡片，解析 owner_id、model_full_name、最满意/最不满意文本及结构化字段
- [ ] 3.4 实现车型搜索器：通过汽车之家搜索接口，输入车型名称（如"元UP 2025款"），返回匹配的 model_id 和 model_full_name
- [ ] 3.5 实现分页处理器：自动识别总页数，页间间隔随机 2-5 秒
- [ ] 3.6 实现"查看全部"按钮点击逻辑，展开口碑卡片中的完整文本
- [ ] 3.7 处理 owner_id 缺失情况：匿名发布时自动分配"匿名车主_<序号>"
- [ ] 3.8 实现错误恢复机制：遇到 403/验证码时指数退避重试（最多3次），优雅降级

## 4. LLM 标签提取管道

- [ ] 4.1 设计 Prompt 模板（含规则说明、输出 JSON schema、few-shot 示例）
- [ ] 4.2 实现 LLM 调用客户端：封装 deepseek API（Anthropic 兼容接口），temperature=0，JSON 响应解析
- [ ] 4.3 实现逐条分析器：遍历未分析的口碑，间隔 1-2s 调用 LLM，解析 JSON 提取 pros/cons 写入 ReviewTag 表
- [ ] 4.4 实现异常处理：JSON 解析失败重试1次 / 429 限流等待 / 其他错误记录日志并跳过
- [ ] 4.5 实现断点续传：查询无 ReviewTag 的口碑作为待处理队列，避免重复调用

## 5. 数据可视化

- [ ] 5.1 实现买点/槽点频次柱状图生成器（横向柱状图，pyecharts，按提及车主数排序）
- [ ] 5.2 实现关键词词云生成器（jieba 分词 + TF-IDF 词频 + matplotlib，"最满意"绿色系 / "最不满意"红色系）
- [ ] 5.3 实现可视化综合仪表盘接口（聚合柱状图+词云数据，JSON 序列化输出）

## 6. REST API

- [ ] 6.1 搭建 FastAPI 应用骨架，含健康检查端点和 CORS 中间件
- [ ] 6.2 实现 `POST /api/v1/reviews/fetch` — 支持 URL 或车型关键词搜索，触发爬取+LLM 分析（BackgroundTask）
- [ ] 6.3 实现 `GET /api/v1/models/{model_id}/reviews` — 分页查询已存储口碑，返回 `{owner_id, model_full_name, pros:[], cons:[]}` 结构
- [ ] 6.4 实现 `GET /api/v1/models/{model_id}/reviews/analysis` — 全车型聚合分析，返回 Top-N 买点/槽点，附带 `insufficient_data` 标记
- [ ] 6.5 实现 `GET /api/v1/models/{model_id}/reviews/visualization` — 返回综合可视化数据（柱状图+词云 JSON）
- [ ] 6.6 实现 `GET /dashboard/{model_id}` — 返回交互式 HTML 可视化仪表盘（Jinja2 渲染）
- [ ] 6.7 添加请求校验（Pydantic 模型）和统一错误响应格式（遵循 ErrorResponse schema）

## 7. 集成与测试

- [ ] 7.1 编写集成测试：采集样本车型 → LLM 分析 → 验证 API 返回 `{owner_id, pros, cons}` 格式正确
- [ ] 7.2 编写单元测试：验证匿名车主自动命名逻辑
- [ ] 7.3 编写单元测试：验证 LLM JSON 解析失败时的重试+跳过逻辑
- [ ] 7.4 编写单元测试：验证同一 review_id 重复采集时的去重行为
- [ ] 7.5 编写单元测试：验证断点续传只处理未分析的口碑
- [ ] 7.6 编写可视化单元测试：验证图表数据 JSON 结构正确
- [ ] 7.7 手动冒烟测试：使用真实汽车之家口碑页面（如元UP 2025款）验证全链路
