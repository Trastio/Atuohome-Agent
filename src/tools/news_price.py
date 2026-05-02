"""资讯搜索与经销商报价工具"""
import logging

logger = logging.getLogger(__name__)


async def search_news(keyword: str, model_id: str | None = None) -> dict:
    """搜索汽车之家资讯/评测文章"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/search?q={keyword}&t=news"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        articles = []
        for item in soup.select("li.article-item, div.search-result-item, div.news-item")[:10]:
            link_el = item.select_one("a")
            title_el = item.select_one("h3, a.title, span.title")
            date_el = item.select_one("span.time, span.date")
            articles.append({
                "title": (title_el.text.strip() if title_el else link_el.text.strip()) if link_el else "",
                "url": link_el.get("href", "") if link_el else "",
                "date": date_el.text.strip() if date_el else "",
            })

        return {"articles": articles, "keyword": keyword, "count": len(articles)}
    except Exception as e:
        logger.error(f"search_news error: {e}")
        return {"error": str(e), "articles": [], "keyword": keyword}


async def get_dealer_price(model_id: str, city: str = "") -> dict:
    """查询经销商报价（指导价 vs 经销商参考价）"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{model_id}/price.html"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        guide_price_el = soup.select_one("span.guide-price, div.factory-price")
        dealer_price_el = soup.select_one("span.dealer-price, div.discount-price")

        return {
            "model_id": model_id,
            "guide_price": guide_price_el.text.strip() if guide_price_el else "暂无",
            "dealer_reference_price": dealer_price_el.text.strip() if dealer_price_el else "暂无",
            "city": city or "全国",
            "note": "具体优惠以经销商实际报价为准",
        }
    except Exception as e:
        logger.error(f"get_dealer_price error: {e}")
        return {"error": str(e), "model_id": model_id}
