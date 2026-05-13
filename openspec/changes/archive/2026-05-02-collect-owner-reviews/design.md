## Architecture

### Overview

实现车主口碑采集系统的现代化改造，适配汽车之家口碑页面的 Next.js SPA 重构。核心设计：**AJAX API 优先 + HTML 解析降级双通道**，自动提取关键词标签。

```
采集请求 → collector.py
         → AJAX API (club.app.autohome.com.cn) → JSON 数据提取
         → 降级：Playwright HTML 解析 → Next.js SPA 页面结构
         → extract_tags() 关键词匹配 → 买点/槽点标签
         → SQLAlchemy ORM → SQLite 存储
```

### Key Design Decisions

**1. AJAX API 优先策略**
汽车之家口碑页面已从传统服务端渲染迁移到 Next.js SPA。直接调用 AJAX API（`club.app.autohome.com.cn`）获取结构化 JSON 数据，比 HTML 解析更可靠、更快。

**2. HTML 解析降级**
当 AJAX API 不可用时，降级到 Playwright 渲染页面后解析。需要处理 Next.js SPA 的动态内容加载和哈希化 CSS 类名。

**3. 自动关键词标签提取**
采集时通过 `extract_tags()` 函数自动从口碑原文中提取买点/槽点关键词标签，无需等待 LLM 分析。使用预定义的关键词词典匹配，支持情感过滤（正面标签不出现在槽点中）。

**4. URL 格式更新**
口碑页面 URL 从 `/koubei/{series_id}/` 变更为 `/{series_id}/`，移除了 `/koubei/` 路径段。

**5. 反爬标签清理**
参数名和参数值中的 HTML 反爬标签（如 `<span class='hs_kw43_configpp'></span>`）在数据提取时自动清除。

### Module Map

| 模块 | 职责 | 关键文件 |
|------|------|----------|
| `src/scraper/collector.py` | 口碑采集主逻辑，AJAX API + HTML 双通道 | collector.py |
| `src/scraper/parser.py` | HTML 页面解析器，适配 Next.js SPA | parser.py |
| `src/scraper/selectors.py` | CSS 选择器定义，哈希化类名映射 | selectors.py |
| `src/scraper/fetcher.py` | Playwright 页面获取器，共享浏览器实例 | fetcher.py |
| `src/models/orm.py` | ORM 模型：OwnerReview, ReviewTag | orm.py |
| `src/tools/reviews.py` | 口碑分析工具，含降级标签提取 | reviews.py |

### Data Flow

```
fetch_reviews(series_id)
  → collector.collect_reviews(series_id, max_pages)
    → 尝试 AJAX API
      → GET club.app.autohome.com.cn/.../koubeilist
      → 解析 JSON → 提取口碑列表
    → 降级 HTML 解析
      → fetcher.fetch_page(url)
      → parser.parse_review_page(html)
      → 提取满意/不满意/评分/日期
    → extract_tags(content, sentiment_hint)
      → 关键词词典匹配 → 买点/槽点标签
    → _save_reviews()
      → SQLAlchemy session → OwnerReview + ReviewTag
  → 返回采集条数
```

### Trade-offs

- **关键词匹配 vs LLM 提取**：关键词匹配速度快、零成本，但覆盖面有限；LLM 提取更全面但成本高、速度慢。当前采用关键词优先 + LLM 降级策略
- **AJAX API 稳定性**：API 接口可能随网站更新变化，需要持续维护
- **哈希化 CSS 类名**：Next.js 构建会生成哈希化类名，网站更新后选择器可能失效
