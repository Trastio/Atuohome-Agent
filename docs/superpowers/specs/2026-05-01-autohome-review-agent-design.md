# 汽车之家车主口碑采集与分析 Agent

## 概述

从汽车之家网站采集指定车型的车主口碑数据，通过 NLP 分析提取每条口碑的买点和槽点，最终以交互式 HTML 页面的形式进行数据可视化。

## 交互方式

| 方式 | 用途 |
|------|------|
| 浏览器 | 查看可视化仪表盘、调用查询 API |
| REST API | 触发采集、查询口碑数据、获取可视化 JSON |

支持两种方式指定目标车型：
- **直接输 URL**：如 `https://k.autohome.com.cn/56321/koubei/`
- **名称搜索**：如输入"元UP 2025款"自动匹配并定位

## 架构

```
浏览器 ←→ FastAPI (单进程)
              ├── Jinja2 模板 → 可视化 HTML 页面
              ├── REST API → JSON 响应
              ├── 爬虫 (Playwright) → BackgroundTask 执行
              ├── NLP 管道 (jieba + TF-IDF)
              └── SQLite (SQLAlchemy)
```

## 目录结构

```
autohome-agent/
├── src/
│   ├── scraper/        ← Playwright + DOM 解析
│   │   ├── fetcher.py
│   │   ├── parser.py
│   │   └── selectors.py
│   ├── nlp/            ← LLM 标签提取管道
│   │   ├── prompt.py
│   │   ├── llm_client.py
│   │   └── tagger.py
│   ├── models/         ← ORM 数据模型
│   │   └── orm.py
│   ├── storage/        ← SQLAlchemy 引擎 + CRUD
│   │   └── db.py
│   ├── visualization/  ← 图表生成
│   │   ├── bar_chart.py
│   │   ├── wordcloud.py
│   │   └── dashboard.py
│   ├── api/            ← FastAPI 路由 + Pydantic schemas
│   │   ├── routes.py
│   │   └── schemas.py
│   └── web/            ← Jinja2 页面模板
│       └── templates/
├── data/               ← SQLite 数据库文件
├── main.py
└── pyproject.toml
```

## 数据模型

```
OwnerReview
├── review_id: str (PK)         ← 汽车之家口碑唯一ID
├── owner_id: str               ← 车主昵称，如"阿飞喜欢车"
├── model_full_name: str        ← 车型全称，如"元UP 2025款 智驾版 401KM 活力版"
├── model_id: str               ← 车型编码，用于查询筛选
├── purchase_date: date
├── best_review_text: str       ← 最满意原文
├── worst_review_text: str      ← 最不满意原文
├── raw_json: JSON              ← 原始页面数据备份
└── fetched_at: datetime

ReviewTag
├── id: int (PK)
├── review_id: str (FK)
├── owner_id: str
├── model_full_name: str
├── tag_name: str               ← 标签名，如"用电低成本"
├── sentiment: enum(pro, con)
├── source_text: str            ← 提取该标签的原始句子
└── confidence: float
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/reviews/fetch` | 触发采集（BackgroundTask），支持 URL 或关键词搜索 |
| GET | `/api/v1/models/{model_id}/reviews` | 查询已存储口碑，返回 `{owner_id, pros[], cons[]}` |
| GET | `/api/v1/models/{model_id}/reviews/analysis` | 全车型聚合 Top-N 买点/槽点 |
| GET | `/api/v1/models/{model_id}/reviews/visualization` | 可视化数据 JSON |
| GET | `/dashboard/{model_id}` | 交互式 HTML 仪表盘 |

## 数据流

```
用户触发采集 (URL or 名称搜索)
       │
       ▼
  [名称搜索?] → 汽车之家搜索 → 获取 model_id 和 model_full_name
       │
       ▼
  Playwright 爬取口碑列表页
       ├── 车主昵称、车型全称、购车日期
       ├── 最满意原文 → LLM Prompt → 买点标签列表
       └── 最不满意原文 → LLM Prompt → 槽点标签列表
       │
       ▼
  写入 SQLite（upsert 去重）
       │
       ▼
  触发 NLP + 缓存 → 更新聚合分析结果
       │
       ▼
  浏览器访问 /dashboard/{model_id}
       ├── 买点/槽点频次柱状图
       ├── 买点词云（绿色系）
       └── 槽点词云（红色系）
```

## 可视化缓存策略

- 采集完成后立即触发重算并缓存图表数据
- 后续请求直接返回缓存
- 未重采时用缓存，有新口碑时增量更新

## 错误处理

- **反爬拦截**：指数退避重试（最多3次），超限返回明确错误
- **DOM变更**：选择器集中配置，解析失败记录 raw_json 备用
- **LLM JSON 非法**：重试1次，仍失败则记录日志跳过该条
- **LLM 限流(429)**：等待 Retry-After 后继续
- **车主匿名**：降级为"匿名车主_<序号>"
- **数据不足**：口碑 <5 条时图表标注"(数据不足，仅供参考)"

## 技术选型

| 组件 | 选型 |
|------|------|
| 爬虫 | Playwright (headless Chromium) |
| 标签提取 | LLM + Prompt（deepseek-v4-pro，temperature=0） |
| 词云 | jieba 分词 + TF-IDF（matplotlib + wordcloud） |
| 图表 | pyecharts（柱状图） |
| 页面渲染 | Jinja2 |
| 存储 | SQLite + SQLAlchemy |
| 框架 | FastAPI + uvicorn |
