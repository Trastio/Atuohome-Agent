"""资讯搜索与经销商报价工具"""
import logging

logger = logging.getLogger(__name__)


async def search_news(keyword: str, model_id: str | None = None) -> dict:
    """搜索汽车资讯/评测文章

    优先使用汽车之家资讯API（需要model_id），降级到搜索引擎。
    :param keyword: 搜索关键词
    :param model_id: 汽车之家车系ID（series_id），传入后优先使用更准确的内部API
    """
    if model_id:
        try:
            from src.api.autohome_api import get_autohome_api
            api = await get_autohome_api()
            result = await api.search_news(model_id, keyword=keyword)
            if result.get("articles"):
                article_count = len(result.get("articles", []))
                result["data_source"] = f"汽车之家资讯API（{article_count}条结果）"
                return result
        except Exception as e:
            logger.warning(f"API search_news failed, falling back: {e}")

    try:
        from src.search.engine import get_search_engine
        engine = get_search_engine()
        results = await engine.search(f"{keyword} 汽车 资讯", num_results=10)
        articles = []
        for r in results:
            if r.title and len(r.title) > 4:
                articles.append({
                    "title": r.title,
                    "url": r.url,
                    "date": "",
                    "summary": r.description[:200] if r.description else "",
                })
        if articles:
            return {
                "articles": articles,
                "keyword": keyword,
                "count": len(articles),
                "data_source": f"DuckDuckGo搜索引擎（{len(articles)}条结果）",
            }
    except Exception as e:
        logger.warning(f"Search engine fallback failed: {e}")

    return {"error": "资讯搜索暂不可用", "articles": [], "keyword": keyword, "count": 0,
            "data_source": "暂无数据源"}


async def get_dealer_price(model_id: str, city: str = "") -> dict:
    """查询经销商报价（指导价 vs 经销商参考价）

    优先使用汽车之家内部 API 获取结构化价格数据
    """
    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        specs = await api.get_series_specs(model_id)
        if specs:
            priced = [s for s in specs if s.get("price")]
            if priced:
                prices = []
                for s in priced:
                    price_str = s.get("price", "")
                    import re
                    nums = re.findall(r'[\d.]+', price_str)
                    if nums:
                        prices.append({
                            "spec_id": s.get("spec_id", ""),
                            "name": s.get("name", ""),
                            "guide_price": price_str,
                        })

                if prices:
                    return {
                        "model_id": model_id,
                        "city": city or "全国",
                        "price_list": prices[:20],
                        "price_count": len(prices),
                        "data_source": f"汽车之家内部API（{len(prices)}个版本报价）",
                        "note": "指导价来自汽车之家内部API，具体优惠以经销商实际报价为准",
                    }
    except Exception as e:
        logger.warning(f"API get_dealer_price failed, falling back: {e}")

    try:
        from src.scraper.fetcher import get_shared_fetcher_async
        fetcher = await get_shared_fetcher_async()
        url = f"https://www.autohome.com.cn/{model_id}/price.html"
        html = await fetcher.fetch_page(url)

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        guide_price_el = soup.select_one("span.guide-price, div.factory-price")
        dealer_price_el = soup.select_one("span.dealer-price, div.discount-price")

        return {
            "model_id": model_id,
            "guide_price": guide_price_el.text.strip() if guide_price_el else "暂无",
            "dealer_reference_price": dealer_price_el.text.strip() if dealer_price_el else "暂无",
            "city": city or "全国",
            "data_source": "汽车之家经销商报价页面",
            "note": "具体优惠以经销商实际报价为准",
        }
    except Exception as e:
        logger.error(f"get_dealer_price error: {e}")
        return {"error": str(e), "model_id": model_id, "data_source": "暂无数据源"}
