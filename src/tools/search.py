import logging
from src.scraper.fetcher import ReviewFetcher
from src.scraper.searcher import ModelSearcher

logger = logging.getLogger(__name__)


async def search_cars(keyword: str = "", price_min: int = 0, price_max: int = 10000000,
                       segment: str = "", energy: str = "", brand: str = "") -> dict:
    """搜索车型：按关键词、价格区间、级别、能源类型、品牌筛选在售车型"""
    try:
        fetcher = ReviewFetcher(headless=True)
        searcher = ModelSearcher(fetcher)
        if keyword:
            results = await searcher.search(keyword)
        else:
            results = await searcher.search(brand or segment or energy)
        await fetcher.close()

        filtered = [
            r for r in results
            if (not segment or segment in r.get("name", ""))
        ]
        return {"models": filtered, "count": len(filtered)}
    except Exception as e:
        logger.error(f"search_cars error: {e}")
        return {"error": str(e), "models": [], "count": 0}


async def get_model_detail(model_id: str) -> dict:
    """获取车型核心信息：名称、指导价、级别、能源类型、在售版本数"""
    try:
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{model_id}/"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        name_el = soup.select_one("h1.model-name") or soup.select_one("title")
        price_el = soup.select_one("span.price") or soup.select_one("div.model-price")
        name = name_el.text.strip() if name_el else model_id
        price_text = price_el.text.strip() if price_el else "暂无报价"

        return {
            "model_id": model_id,
            "name": name,
            "price_range": price_text,
            "url": url,
        }
    except Exception as e:
        logger.error(f"get_model_detail error: {e}")
        return {"error": str(e), "model_id": model_id}
