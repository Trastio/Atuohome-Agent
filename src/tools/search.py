"""车型搜索 — 汽车之家内部 API 为主，外部引擎为辅

搜索链：汽车之家内部 API（优先，结构化 JSON）→ 外部搜索引擎补漏
"""
import re
import time
import logging
from src.search.engine import get_search_engine

logger = logging.getLogger(__name__)

_SEARCH_CACHE: dict[str, tuple[float, dict]] = {}
_SEARCH_CACHE_TTL = 600
_DETAIL_CACHE: dict[str, tuple[float, dict]] = {}
_DETAIL_CACHE_TTL = 900
_GENERATIONS_CACHE: dict[str, tuple[float, dict]] = {}
_GENERATIONS_CACHE_TTL = 1800
_SIMILAR_CACHE: dict[str, tuple[float, dict]] = {}
_SIMILAR_CACHE_TTL = 1800

_AUTOHOME_PATTERNS = [r'/series/(\d+)/', r'/(\d{4,})/', r'/spec/(\d+)/']


def _extract_series_id(url: str) -> str | None:
    for pat in _AUTOHOME_PATTERNS:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return None


async def _search_autohome_api(keyword: str, brand: str = "",
                               price_min: float = 0, price_max: float = 0,
                               segment: str = "", energy: str = "") -> list[dict]:
    """汽车之家内部 API 搜索 — 结构化 JSON，无需 API Key，最可靠。"""
    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()

        search_keyword = f"{brand} {keyword}".strip() if brand else keyword
        results = await api.search_series(
            search_keyword, limit=20,
            price_min=price_min, price_max=price_max,
            level=segment, energy=energy,
        )

        if results:
            return results

        if brand:
            results = await api.search_series(
                keyword, limit=20,
                price_min=price_min, price_max=price_max,
                level=segment, energy=energy,
            )
            if results:
                return results

        if not keyword and (price_min > 0 or price_max > 0 or segment or energy):
            results = await api.search_series(
                "", limit=20,
                price_min=price_min, price_max=price_max,
                level=segment, energy=energy,
            )
            if results:
                return results

        return []
    except Exception as e:
        logger.warning(f"Autohome API search failed: {e}")
        return []


async def _search_autohome_direct(keyword: str, brand: str = "") -> list[dict]:
    """汽车之家站内搜索 — Playwright 保底方案（API 不可用时降级）"""
    import urllib.parse
    try:
        from src.scraper.fetcher import get_shared_fetcher_async
        from bs4 import BeautifulSoup

        brand_part = f"{brand} " if brand else ""
        query = urllib.parse.quote(f"{brand_part}{keyword}")
        url = f"https://sou.autohome.com.cn/zonghe?q={query}"
        fetcher = await get_shared_fetcher_async()
        html = await fetcher.fetch_page(url, timeout=30000)

        soup = BeautifulSoup(html, "html.parser")
        results = []
        seen = set()

        for item in soup.select("li.search-result-item, div.search-result, div.result-item, li, div"):
            link = item.select_one("a[href*='series'], a[href*='spec'], a[href*='autohome']") or item.select_one("a")
            if not link:
                continue
            href = link.get("href", "")
            if not href or "autohome.com.cn" not in href:
                continue
            name = (link.select_one("h3, .title, [class*=title], [class*=name]") or link)
            name_text = name.text.strip() if name else link.text.strip()
            if not name_text or len(name_text) < 2:
                continue

            sid = _extract_series_id(href)
            if not sid or sid in seen:
                continue
            seen.add(sid)
            results.append({
                "series_id": sid,
                "name": re.sub(r'\s+', ' ', name_text)[:60],
                "url": href if href.startswith("http") else f"https:{href}",
                "description": "",
                "source": "autohome_direct",
            })

        if results:
            return results

        for link in soup.select("a[href*='autohome.com.cn']"):
            href = link.get("href", "")
            sid = _extract_series_id(href)
            if not sid or sid in seen:
                continue
            seen.add(sid)
            name_text = link.text.strip()
            if len(name_text) < 2:
                name_text = f"series_{sid}"
            results.append({
                "series_id": sid,
                "name": re.sub(r'\s+', ' ', name_text)[:60],
                "url": href if href.startswith("http") else f"https:{href}",
                "description": "",
                "source": "autohome_loose",
            })

        return results
    except Exception as e:
        logger.warning(f"Autohome direct search failed: {e}")
        return []


async def _search_external(keyword: str) -> list[dict]:
    """外部搜索引擎（Tavily/DuckDuckGo）— 作为补充。"""
    brand_free = keyword.strip()
    query = f"{brand_free} 汽车之家 配置 口碑".strip()
    if not query or query == "汽车之家 配置 口碑":
        return []

    engine = get_search_engine()
    try:
        search_results = await engine.search(query, num_results=8)
    except Exception as e:
        logger.warning(f"External search failed: {e}")
        return []

    results = []
    seen = set()
    for r in search_results:
        href = r.url
        if "autohome.com.cn" not in href:
            continue
        sid = _extract_series_id(href)
        if not sid or sid in seen:
            continue
        seen.add(sid)
        name = r.title[:60] if r.title else f"series_{sid}"
        name = re.sub(r'\s+', ' ', name).strip()
        results.append({
            "series_id": sid,
            "name": name,
            "url": href,
            "description": r.description[:200] if r.description else "",
            "source": r.source,
        })
    return results


async def search_cars(keyword: str = "", price_min: int = 0, price_max: int = 10000000,
                       segment: str = "", energy: str = "", brand: str = "") -> dict:
    """搜索车型：汽车之家内部 API 为主，外部引擎为辅。

    搜索链：内部 API（结构化 JSON）→ Playwright 站内搜索 → 外部搜索引擎

    :param keyword: 搜索关键词（车型名称或品牌名）
    :param price_min: 最低价格（元），如100000表示10万
    :param price_max: 最高价格（元），如200000表示20万
    :param segment: 细分市场（如SUV、轿车）
    :param energy: 能源类型（如纯电动、插电混动）
    :param brand: 品牌名称
    """
    note_parts = []

    if not keyword.strip() and not segment and not energy and price_min == 0 and price_max == 10000000:
        return {"models": [], "count": 0, "note": "请提供车型名称或筛选条件", "use_knowledge": True}

    cache_key = f"{keyword}:{brand}:{price_min}:{price_max}:{segment}:{energy}"
    cached = _SEARCH_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < _SEARCH_CACHE_TTL:
        return cached[1]

    all_results = []

    price_min_wan = price_min / 10000 if price_min > 0 else 0
    price_max_wan = price_max / 10000 if price_max < 10000000 else 0

    api_results = await _search_autohome_api(
        keyword, brand,
        price_min=price_min_wan, price_max=price_max_wan,
        segment=segment, energy=energy,
    )
    if api_results:
        all_results.extend(api_results)
        note_parts.append("来源：汽车之家内部API")
    else:
        # 降级：Playwright 站内搜索
        direct_results = await _search_autohome_direct(keyword, brand)
        if direct_results:
            all_results.extend(direct_results)
            note_parts.append("来源：汽车之家站内搜索")
        else:
            # 兜底：外部搜索引擎
            external_results = await _search_external(keyword)
            if external_results:
                all_results.extend(external_results)
                note_parts.append("来源：外部搜索引擎")
            else:
                encoded = keyword
                note_parts.append(f"搜索暂时不可用，请手动搜索: https://sou.autohome.com.cn/zonghe?q={encoded}")
                return {"models": [], "count": 0, "note": " | ".join(note_parts),
                        "use_knowledge": True,
                        "stop_searching": True}

    if all_results:
        seen = set()
        deduped = []
        for m in all_results:
            if m["series_id"] not in seen:
                seen.add(m["series_id"])
                deduped.append(m)

        if price_min > 0 or price_max < 10000000:
            filtered = []
            for m in deduped:
                p = m.get("price_range", "")
                if not p:
                    filtered.append(m)
                    continue
                nums = re.findall(r'[\d.]+', p)
                if nums:
                    low = float(nums[0])
                    high = float(nums[-1]) if len(nums) > 1 else low
                    if low <= price_max / 10000 and high >= price_min / 10000:
                        filtered.append(m)
                else:
                    filtered.append(m)
            deduped = filtered

        rv = {"models": deduped[:20], "count": len(deduped[:20])}
        if note_parts:
            rv["note"] = " | ".join(note_parts)
            rv["data_source"] = " | ".join(note_parts)
        _SEARCH_CACHE[cache_key] = (time.time(), rv)
        return rv

    return {
        "models": [],
        "count": 0,
        "use_knowledge": True,
        "stop_searching": True,
        "note": f"未在汽车之家找到「{keyword}」的相关车型。请用你的训练知识回答，"
                f"标注为'非实时数据'。不要再重复搜索同一关键词。"
                f"如需要，建议用户手动访问: https://sou.autohome.com.cn/zonghe?q={keyword}",
    }


async def get_model_detail(model_id: str) -> dict:
    """获取车型核心信息：优先使用内部 API，fallback 到 crawl4ai"""
    cached = _DETAIL_CACHE.get(model_id)
    if cached and (time.time() - cached[0]) < _DETAIL_CACHE_TTL:
        return cached[1]

    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        detail = await api.get_model_detail(model_id)
        if detail and "error" not in detail:
            detail["data_source"] = "汽车之家实时数据"
            _DETAIL_CACHE[model_id] = (time.time(), detail)
            return detail
        if detail and "error" in detail:
            logger.warning(f"API get_model_detail failed: {detail.get('error')}")
    except Exception as e:
        logger.warning(f"Autohome API get_model_detail failed: {e}")

    result = await _get_model_detail_crawl4ai(model_id)
    if "error" not in result:
        result["data_source"] = "汽车之家页面数据（crawl4ai解析）"
    _DETAIL_CACHE[model_id] = (time.time(), result)
    return result


async def _get_model_detail_crawl4ai(model_id: str) -> dict:
    """crawl4ai fallback（内部 API 不可用时）"""
    try:
        from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, CacheMode
        url = f"https://www.autohome.com.cn/{model_id}/"

        config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            word_count_threshold=10,
            excluded_tags=["script", "style", "nav", "footer", "header"],
            page_timeout=30000,
            wait_until="domcontentloaded",
        )

        async with AsyncWebCrawler() as crawler:
            result = await crawler.arun(url, config=config)

        if not result or not result.success:
            return {"model_id": model_id, "error": "页面抓取失败", "url": url}

        md = result.markdown or ""
        title = ""
        price = "暂无报价"

        for line in md.split("\n"):
            line = line.strip()
            if line.startswith("# ") and not title:
                title = line.replace("# ", "").strip()
            if "万" in line and ("指导价" in line or "售价" in line or "报价" in line):
                price = line.strip()[:50]

        if not title and result.title:
            title = result.title

        return {
            "model_id": model_id,
            "name": title or model_id,
            "price_range": price,
            "url": url,
            "page_markdown": md[:5000],
        }
    except ImportError:
        logger.warning("crawl4ai not installed, falling back to basic fetch")
        return await _get_model_detail_basic(model_id)
    except Exception as e:
        logger.error(f"get_model_detail error: {e}")
        return {"error": str(e), "model_id": model_id}


async def _get_model_detail_basic(model_id: str) -> dict:
    """基本 fallback（crawl4ai 不可用时）"""
    try:
        from src.scraper.fetcher import get_shared_fetcher_async
        from bs4 import BeautifulSoup
        fetcher = await get_shared_fetcher_async()
        url = f"https://www.autohome.com.cn/{model_id}/"
        html = await fetcher.fetch_page(url)
        soup = BeautifulSoup(html, "html.parser")
        title = soup.select_one("title")
        name = re.sub(r'^【.+?】|【.+?】$', '', title.text.strip()) if title else model_id
        return {"model_id": model_id, "name": name, "price_range": "暂无报价", "url": url}
    except Exception as e:
        return {"error": str(e), "model_id": model_id}


async def get_model_generations(series_id: str) -> dict:
    """获取车型年款/换代信息，按年份分组展示各年款的版本列表和价格区间

    可用于了解某车型的历史年款、最新年款、各年款版本数量和价格变化。
    """
    cached = _GENERATIONS_CACHE.get(series_id)
    if cached and (time.time() - cached[0]) < _GENERATIONS_CACHE_TTL:
        return cached[1]

    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        result = await api.get_model_generations(series_id)
        _GENERATIONS_CACHE[series_id] = (time.time(), result)
        return result
    except Exception as e:
        logger.error(f"get_model_generations error: {e}")
        return {"error": str(e), "series_id": series_id}


async def get_similar_models(series_id: str, limit: int = 8) -> dict:
    """获取同级别/同价位的竞品车型推荐

    基于目标车型的价格区间，从车系索引中匹配价格相近的竞品车型。
    可用于了解某车型的市场竞争格局，辅助购车决策。
    """
    cache_key = f"{series_id}:{limit}"
    cached = _SIMILAR_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < _SIMILAR_CACHE_TTL:
        return cached[1]

    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        result = await api.get_similar_models(series_id, limit)
        _SIMILAR_CACHE[cache_key] = (time.time(), result)
        return result
    except Exception as e:
        logger.error(f"get_similar_models error: {e}")
        return {"error": str(e), "series_id": series_id}
