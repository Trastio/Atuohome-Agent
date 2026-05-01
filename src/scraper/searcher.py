import re
import logging
from bs4 import BeautifulSoup
from src.scraper.fetcher import ReviewFetcher

logger = logging.getLogger(__name__)


class ModelSearcher:
    SEARCH_URL = "https://k.autohome.com.cn/ajax/search"

    def __init__(self, fetcher: ReviewFetcher):
        self.fetcher = fetcher

    async def search(self, keyword: str) -> list[dict]:
        url = f"{self.SEARCH_URL}?keyword={keyword}"
        html = await self.fetcher.fetch_page(url)
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for item in soup.select("a.search-result-item"):
            href = item.get("href", "")
            name_el = item.select_one("span.car-name")
            series_id = ""
            match = re.search(r'/(\d+)/', href)
            if match:
                series_id = match.group(1)
            results.append({
                "series_id": series_id,
                "name": name_el.text.strip() if name_el else item.text.strip(),
            })
        return results
