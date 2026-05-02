import asyncio
import re
import logging
from src.scraper.fetcher import ReviewFetcher
from src.scraper.parser import ReviewParser
from src.scraper.searcher import ModelSearcher
from src.storage.db import session_scope
from src.models.orm import OwnerReview
from sqlalchemy.dialects.sqlite import insert

logger = logging.getLogger(__name__)


class ReviewCollector:
    def __init__(self, fetcher: ReviewFetcher):
        self.fetcher = fetcher
        self.parser = ReviewParser()
        self.searcher = ModelSearcher(fetcher)

    async def resolve_target(self, input_str: str) -> dict:
        url_match = re.search(r'k\.autohome\.com\.cn/(\d+)/', input_str)
        if url_match:
            return {"series_id": url_match.group(1), "method": "url"}
        results = await self.searcher.search(input_str)
        if results:
            return {"series_id": results[0]["series_id"], "method": "search", "results": results}
        raise ValueError(f"未找到匹配车型: {input_str}")

    async def collect(self, series_id: str, max_pages: int | None = None) -> int:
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
            logger.info(f"Page {page}/{actual_pages}: {len(page_reviews)} reviews, total: {saved}")

        return saved

    def _save_reviews(self, reviews: list[dict], model_id: str) -> int:
        with session_scope() as session:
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
        return count
