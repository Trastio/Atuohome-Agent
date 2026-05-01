# 汽车之家车主口碑采集与分析 Agent 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个 FastAPI Web 应用，从汽车之家采集车主口碑、用 LLM 提取买点/槽点标签、以交互式 HTML 页面展示可视化分析结果。

**Architecture:** 单体 FastAPI 应用，Playwright 爬虫作为 BackgroundTask 执行，LLM 标签提取通过 deepseek API 批量调用，结果缓存至 SQLite，Jinja2 渲染交互式仪表盘。

**Tech Stack:** Python 3.10+, FastAPI, uvicorn, Playwright, SQLAlchemy, SQLite, httpx, jieba, pyecharts, matplotlib, wordcloud, Jinja2

---

### Task 1: 项目骨架初始化

**Files:**
- Create: `pyproject.toml`
- Create: `src/__init__.py`
- Create: `src/scraper/__init__.py`
- Create: `src/nlp/__init__.py`
- Create: `src/models/__init__.py`
- Create: `src/storage/__init__.py`
- Create: `src/visualization/__init__.py`
- Create: `src/api/__init__.py`
- Create: `src/web/__init__.py`
- Create: `main.py`
- Create: `data/.gitkeep`

- [ ] **Step 1: 创建 pyproject.toml**

```toml
[project]
name = "autohome-agent"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.30.0",
    "playwright>=1.45.0",
    "sqlalchemy>=2.0.0",
    "httpx>=0.27.0",
    "jieba>=0.42.1",
    "beautifulsoup4>=4.12.0",
    "pyecharts>=2.0.0",
    "matplotlib>=3.8.0",
    "wordcloud>=1.9.0",
    "jinja2>=3.1.0",
    "pydantic>=2.0.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-httpx>=0.30.0",
]
```

- [ ] **Step 2: 创建目录结构和空 __init__.py**

```bash
mkdir -p src/scraper src/nlp src/models src/storage src/visualization src/api src/web/templates data
touch src/__init__.py src/scraper/__init__.py src/nlp/__init__.py src/models/__init__.py
touch src/storage/__init__.py src/visualization/__init__.py src/api/__init__.py src/web/__init__.py
touch data/.gitkeep
```

- [ ] **Step 3: 创建 main.py 骨架**

```python
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="汽车之家口碑分析 Agent", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

- [ ] **Step 4: 创建虚拟环境并安装依赖**

```bash
python -m venv .venv
source .venv/Scripts/activate  # Windows
pip install -e .
playwright install chromium
```

- [ ] **Step 5: 验证启动**

```bash
python main.py
# 访问 http://localhost:8000/health 应返回 {"status":"ok"}
```

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat: initialize project skeleton with FastAPI"
```

---

### Task 2: 数据模型定义

**Files:**
- Create: `src/models/orm.py`
- Create: `src/storage/db.py`

- [ ] **Step 1: 编写 ORM 模型测试**

Create: `tests/test_models.py`

```python
import pytest
from datetime import date, datetime
from src.models.orm import Base, OwnerReview, ReviewTag


class TestOwnerReview:
    def test_create_review_minimal_fields(self):
        review = OwnerReview(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            model_id="56321",
            purchase_date=date(2025, 3, 15),
            best_review_text="用电成本极低，空间宽敞",
            worst_review_text="高速隔音差，内饰塑料感强",
            raw_json={"source": "test"},
        )
        assert review.review_id == "k_12345"
        assert review.owner_id == "阿飞喜欢车"
        assert review.fetched_at is not None  # default=func.now()

    def test_review_owner_id_default_for_anonymous(self):
        review = OwnerReview(
            review_id="k_99999",
            model_full_name="测试车型",
            model_id="00000",
            best_review_text="不错",
            worst_review_text="还行",
            raw_json={},
        )
        # owner_id 为 None 时，parser 会赋值匿名；ORM 允许 None
        assert review.owner_id is None


class TestReviewTag:
    def test_create_pro_tag(self):
        tag = ReviewTag(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            tag_name="用电成本极低",
            sentiment="pro",
            source_text="电费才花了三百多块钱",
            confidence=0.95,
        )
        assert tag.sentiment == "pro"
        assert tag.confidence == 0.95

    def test_create_con_tag(self):
        tag = ReviewTag(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            tag_name="高速隔音差",
            sentiment="con",
            source_text="胎噪和风噪就比较明显",
            confidence=0.90,
        )
        assert tag.sentiment == "con"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_models.py -v
# Expected: FAIL - ModuleNotFoundError: No module named 'src.models.orm'
```

- [ ] **Step 3: 实现 src/models/orm.py**

```python
from datetime import date, datetime
from sqlalchemy import Column, String, Date, Float, JSON, DateTime, ForeignKey, Integer, Enum as SAEnum, func
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class OwnerReview(Base):
    __tablename__ = "owner_reviews"

    review_id = Column(String, primary_key=True)
    owner_id = Column(String, nullable=True)
    model_full_name = Column(String, nullable=False)
    model_id = Column(String, nullable=False, index=True)
    purchase_date = Column(Date, nullable=True)
    best_review_text = Column(String, nullable=False)
    worst_review_text = Column(String, nullable=False)
    raw_json = Column(JSON, nullable=True)
    fetched_at = Column(DateTime, default=func.now())


class ReviewTag(Base):
    __tablename__ = "review_tags"

    id = Column(Integer, primary_key=True, autoincrement=True)
    review_id = Column(String, ForeignKey("owner_reviews.review_id"), nullable=False, index=True)
    owner_id = Column(String, nullable=False)
    model_full_name = Column(String, nullable=False)
    tag_name = Column(String, nullable=False)
    sentiment = Column(String, nullable=False)  # "pro" or "con"
    source_text = Column(String, nullable=True)
    confidence = Column(Float, nullable=False, default=0.0)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_models.py -v
# Expected: PASS (2 tests)
```

- [ ] **Step 5: 实现 src/storage/db.py**

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from src.models.orm import Base

_engine = None
_SessionLocal = None


def init_db(db_url: str = "sqlite:///data/autohome.db"):
    global _engine, _SessionLocal
    _engine = create_engine(db_url, echo=False)
    _SessionLocal = sessionmaker(bind=_engine)
    Base.metadata.create_all(_engine)


def get_session() -> Session:
    if _SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _SessionLocal()
```

- [ ] **Step 6: 写入数据库测试**

Write test in `tests/test_storage.py`:

```python
import pytest
import os
from src.storage.db import init_db, get_session
from src.models.orm import OwnerReview, ReviewTag


@pytest.fixture(autouse=True)
def setup_db(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(f"sqlite:///{db_path}")
    yield
    os.unlink(db_path)


class TestStorage:
    def test_insert_and_query_review(self):
        session = get_session()
        review = OwnerReview(
            review_id="k_test_1",
            owner_id="测试车主",
            model_full_name="测试车型",
            model_id="00001",
            best_review_text="好",
            worst_review_text="不好",
            raw_json={},
        )
        session.add(review)
        session.commit()

        result = session.query(OwnerReview).filter_by(review_id="k_test_1").first()
        assert result.owner_id == "测试车主"
        session.close()

    def test_upsert_dedup(self):
        session = get_session()
        r1 = OwnerReview(review_id="k_dup", model_full_name="X", model_id="1", best_review_text="a", worst_review_text="b", raw_json={})
        session.add(r1)
        session.commit()

        # 尝试插入同 ID 记录
        from sqlalchemy.dialects.sqlite import insert
        stmt = insert(OwnerReview).values(review_id="k_dup", model_full_name="X", model_id="1", best_review_text="c", worst_review_text="d", raw_json={})
        stmt = stmt.on_conflict_do_update(
            index_elements=["review_id"],
            set_=dict(best_review_text="c", worst_review_text="d")
        )
        session.execute(stmt)
        session.commit()

        result = session.query(OwnerReview).filter_by(review_id="k_dup").first()
        assert result.best_review_text == "c"  # updated
        session.close()
```

- [ ] **Step 7: 运行存储测试确认通过**

```bash
pytest tests/test_storage.py -v
# Expected: PASS (2 tests)
```

- [ ] **Step 8: Commit**

```bash
git add src/models/orm.py src/storage/db.py tests/
git commit -m "feat: add ORM models and SQLite storage layer"
```

---

### Task 3: 爬虫 — DOM 选择器配置

**Files:**
- Create: `src/scraper/selectors.py`

- [ ] **Step 1: 编写选择器配置测试**

Create: `tests/test_selectors.py`

```python
from src.scraper.selectors import Selectors


class TestSelectors:
    def test_review_card_selector_is_string(self):
        assert isinstance(Selectors.REVIEW_CARD, str)
        assert len(Selectors.REVIEW_CARD) > 0

    def test_all_selectors_are_strings(self):
        for attr in dir(Selectors):
            if attr.isupper() and not attr.startswith("_"):
                val = getattr(Selectors, attr)
                assert isinstance(val, str), f"{attr} should be str, got {type(val)}"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_selectors.py -v
# Expected: FAIL - ModuleNotFoundError
```

- [ ] **Step 3: 实现 src/scraper/selectors.py**

```python
class Selectors:
    """汽车之家口碑页面 DOM 选择器映射。
    
    页面结构变更时只需修改此文件。
    所有选择器使用 CSS selector 语法。
    """
    # 口碑列表容器
    REVIEW_LIST = "div.kb-list"
    # 单条口碑卡片
    REVIEW_CARD = "div.kb-con"
    # 车主昵称
    OWNER_NAME = "div.kb-user-info a.name"
    # 车型全称
    MODEL_FULL_NAME = "div.kb-car-info a.car-name"
    # 购车日期
    PURCHASE_DATE = "div.kb-car-info span.date"
    # 最满意文本
    BEST_REVIEW = "div.kb-text div.text-box div.text-con p"
    # 最不满意文本 — 口碑卡片内第二个 text-box
    # (通过卡片内 text-box 的索引区分)
    REVIEW_TEXT_BOXES = "div.kb-text div.text-box"
    # 展开全文按钮
    EXPAND_BTN = "a.more-text"
    # 分页下一页
    NEXT_PAGE = "div.page a.page-item-next"
    # 总页数
    TOTAL_PAGES = "div.page span.page-item-info"
    # 车型搜索输入框
    SEARCH_INPUT = "input#search-input"
    # 车型搜索结果列表
    SEARCH_RESULTS = "div.search-result-list a.search-result-item"
    # 车型搜索结果 — 车型 ID (从 href 提取)
    # 口碑 URL 格式: https://k.autohome.com.cn/{series_id}/koubei/
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_selectors.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/scraper/selectors.py tests/test_selectors.py
git commit -m "feat: add autohome review page DOM selector config"
```

---

### Task 4: 爬虫 — Playwright 页面抓取器

**Files:**
- Create: `src/scraper/fetcher.py`

- [ ] **Step 1: 编写 fetcher 测试**

Create: `tests/test_fetcher.py`

```python
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from src.scraper.fetcher import ReviewFetcher


class TestReviewFetcher:
    @pytest.mark.asyncio
    async def test_fetch_url_constructs_correctly(self):
        fetcher = ReviewFetcher(headless=True)
        url = fetcher.build_url(series_id="56321", page=1)
        assert url == "https://k.autohome.com.cn/56321/koubei/index_1.html"

    def test_delay_range_is_valid(self):
        fetcher = ReviewFetcher(min_delay=2, max_delay=5)
        for _ in range(20):
            delay = fetcher.random_delay()
            assert 2.0 <= delay <= 5.0

    @pytest.mark.asyncio
    async def test_fetch_page_returns_html(self):
        fetcher = ReviewFetcher(headless=True)
        # Mock Playwright
        mock_page = AsyncMock()
        mock_page.content = AsyncMock(return_value="<html><body>test</body></html>")
        mock_browser = AsyncMock()
        mock_context = AsyncMock()
        mock_browser.new_context = AsyncMock(return_value=mock_context)
        mock_context.new_page = AsyncMock(return_value=mock_page)

        with patch.object(fetcher, '_launch_browser', return_value=mock_browser):
            html = await fetcher.fetch_page("https://example.com")
            assert "<html>" in html

    def test_user_agent_rotation(self):
        fetcher = ReviewFetcher(headless=True)
        ua1 = fetcher.random_ua()
        ua2 = fetcher.random_ua()
        # UA 列表中有多个选项时，两次可能不同
        assert "Mozilla" in ua1
        assert "Mozilla" in ua2
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_fetcher.py -v
# Expected: FAIL - ModuleNotFoundError
```

- [ ] **Step 3: 实现 src/scraper/fetcher.py**

```python
import asyncio
import random
import logging
from playwright.async_api import async_playwright, Browser, Page

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

VIEWPORTS = [(1920, 1080), (1366, 768), (1536, 864)]


class ReviewFetcher:
    """汽车之家口碑页面抓取器"""

    BASE_URL = "https://k.autohome.com.cn"

    def __init__(self, headless: bool = True, min_delay: float = 2.0, max_delay: float = 5.0):
        self.headless = headless
        self.min_delay = min_delay
        self.max_delay = max_delay
        self._playwright = None
        self._browser: Browser | None = None

    def build_url(self, series_id: str, page: int = 1) -> str:
        if page == 1:
            return f"{self.BASE_URL}/{series_id}/koubei/"
        return f"{self.BASE_URL}/{series_id}/koubei/index_{page}.html"

    def random_delay(self) -> float:
        return random.uniform(self.min_delay, self.max_delay)

    def random_ua(self) -> str:
        return random.choice(USER_AGENTS)

    def random_viewport(self) -> dict:
        w, h = random.choice(VIEWPORTS)
        return {"width": w, "height": h}

    async def _launch_browser(self) -> Browser:
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=self.headless)
        return self._browser

    async def fetch_page(self, url: str, retries: int = 3) -> str:
        if not self._browser:
            await self._launch_browser()

        for attempt in range(retries):
            try:
                context = await self._browser.new_context(
                    user_agent=self.random_ua(),
                    viewport=self.random_viewport(),
                )
                page = await context.new_page()
                await page.goto(url, wait_until="networkidle", timeout=30000)
                content = await page.content()
                await context.close()
                return content
            except Exception as e:
                logger.warning(f"Fetch attempt {attempt + 1}/{retries} failed: {e}")
                if attempt < retries - 1:
                    wait = 2 ** attempt * 2  # 2s, 4s, 8s
                    await asyncio.sleep(wait)
                else:
                    raise RuntimeError(f"Failed to fetch {url} after {retries} attempts: {e}")

    async def close(self):
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_fetcher.py -v
# Expected: PASS
```

- [ ] **Step 5: Commit**

```bash
git add src/scraper/fetcher.py tests/test_fetcher.py
git commit -m "feat: add Playwright-based page fetcher with stealth config"
```

---

### Task 5: 爬虫 — 口碑解析器

**Files:**
- Create: `src/scraper/parser.py`

- [ ] **Step 1: 编写 parser 测试**

Create: `tests/test_parser.py`

```python
from src.scraper.parser import ReviewParser


SAMPLE_HTML = """
<div class="kb-con">
  <div class="kb-user-info">
    <a class="name">阿飞喜欢车</a>
  </div>
  <div class="kb-car-info">
    <a class="car-name">元UP 2025款 智驾版 401KM 活力版</a>
    <span class="date">2025-03-15</span>
  </div>
  <div class="kb-text">
    <div class="text-box">
      <div class="text-con"><p>最满意文本内容</p></div>
    </div>
    <div class="text-box">
      <div class="text-con"><p>最不满意文本内容</p></div>
    </div>
  </div>
</div>
"""

ANONYMOUS_HTML = """
<div class="kb-con">
  <div class="kb-user-info">
    <a class="name"></a>
  </div>
  <div class="kb-car-info">
    <a class="car-name">测试车型 2025款</a>
    <span class="date">2025-01-01</span>
  </div>
  <div class="kb-text">
    <div class="text-box">
      <div class="text-con"><p>满意</p></div>
    </div>
    <div class="text-box">
      <div class="text-con"><p>不满意</p></div>
    </div>
  </div>
</div>
"""


class TestReviewParser:
    def test_parse_owner_name(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "html.parser")
        card = soup.select_one("div.kb-con")
        parser = ReviewParser()
        name = parser.parse_owner_name(card)
        assert name == "阿飞喜欢车"

    def test_parse_anonymous_owner(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(ANONYMOUS_HTML, "html.parser")
        card = soup.select_one("div.kb-con")
        parser = ReviewParser()
        name = parser.parse_owner_name(card)
        assert name == "匿名车主"

    def test_parse_model_full_name(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "html.parser")
        card = soup.select_one("div.kb-con")
        parser = ReviewParser()
        model = parser.parse_model_name(card)
        assert "元UP" in model
        assert "2025款" in model

    def test_parse_review_texts(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "html.parser")
        card = soup.select_one("div.kb-con")
        parser = ReviewParser()
        best, worst = parser.parse_review_texts(card)
        assert best == "最满意文本内容"
        assert worst == "最不满意文本内容"

    def test_parse_full_card(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "html.parser")
        card = soup.select_one("div.kb-con")
        parser = ReviewParser()
        result = parser.parse_card(card, counter=0)
        assert result["owner_id"] == "阿飞喜欢车"
        assert result["model_full_name"] == "元UP 2025款 智驾版 401KM 活力版"
        assert result["best_review_text"] == "最满意文本内容"
        assert result["worst_review_text"] == "最不满意文本内容"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_parser.py -v
# Expected: FAIL
```

- [ ] **Step 3: 实现 src/scraper/parser.py**

```python
from bs4 import BeautifulSoup
from src.scraper.selectors import Selectors


class ReviewParser:
    """汽车之家口碑 HTML 解析器"""

    def parse_owner_name(self, card: BeautifulSoup) -> str:
        el = card.select_one(Selectors.OWNER_NAME)
        if el and el.text.strip():
            return el.text.strip()
        return "匿名车主"

    def parse_model_name(self, card: BeautifulSoup) -> str:
        el = card.select_one(Selectors.MODEL_FULL_NAME)
        return el.text.strip() if el else ""

    def parse_purchase_date(self, card: BeautifulSoup) -> str | None:
        el = card.select_one(Selectors.PURCHASE_DATE)
        return el.text.strip() if el else None

    def parse_review_texts(self, card: BeautifulSoup) -> tuple[str, str]:
        boxes = card.select(Selectors.REVIEW_TEXT_BOXES)
        best_text = ""
        worst_text = ""
        if len(boxes) >= 1:
            p1 = boxes[0].select_one("div.text-con p")
            best_text = p1.text.strip() if p1 else ""
        if len(boxes) >= 2:
            p2 = boxes[1].select_one("div.text-con p")
            worst_text = p2.text.strip() if p2 else ""
        return best_text, worst_text

    def parse_card(self, card: BeautifulSoup, counter: int) -> dict:
        best, worst = self.parse_review_texts(card)
        # 从 card 的 data 属性或链接提取 review_id
        review_link = card.select_one("a[href*='koubei']")
        review_id = ""
        if review_link:
            import re
            match = re.search(r'/koubei/detail_(\d+)', review_link.get("href", ""))
            review_id = f"k_{match.group(1)}" if match else f"k_unknown_{counter}"

        owner = self.parse_owner_name(card)
        if not owner.strip():
            owner = f"匿名车主_{counter}"

        return {
            "review_id": review_id,
            "owner_id": owner,
            "model_full_name": self.parse_model_name(card),
            "purchase_date": self.parse_purchase_date(card),
            "best_review_text": best,
            "worst_review_text": worst,
        }

    def parse_review_list(self, html: str) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select(Selectors.REVIEW_CARD)
        return [self.parse_card(card, i) for i, card in enumerate(cards)]

    def parse_total_pages(self, html: str) -> int:
        soup = BeautifulSoup(html, "html.parser")
        el = soup.select_one(Selectors.TOTAL_PAGES)
        if el:
            import re
            match = re.search(r'共(\d+)页', el.text)
            if match:
                return int(match.group(1))
        return 1
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_parser.py -v
# Expected: PASS (5 tests)
```

- [ ] **Step 5: Commit**

```bash
git add src/scraper/parser.py tests/test_parser.py
git commit -m "feat: add review HTML parser with owner/model/text extraction"
```

---

### Task 6: 爬虫 — 车型搜索

**Files:**
- Create: `src/scraper/searcher.py`

- [ ] **Step 1: 实现 src/scraper/searcher.py**

```python
import logging
from src.scraper.fetcher import ReviewFetcher

logger = logging.getLogger(__name__)


class ModelSearcher:
    """通过汽车之家搜索接口匹配车型名称，返回 series_id 和 model_full_name"""

    SEARCH_URL = "https://k.autohome.com.cn/ajax/search"

    def __init__(self, fetcher: ReviewFetcher):
        self.fetcher = fetcher

    async def search(self, keyword: str) -> list[dict]:
        """搜索车型，返回 [{"series_id": "...", "name": "..."}]"""
        from bs4 import BeautifulSoup
        url = f"{self.SEARCH_URL}?keyword={keyword}"
        html = await self.fetcher.fetch_page(url)
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for item in soup.select("a.search-result-item"):
            href = item.get("href", "")
            name = item.select_one("span.car-name")
            series_id = ""
            import re
            match = re.search(r'/(\d+)/', href)
            if match:
                series_id = match.group(1)
            results.append({
                "series_id": series_id,
                "name": name.text.strip() if name else item.text.strip(),
            })
        return results
```

- [ ] **Step 2: Commit**

```bash
git add src/scraper/searcher.py
git commit -m "feat: add model name search for autohome series lookup"
```

---

### Task 7: LLM 客户端

**Files:**
- Create: `src/nlp/llm_client.py`

- [ ] **Step 1: 编写 LLM 客户端测试**

Create: `tests/test_llm_client.py`

```python
import pytest
import json
from unittest.mock import patch, MagicMock
from src.nlp.llm_client import LLMClient


SAMPLE_LLM_RESPONSE = {
    "pros": [
        {"tag": "用电成本极低", "confidence": 0.95, "source": "电费才花了三百多块钱"},
        {"tag": "后排空间宽敞", "confidence": 0.90, "source": "空间表现同样让人惊喜"},
    ],
    "cons": [
        {"tag": "高速隔音差", "confidence": 0.90, "source": "胎噪和风噪就比较明显"},
        {"tag": "内饰塑料感强", "confidence": 0.85, "source": "内饰用了较多硬塑料"},
    ],
}


class TestLLMClient:
    def test_parse_valid_json_response(self):
        client = LLMClient()
        result = client.parse_response(json.dumps(SAMPLE_LLM_RESPONSE))
        assert len(result["pros"]) == 2
        assert len(result["cons"]) == 2
        assert result["pros"][0]["tag"] == "用电成本极低"

    def test_parse_invalid_json_returns_empty(self):
        client = LLMClient()
        result = client.parse_response("not valid json {{}")
        assert result["pros"] == []
        assert result["cons"] == []

    def test_parse_json_with_missing_fields(self):
        client = LLMClient()
        partial = '{"pros": [], "cons": []}'
        result = client.parse_response(partial)
        assert result["pros"] == []
        assert result["cons"] == []

    def test_parse_response_with_code_block(self):
        """LLM 有时会在 JSON 外包裹 ```json ... ```"""
        client = LLMClient()
        response = '```json\n' + json.dumps(SAMPLE_LLM_RESPONSE) + '\n```'
        result = client.parse_response(response)
        assert len(result["pros"]) == 2

    def test_build_prompt_includes_review_text(self):
        client = LLMClient()
        prompt = client.build_prompt(
            best_review="用电成本极低，空间宽敞",
            worst_review="高速隔音差，内饰塑料感强",
        )
        assert "用电成本极低" in prompt
        assert "高速隔音差" in prompt
        assert "汽车产品分析师" in prompt
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_llm_client.py -v
# Expected: FAIL
```

- [ ] **Step 3: 实现 src/nlp/llm_client.py**

```python
import json
import logging
import re
import httpx

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位汽车产品分析师。请分析以下车主口碑文本，从中提取买点（优点）和槽点（缺点）标签。

规则：
1. 标签不超过8个字，使用汽车行业通用表述（如"用电成本低""高速隔音差"）
2. 只提取有明确评价倾向的内容，忽略纯客观事实描述
3. 每个标签附带 0-1 之间的置信度和原始句子片段
4. 输出严格JSON格式，不要包含任何其他文字

示例输出：
{"pros":[{"tag":"用电成本极低","confidence":0.95,"source":"电费才花了三百多块钱"}],"cons":[{"tag":"高速隔音差","confidence":0.90,"source":"胎噪和风噪就比较明显"}]}"""


class LLMClient:
    def __init__(self, base_url: str = "https://api.deepseek.com/anthropic",
                 api_key: str = "", model: str = "deepseek-v4-pro"):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model

    def build_prompt(self, best_review: str, worst_review: str) -> str:
        return f"""最满意：
{best_review}

最不满意：
{worst_review}"""

    def parse_response(self, response_text: str) -> dict:
        text = response_text.strip()
        # 处理 ```json ... ``` 包裹
        code_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
        if code_match:
            text = code_match.group(1).strip()
        # 提取第一个 { 到最后一个 } 之间的内容
        brace_match = re.search(r'\{.*\}', text, re.DOTALL)
        if brace_match:
            text = brace_match.group(0)
        try:
            data = json.loads(text)
            return {
                "pros": data.get("pros", []),
                "cons": data.get("cons", []),
            }
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse LLM JSON: {e}\nRaw: {text[:200]}")
            return {"pros": [], "cons": []}

    async def analyze(self, best_review: str, worst_review: str) -> dict:
        user_prompt = self.build_prompt(best_review, worst_review)
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": 1024,
                    "temperature": 0,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "5")
                logger.warning(f"Rate limited, waiting {retry_after}s")
                import asyncio
                await asyncio.sleep(int(retry_after))
                return await self.analyze(best_review, worst_review)

            response.raise_for_status()
            data = response.json()
            content = data["content"][0]["text"]
            return self.parse_response(content)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_llm_client.py -v
# Expected: PASS (5 tests)
```

- [ ] **Step 5: Commit**

```bash
git add src/nlp/llm_client.py tests/test_llm_client.py
git commit -m "feat: add LLM client for review tag extraction using deepseek API"
```

---

### Task 8: LLM 批量标签提取器

**Files:**
- Create: `src/nlp/tagger.py`

- [ ] **Step 1: 编写 tagger 测试**

Create: `tests/test_tagger.py`

```python
import pytest
from unittest.mock import patch, AsyncMock
from src.nlp.tagger import ReviewTagger
from src.nlp.llm_client import LLMClient


class TestReviewTagger:
    @pytest.mark.asyncio
    async def test_tag_single_review(self):
        mock_llm = AsyncMock(spec=LLMClient)
        mock_llm.analyze.return_value = {
            "pros": [{"tag": "用电成本极低", "confidence": 0.95, "source": "test"}],
            "cons": [{"tag": "高速隔音差", "confidence": 0.90, "source": "test"}],
        }

        tagger = ReviewTagger(mock_llm, interval=0)
        tags = await tagger.tag_one(
            review_id="k_001",
            owner_id="测试车主",
            model_full_name="测试车型",
            best_review="好",
            worst_review="不好",
        )
        assert len(tags) == 2
        assert tags[0]["sentiment"] == "pro"
        assert tags[1]["sentiment"] == "con"

    @pytest.mark.asyncio
    async def test_tag_one_retry_on_json_failure(self):
        mock_llm = AsyncMock(spec=LLMClient)
        mock_llm.analyze.side_effect = [
            {"pros": [], "cons": []},  # first attempt returns empty (simulated parse failure)
            {"pros": [{"tag": "好", "confidence": 0.8, "source": "x"}], "cons": []},
        ]
        tagger = ReviewTagger(mock_llm, interval=0, max_retries=2)
        tags = await tagger.tag_one("k_001", "车主", "车型", "好", "坏")
        # 第二次成功
        assert len(tags) == 1

    @pytest.mark.asyncio
    async def test_tag_one_skips_after_max_retries(self):
        mock_llm = AsyncMock(spec=LLMClient)
        mock_llm.analyze.return_value = {"pros": [], "cons": []}
        tagger = ReviewTagger(mock_llm, interval=0, max_retries=2)
        tags = await tagger.tag_one("k_001", "车主", "车型", "好", "坏")
        # 重试完仍为空则跳过
        assert tags == []

    def test_get_pending_reviews(self):
        from unittest.mock import MagicMock
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        tagger = ReviewTagger(AsyncMock())
        tagger.get_pending_reviews(mock_session)
        # 应该调用查询
        mock_session.query.assert_called_once()
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_tagger.py -v
# Expected: FAIL
```

- [ ] **Step 3: 实现 src/nlp/tagger.py**

```python
import asyncio
import logging
from src.nlp.llm_client import LLMClient

logger = logging.getLogger(__name__)


class ReviewTagger:
    def __init__(self, llm_client: LLMClient, interval: float = 1.5, max_retries: int = 2):
        self.llm = llm_client
        self.interval = interval
        self.max_retries = max_retries

    def get_pending_reviews(self, session):
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import select
        tagged_ids = select(ReviewTag.review_id).distinct()
        pending = session.query(OwnerReview).filter(
            ~OwnerReview.review_id.in_(tagged_ids)
        ).all()
        return pending

    async def tag_one(self, review_id: str, owner_id: str, model_full_name: str,
                      best_review: str, worst_review: str) -> list[dict]:
        for attempt in range(self.max_retries):
            result = await self.llm.analyze(best_review, worst_review)
            tags = []
            for p in result.get("pros", []):
                tags.append({
                    "review_id": review_id,
                    "owner_id": owner_id,
                    "model_full_name": model_full_name,
                    "tag_name": p["tag"],
                    "sentiment": "pro",
                    "source_text": p.get("source", ""),
                    "confidence": p.get("confidence", 0.0),
                })
            for c in result.get("cons", []):
                tags.append({
                    "review_id": review_id,
                    "owner_id": owner_id,
                    "model_full_name": model_full_name,
                    "tag_name": c["tag"],
                    "sentiment": "con",
                    "source_text": c.get("source", ""),
                    "confidence": c.get("confidence", 0.0),
                })
            if tags:
                return tags
            logger.warning(f"No tags extracted for {review_id}, attempt {attempt + 1}/{self.max_retries}")
            if attempt < self.max_retries - 1:
                await asyncio.sleep(1)
        return []

    async def tag_batch(self, session) -> int:
        from src.models.orm import ReviewTag
        pending = self.get_pending_reviews(session)
        total_tagged = 0
        for review in pending:
            await asyncio.sleep(self.interval)
            tags = await self.tag_one(
                review.review_id, review.owner_id or "匿名车主",
                review.model_full_name, review.best_review_text, review.worst_review_text,
            )
            for t in tags:
                session.add(ReviewTag(**t))
            session.commit()
            total_tagged += len(tags)
            logger.info(f"Tagged review {review.review_id}: {len(tags)} tags")
        return total_tagged
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_tagger.py -v
# Expected: PASS (4 tests)
```

- [ ] **Step 5: Commit**

```bash
git add src/nlp/tagger.py tests/test_tagger.py
git commit -m "feat: add batch LLM tagger with retry and resume support"
```

---

### Task 9: 爬虫编排 & 采集服务

**Files:**
- Create: `src/scraper/collector.py`

- [ ] **Step 1: 实现 src/scraper/collector.py**

```python
import asyncio
import logging
from src.scraper.fetcher import ReviewFetcher
from src.scraper.parser import ReviewParser
from src.scraper.searcher import ModelSearcher
from src.storage.db import get_session
from src.models.orm import OwnerReview
from sqlalchemy.dialects.sqlite import insert

logger = logging.getLogger(__name__)


class ReviewCollector:
    def __init__(self, fetcher: ReviewFetcher):
        self.fetcher = fetcher
        self.parser = ReviewParser()
        self.searcher = ModelSearcher(fetcher)

    async def resolve_target(self, input_str: str) -> dict:
        """根据 URL 或关键词解析目标车型"""
        import re
        url_match = re.search(r'k\.autohome\.com\.cn/(\d+)/', input_str)
        if url_match:
            return {"series_id": url_match.group(1), "method": "url"}
        # 关键词搜索
        results = await self.searcher.search(input_str)
        if results:
            return {"series_id": results[0]["series_id"], "method": "search",
                    "results": results}
        raise ValueError(f"未找到匹配车型: {input_str}")

    async def collect(self, series_id: str, max_pages: int | None = None) -> int:
        """采集指定车系的所有口碑页，返回采集条数"""
        # 获取第一页以读取总页数
        first_url = self.fetcher.build_url(series_id, page=1)
        html = await self.fetcher.fetch_page(first_url)
        reviews = self.parser.parse_review_list(html)
        total_pages = self.parser.parse_total_pages(html)
        saved = self._save_reviews(reviews, series_id)

        actual_pages = min(total_pages, max_pages) if max_pages else total_pages
        for page in range(2, actual_pages + 1):
            await asyncio.sleep(self.fetcher.random_delay())
            url = self.fetcher.build_url(series_id, page=page)
            html = await self.fetcher.fetch_page(url)
            page_reviews = self.parser.parse_review_list(html)
            saved += self._save_reviews(page_reviews, series_id)
            logger.info(f"Page {page}/{actual_pages}: {len(page_reviews)} reviews, total saved: {saved}")

        return saved

    def _save_reviews(self, reviews: list[dict], model_id: str) -> int:
        session = get_session()
        count = 0
        for r in reviews:
            stmt = insert(OwnerReview).values(
                review_id=r["review_id"],
                owner_id=r["owner_id"],
                model_full_name=r["model_full_name"],
                model_id=model_id,
                purchase_date=r.get("purchase_date"),
                best_review_text=r["best_review_text"],
                worst_review_text=r["worst_review_text"],
                raw_json=r,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["review_id"],
                set_=dict(best_review_text=r["best_review_text"],
                          worst_review_text=r["worst_review_text"])
            )
            session.execute(stmt)
            count += 1
        session.commit()
        session.close()
        return count
```

- [ ] **Step 2: Commit**

```bash
git add src/scraper/collector.py
git commit -m "feat: add review collector with URL/name resolution and pagination"
```

---

### Task 10: 可视化 — 柱状图

**Files:**
- Create: `src/visualization/bar_chart.py`

- [ ] **Step 1: 实现 src/visualization/bar_chart.py**

```python
from pyecharts.charts import Bar
from pyecharts import options as opts
from src.storage.db import get_session
from src.models.orm import ReviewTag
from sqlalchemy import func


def build_bar_chart(model_id: str) -> Bar:
    session = get_session()

    # 买点 Top-10
    pros = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
        .group_by(ReviewTag.tag_name)
        .order_by(func.count(ReviewTag.review_id.distinct()).desc())
        .limit(10).all()
    )
    # 槽点 Top-10
    cons = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
        .group_by(ReviewTag.tag_name)
        .order_by(func.count(ReviewTag.review_id.distinct()).desc())
        .limit(10).all()
    )
    session.close()

    # 水平柱状图 — 买点
    pro_names = [p[0] for p in reversed(pros)]
    pro_values = [p[1] for p in reversed(pros)]
    bar = (
        Bar(init_opts=opts.InitOpts(width="800px", height="500px"))
        .add_xaxis(pro_names)
        .add_yaxis("买点 · 提及车主数", pro_values, color="#22c55e",
                   label_opts=opts.LabelOpts(position="right"))
        .reversal_axis()
        .set_global_opts(
            title_opts=opts.TitleOpts(title=f"车型口碑分析"),
            xaxis_opts=opts.AxisOpts(name="提及车主数"),
        )
    )
    return bar


def bar_chart_to_json(model_id: str) -> dict:
    """返回柱状图数据 JSON，供仪表盘使用"""
    session = get_session()
    pros_q = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
        .group_by(ReviewTag.tag_name)
        .order_by(func.count(ReviewTag.review_id.distinct()).desc())
        .limit(10).all()
    )
    cons_q = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
        .group_by(ReviewTag.tag_name)
        .order_by(func.count(ReviewTag.review_id.distinct()).desc())
        .limit(10).all()
    )
    session.close()
    return {
        "pros": [{"tag": p[0], "count": p[1]} for p in pros_q],
        "cons": [{"tag": c[0], "count": c[1]} for c in cons_q],
    }
```

- [ ] **Step 2: Commit**

```bash
git add src/visualization/bar_chart.py
git commit -m "feat: add bar chart visualization for pros/cons frequency"
```

---

### Task 11: 可视化 — 词云

**Files:**
- Create: `src/visualization/wordcloud_gen.py`

- [ ] **Step 1: 实现 src/visualization/wordcloud_gen.py**

```python
import base64
import io
from collections import Counter
import jieba
from wordcloud import WordCloud
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from src.storage.db import get_session
from src.models.orm import OwnerReview

STOP_WORDS = {"的", "了", "是", "在", "和", "就", "都", "也", "还", "有", "不", "与", "这", "那", "但", "及", "或", "等", "等"}


def _load_review_texts(model_id: str, text_field: str) -> str:
    session = get_session()
    reviews = session.query(getattr(OwnerReview, text_field)).filter(
        OwnerReview.model_id == model_id
    ).all()
    session.close()
    return " ".join(r[0] for r in reviews if r[0])


def _generate_frequencies(text: str) -> dict:
    words = jieba.cut(text)
    filtered = [w for w in words if len(w) >= 2 and w not in STOP_WORDS]
    return dict(Counter(filtered))


def generate_wordcloud_image(model_id: str, sentiment: str = "pro") -> str:
    """返回 base64 编码的词云 PNG"""
    field = "best_review_text" if sentiment == "pro" else "worst_review_text"
    colormap = "Greens" if sentiment == "pro" else "Reds"
    text = _load_review_texts(model_id, field)
    if not text:
        return ""

    frequencies = _generate_frequencies(text)
    if not frequencies:
        return ""

    wc = WordCloud(
        font_path="C:/Windows/Fonts/msyh.ttc",  # 微软雅黑，支持中文
        width=800, height=500,
        background_color="white",
        colormap=colormap,
        max_words=100,
        max_font_size=120,
    )
    wc.generate_from_frequencies(frequencies)

    buf = io.BytesIO()
    plt.figure(figsize=(10, 6.25))
    plt.imshow(wc, interpolation="bilinear")
    plt.axis("off")
    plt.tight_layout(pad=0)
    plt.savefig(buf, format="png", dpi=100, bbox_inches="tight")
    plt.close()
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()
```

- [ ] **Step 2: Commit**

```bash
git add src/visualization/wordcloud_gen.py
git commit -m "feat: add word cloud generation with jieba tokenization"
```

---

### Task 12: 可视化 — 仪表盘聚合

**Files:**
- Create: `src/visualization/dashboard.py`

- [ ] **Step 1: 实现 src/visualization/dashboard.py**

```python
from datetime import datetime
from src.visualization.bar_chart import bar_chart_to_json
from src.visualization.wordcloud_gen import generate_wordcloud_image
from src.storage.db import get_session
from src.models.orm import OwnerReview


def build_dashboard_data(model_id: str) -> dict:
    session = get_session()
    review_count = session.query(OwnerReview).filter(
        OwnerReview.model_id == model_id
    ).count()
    model_name_result = session.query(OwnerReview.model_full_name).filter(
        OwnerReview.model_id == model_id
    ).first()
    session.close()

    model_name = model_name_result[0] if model_name_result else model_id

    return {
        "model_id": model_id,
        "model_name": model_name,
        "review_count": review_count,
        "insufficient_data": review_count < 5,
        "bar_chart": bar_chart_to_json(model_id),
        "pro_wordcloud_b64": generate_wordcloud_image(model_id, "pro"),
        "con_wordcloud_b64": generate_wordcloud_image(model_id, "con"),
        "generated_at": datetime.now().isoformat(),
    }
```

- [ ] **Step 2: Commit**

```bash
git add src/visualization/dashboard.py
git commit -m "feat: add dashboard aggregation for visualization data"
```

---

### Task 13: API — Pydantic Schemas

**Files:**
- Create: `src/api/schemas.py`

- [ ] **Step 1: 实现 src/api/schemas.py**

```python
from pydantic import BaseModel, Field
from datetime import date, datetime
from typing import Optional


class FetchRequest(BaseModel):
    input: str = Field(description="车型 URL 或关键词, e.g. 'https://k.autohome.com.cn/56321/koubei/' or '元UP 2025款'")
    max_pages: Optional[int] = Field(default=None, description="最大采集页数, 不传则全量")


class FetchResponse(BaseModel):
    task_id: str
    status: str = "started"
    message: str


class ReviewTagOut(BaseModel):
    tag_name: str
    sentiment: str
    source_text: Optional[str] = None
    confidence: float


class ReviewOut(BaseModel):
    review_id: str
    owner_id: str
    model_full_name: str
    model_id: str
    purchase_date: Optional[date] = None
    best_review_text: str
    worst_review_text: str
    fetched_at: datetime
    tags: list[ReviewTagOut] = []


class ReviewListResponse(BaseModel):
    model_id: str
    total: int
    page: int
    page_size: int
    reviews: list[ReviewOut]


class TagAggregation(BaseModel):
    tag: str
    count: int
    owner_count: int


class AnalysisResponse(BaseModel):
    model_id: str
    model_name: str
    review_count: int
    insufficient_data: bool
    top_pros: list[TagAggregation]
    top_cons: list[TagAggregation]


class VisualizationResponse(BaseModel):
    model_id: str
    model_name: str
    review_count: int
    insufficient_data: bool
    bar_chart: dict
    pro_wordcloud_b64: str
    con_wordcloud_b64: str
    generated_at: str


class TaskStatus(BaseModel):
    task_id: str
    status: str  # "running", "completed", "failed"
    progress: str
    error: Optional[str] = None
```

- [ ] **Step 2: Commit**

```bash
git add src/api/schemas.py
git commit -m "feat: add Pydantic request/response schemas for API"
```

---

### Task 14: API — 路由实现

**Files:**
- Create: `src/api/routes.py`
- Modify: `main.py`

- [ ] **Step 1: 实现 src/api/routes.py**

```python
import uuid
import asyncio
import logging
from fastapi import APIRouter, BackgroundTasks, HTTPException
from src.api.schemas import (
    FetchRequest, FetchResponse, ReviewListResponse, ReviewOut, ReviewTagOut,
    AnalysisResponse, TagAggregation, VisualizationResponse, TaskStatus,
)
from src.storage.db import get_session, init_db
from src.models.orm import OwnerReview, ReviewTag
from src.scraper.fetcher import ReviewFetcher
from src.scraper.collector import ReviewCollector
from src.nlp.llm_client import LLMClient
from src.nlp.tagger import ReviewTagger
from src.visualization.dashboard import build_dashboard_data

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)

# 后台任务状态存储（简化版，生产环境应使用 Redis）
_task_store: dict[str, dict] = {}


def _get_env(key: str, default: str = "") -> str:
    import os
    return os.environ.get(key, default)


async def _run_collect_and_tag(task_id: str, input_str: str, max_pages: int | None):
    try:
        _task_store[task_id]["status"] = "running"
        _task_store[task_id]["progress"] = "正在初始化..."

        fetcher = ReviewFetcher(headless=True)
        collector = ReviewCollector(fetcher)
        llm = LLMClient(
            base_url=_get_env("ANTHROPIC_BASE_URL", "https://api.deepseek.com/anthropic"),
            api_key=_get_env("ANTHROPIC_AUTH_TOKEN", ""),
            model=_get_env("ANTHROPIC_MODEL", "deepseek-v4-pro"),
        )
        tagger = ReviewTagger(llm, interval=1.5)

        # 解析目标
        target = await collector.resolve_target(input_str)
        series_id = target["series_id"]
        _task_store[task_id]["progress"] = f"开始采集车系 {series_id}..."

        # 采集
        saved = await collector.collect(series_id, max_pages)
        _task_store[task_id]["progress"] = f"采集完成，共 {saved} 条口碑。开始 LLM 分析..."

        # 标签提取
        session = get_session()
        tag_count = await tagger.tag_batch(session)
        session.close()

        await fetcher.close()
        _task_store[task_id]["status"] = "completed"
        _task_store[task_id]["progress"] = f"完成！采集 {saved} 条口碑，提取 {tag_count} 个标签"
    except Exception as e:
        logger.exception(f"Task {task_id} failed")
        _task_store[task_id]["status"] = "failed"
        _task_store[task_id]["error"] = str(e)


@router.post("/reviews/fetch", response_model=FetchResponse)
async def trigger_fetch(req: FetchRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())[:8]
    _task_store[task_id] = {"status": "pending", "progress": "", "error": None}
    background_tasks.add_task(_run_collect_and_tag, task_id, req.input, req.max_pages)
    return FetchResponse(task_id=task_id, message=f"采集任务已启动，task_id: {task_id}")


@router.get("/reviews/fetch/{task_id}/status", response_model=TaskStatus)
async def fetch_status(task_id: str):
    if task_id not in _task_store:
        raise HTTPException(404, "任务不存在")
    t = _task_store[task_id]
    return TaskStatus(task_id=task_id, status=t["status"], progress=t.get("progress", ""), error=t.get("error"))


@router.get("/models/{model_id}/reviews", response_model=ReviewListResponse)
async def list_reviews(model_id: str, page: int = 1, page_size: int = 20):
    session = get_session()
    total = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()
    reviews = (
        session.query(OwnerReview)
        .filter(OwnerReview.model_id == model_id)
        .order_by(OwnerReview.fetched_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    result = []
    for r in reviews:
        tags_q = session.query(ReviewTag).filter(ReviewTag.review_id == r.review_id).all()
        tags = [ReviewTagOut(tag_name=t.tag_name, sentiment=t.sentiment, source_text=t.source_text, confidence=t.confidence) for t in tags_q]
        result.append(ReviewOut(
            review_id=r.review_id, owner_id=r.owner_id or "匿名车主",
            model_full_name=r.model_full_name, model_id=r.model_id,
            purchase_date=r.purchase_date, best_review_text=r.best_review_text,
            worst_review_text=r.worst_review_text, fetched_at=r.fetched_at,
            tags=tags,
        ))
    session.close()
    return ReviewListResponse(model_id=model_id, total=total, page=page, page_size=page_size, reviews=result)


@router.get("/models/{model_id}/reviews/analysis", response_model=AnalysisResponse)
async def get_analysis(model_id: str, top_n: int = 10):
    from sqlalchemy import func
    session = get_session()
    model_name_result = session.query(OwnerReview.model_full_name).filter(OwnerReview.model_id == model_id).first()
    cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()

    pros_q = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
        .group_by(ReviewTag.tag_name).order_by(func.count(ReviewTag.review_id.distinct()).desc()).limit(top_n).all()
    )
    cons_q = (
        session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
        .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
        .group_by(ReviewTag.tag_name).order_by(func.count(ReviewTag.review_id.distinct()).desc()).limit(top_n).all()
    )
    session.close()

    return AnalysisResponse(
        model_id=model_id, model_name=model_name_result[0] if model_name_result else model_id,
        review_count=cnt, insufficient_data=cnt < 5,
        top_pros=[TagAggregation(tag=p[0], count=p[1], owner_count=p[1]) for p in pros_q],
        top_cons=[TagAggregation(tag=c[0], count=c[1], owner_count=c[1]) for c in cons_q],
    )


@router.get("/models/{model_id}/reviews/visualization", response_model=VisualizationResponse)
async def get_visualization(model_id: str):
    data = build_dashboard_data(model_id)
    return VisualizationResponse(**data)
```

- [ ] **Step 2: 更新 main.py 注册路由**

在 `main.py` 中 `app = FastAPI(...)` 之后添加：

```python
from src.api.routes import router
from src.storage.db import init_db

app.include_router(router)

@app.on_event("startup")
def startup():
    init_db()
```

- [ ] **Step 3: Commit**

```bash
git add src/api/routes.py main.py
git commit -m "feat: add REST API endpoints for collect, query, analysis, and visualization"
```

---

### Task 15: Web 前端 — HTML 仪表盘

**Files:**
- Create: `src/web/templates/dashboard.html`
- Modify: `main.py`

- [ ] **Step 1: 实现 src/web/templates/dashboard.html**

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ model_name }} - 口碑分析</title>
    <script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: 'Microsoft YaHei', sans-serif; background: #f5f5f5; color: #333; }
        .header { background: linear-gradient(135deg, #1a1a2e, #16213e); color: #fff; padding: 32px 40px; }
        .header h1 { font-size: 28px; margin-bottom: 8px; }
        .header .meta { font-size: 14px; opacity: 0.8; }
        .header .warning { color: #fbbf24; font-size: 14px; margin-top: 8px; }
        .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; padding: 24px 40px; max-width: 1400px; margin: 0 auto; }
        .card { background: #fff; border-radius: 12px; padding: 24px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); }
        .card h2 { font-size: 18px; margin-bottom: 16px; padding-bottom: 8px; border-bottom: 2px solid #e5e7eb; }
        .chart { width: 100%; height: 400px; }
        .wordcloud-card { grid-column: span 2; }
        .wordcloud-row { display: flex; gap: 24px; }
        .wordcloud-half { flex: 1; }
        .wordcloud-half img { width: 100%; border-radius: 8px; }
        @media (max-width: 768px) { .grid { grid-template-columns: 1fr; padding: 16px; } .wordcloud-card { grid-column: span 1; } .wordcloud-row { flex-direction: column; } }
    </style>
</head>
<body>
    <div class="header">
        <h1>{{ model_name }}</h1>
        <div class="meta">已采集 {{ review_count }} 条口碑 | 生成时间: {{ generated_at }}</div>
        {% if insufficient_data %}
        <div class="warning">⚠️ 口碑数据不足5条，分析结果仅供参考</div>
        {% endif %}
    </div>

    <div class="grid">
        <div class="card">
            <h2>🟢 买点 Top-10</h2>
            <div id="pros-chart" class="chart"></div>
        </div>
        <div class="card">
            <h2>🔴 槽点 Top-10</h2>
            <div id="cons-chart" class="chart"></div>
        </div>
        <div class="card wordcloud-card">
            <h2>关键词词云</h2>
            <div class="wordcloud-row">
                <div class="wordcloud-half">
                    <h3 style="color:#16a34a;margin-bottom:12px;">最满意 · 买点词云</h3>
                    {% if pro_wordcloud_b64 %}
                    <img src="data:image/png;base64,{{ pro_wordcloud_b64 }}" alt="买点词云">
                    {% else %}
                    <p style="color:#999;">暂无数据</p>
                    {% endif %}
                </div>
                <div class="wordcloud-half">
                    <h3 style="color:#dc2626;margin-bottom:12px;">最不满意 · 槽点词云</h3>
                    {% if con_wordcloud_b64 %}
                    <img src="data:image/png;base64,{{ con_wordcloud_b64 }}" alt="槽点词云">
                    {% else %}
                    <p style="color:#999;">暂无数据</p>
                    {% endif %}
                </div>
            </div>
        </div>
    </div>

    <script>
    var barData = {{ bar_chart | tojson }};

    function renderBarChart(elementId, data, color) {
        var chart = echarts.init(document.getElementById(elementId));
        chart.setOption({
            tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
            grid: { left: 120, right: 60, top: 10, bottom: 20 },
            xAxis: { type: 'value', name: '提及车主数' },
            yAxis: { type: 'category', data: data.map(function(d) { return d.tag; }), inverse: true,
                     axisLabel: { fontSize: 12 } },
            series: [{
                type: 'bar', data: data.map(function(d) { return d.count; }),
                itemStyle: { color: color, borderRadius: [0, 4, 4, 0] },
                label: { show: true, position: 'right' }
            }]
        });
    }

    renderBarChart('pros-chart', barData.pros || [], '#22c55e');
    renderBarChart('cons-chart', barData.cons || [], '#ef4444');
    </script>
</body>
</html>
```

- [ ] **Step 2: 在 main.py 添加 dashboard 路由**

```python
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="src/web/templates")


@app.get("/dashboard/{model_id}", response_class=HTMLResponse)
async def dashboard(request: Request, model_id: str):
    from src.visualization.dashboard import build_dashboard_data
    data = build_dashboard_data(model_id)
    return templates.TemplateResponse("dashboard.html", {"request": request, **data})
```

- [ ] **Step 3: Commit**

```bash
git add src/web/templates/dashboard.html main.py
git commit -m "feat: add interactive HTML dashboard with ECharts bar charts and word clouds"
```

---

### Task 16: 集成测试 & 最终验证

**Files:**
- Create: `tests/test_api.py`

- [ ] **Step 1: 编写 API 测试**

Create: `tests/test_api.py`

```python
import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def client(tmp_path):
    from src.storage.db import init_db
    db_path = tmp_path / "test_api.db"
    init_db(f"sqlite:///{db_path}")
    with TestClient(app) as c:
        yield c
    import os
    os.unlink(db_path)


class TestAPI:
    def test_health_check(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_list_reviews_empty(self, client):
        resp = client.get("/api/v1/models/99999/reviews")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["reviews"] == []

    def test_analysis_insufficient_data(self, client):
        resp = client.get("/api/v1/models/99999/reviews/analysis")
        assert resp.status_code == 200
        data = resp.json()
        assert data["insufficient_data"] is True

    def test_visualization_empty(self, client):
        resp = client.get("/api/v1/models/99999/reviews/visualization")
        assert resp.status_code == 200
        data = resp.json()
        assert data["review_count"] == 0

    def test_fetch_task_status_not_found(self, client):
        resp = client.get("/api/v1/reviews/fetch/nonexistent/status")
        assert resp.status_code == 404

    def test_dashboard_renders(self, client):
        resp = client.get("/dashboard/99999")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
```

- [ ] **Step 2: 运行全部测试**

```bash
pytest tests/ -v
# Expected: all tests PASS
```

- [ ] **Step 3: 运行主应用验证**

```bash
python main.py
# 浏览器访问:
# - http://localhost:8000/health → {"status":"ok"}
# - http://localhost:8000/docs → OpenAPI 自动文档
# - http://localhost:8000/dashboard/56321 → 可视化仪表盘（空数据）
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_api.py
git commit -m "test: add API integration tests and health check suite"
```

---

## Summary

**Total Tasks:** 16  
**Total Steps:** ~75 (each 2-5 minutes)  
**Files Created:** 22  
**API Endpoints:** 7  
**Test Coverage:** models, storage, selectors, fetcher, parser, llm_client, tagger, API
