# Autohome Agent — 汽车之家智能购车助手

基于 LLM + Function Calling 的智能汽车选购 Agent，通过多工具协同为用户提供车型搜索、配置对比、市场分析和购车决策支持。

## 功能特性

- 🔍 **智能车型搜索** — 汽车之家 API + 外部搜索引擎（Tavily / DuckDuckGo）多源检索
- ⚖️ **配置对比分析** — 多维度参数对比，续航、安全、舒适等维度加权打分
- 📊 **市场趋势洞察** — 结合口碑数据与市场动态，提供宏观分析视角
- 🤖 **Agent Loop 架构** — LLM 自主调度工具，最多 10 轮迭代，支持工具链式调用
- 🧩 **Skill 动态加载** — 按需注入专业技能（搜索/配置/决策/市场），保持 prompt 精简
- 🔄 **上下文压缩** — 长对话自动压缩，节省 token 消耗
- 📋 **后台任务管理** — TaskManager 支持异步执行、依赖追踪、级联取消
- 🧠 **Subagent 系统** — 复杂任务拆解为子代理并行执行

## 项目结构

```
Atuohome_Agent/
├── main.py                     # FastAPI 入口
├── pyproject.toml              # 项目依赖配置
│
├── src/
│   ├── agent/
│   │   ├── loop.py             # Agent Loop 核心（LLM + Tool 循环）
│   │   ├── prompts.py          # 系统提示词
│   │   ├── skills.py           # Skill 动态加载器
│   │   ├── compression.py      # 上下文压缩策略
│   │   ├── subagent.py         # 子代理执行器
│   │   ├── task_manager.py     # 后台任务管理
│   │   ├── background.py       # 后台执行引擎
│   │   ├── sse.py              # SSE 流式响应
│   │   └── types.py            # 类型定义
│   │
│   ├── api/
│   │   ├── chat_routes.py      # 聊天 API 路由
│   │   ├── autohome_api.py     # 汽车之家数据接口
│   │   └── schemas.py          # 请求/响应模型
│   │
│   ├── nlp/
│   │   ├── llm_client.py       # LLM 客户端（DeepSeek / 通义千问）
│   │   └── tagger.py           # 意图标签提取（硅基流动 Qwen3）
│   │
│   ├── scraper/
│   │   ├── fetcher.py          # 异步 HTTP 抓取器
│   │   ├── parser.py           # HTML 解析
│   │   ├── collector.py        # 口碑数据采集
│   │   ├── searcher.py         # 车型搜索
│   │   └── selectors.py        # CSS 选择器
│   │
│   ├── search/
│   │   └── engine.py           # 多引擎搜索层（Tavily + DDG）
│   │
│   ├── tools/
│   │   ├── search.py           # 车型搜索工具
│   │   ├── config.py           # 配置对比工具
│   │   ├── decision.py         # 购车决策工具（偏好引出 + 加权打分）
│   │   ├── market.py           # 市场分析工具
│   │   ├── reviews.py          # 口碑分析工具
│   │   ├── registry.py         # 工具注册中心
│   │   └── params.py           # 参数映射
│   │
│   ├── conversation/
│   │   └── manager.py          # 会话管理（内存 + SQLite）
│   │
│   ├── storage/
│   │   └── db.py               # SQLite 存储层
│   │
│   ├── models/
│   │   └── orm.py              # ORM 模型
│   │
│   └── web/
│       └── templates/
│           └── chat.html       # Web 聊天界面
│
├── skills/                     # 技能定义文件
│   ├── automotive/SKILL.md
│   ├── config/SKILL.md
│   ├── decision/SKILL.md
│   └── market/SKILL.md
│
├── tests/                      # 测试套件（16 个模块）
└── scripts/
    └── backfill_tags.py        # 标签回填脚本
```

## 快速开始

### 1. 安装依赖

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# .venv\Scripts\activate   # Windows
pip install -e ".[dev]"
```

### 2. 配置环境变量

创建 `.env` 文件：

```env
# LLM 配置
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=your_api_key_here
LLM_MODEL=deepseek-chat

# 标签提取模型（可选，使用硅基流动免费模型）
TAGGER_LLM_BASE_URL=https://api.siliconflow.cn/v1
TAGGER_LLM_API_KEY=your_siliconflow_key_here
TAGGER_LLM_MODEL=Qwen/Qwen3-8B

# 搜索引擎（可选）
TAVILY_API_KEY=your_tavily_key_here
```

### 3. 启动服务

```bash
python main.py
```

- 聊天界面：http://localhost:8000/chat
- API 文档：http://localhost:8000/docs
- 健康检查：http://localhost:8000/health

## 核心架构

```
用户消息 → Agent Loop → LLM (DeepSeek)
                ↑              ↓
                ↑         Function Calling
                ↑              ↓
          ┌─────┴──────────────┴─────┐
          ↓                          ↓
    Tool Registry              Skill Loader
    ┌─────────┐               ┌──────────┐
    │ Search  │               │Automotive│
    │ Config  │               │ Decision │
    │ Decision│               │ Market   │
    │ Market  │               │ Config   │
    │ Reviews │               └──────────┘
    └─────────┘
```

## 技术栈

| 组件 | 技术 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| LLM | DeepSeek / 通义千问 (OpenAI 兼容接口) |
| 数据采集 | Playwright + httpx + BeautifulSoup |
| 搜索引擎 | Tavily + DuckDuckGo |
| 存储 | SQLite + SQLAlchemy |
| 测试 | pytest (16 个测试模块) |

## License

MIT
