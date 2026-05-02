import asyncio
import logging
from src.nlp.llm_client import LLMClient
from src.models.orm import OwnerReview, ReviewTag

logger = logging.getLogger(__name__)

DEFAULT_CONCURRENCY = 3


class ReviewTagger:
    def __init__(self, llm_client: LLMClient, interval: float = 1.5, max_retries: int = 2,
                 concurrency: int = DEFAULT_CONCURRENCY):
        self.llm = llm_client
        self.interval = interval
        self.max_retries = max_retries
        self.concurrency = concurrency
        self._semaphore = asyncio.Semaphore(concurrency)

    def get_pending_reviews(self, session):
        tagged_ids = session.query(ReviewTag.review_id).distinct().subquery()
        pending = session.query(OwnerReview).filter(
            ~OwnerReview.review_id.in_(session.query(tagged_ids.c.review_id))
        ).all()
        return pending

    async def tag_one(self, review_id: str, owner_id: str, model_full_name: str,
                      model_id: str, best_review: str, worst_review: str) -> list[dict]:
        for attempt in range(self.max_retries):
            result = await self.llm.analyze(best_review, worst_review)
            tags = []
            for p in result.get("pros", []):
                tags.append({
                    "review_id": review_id, "owner_id": owner_id,
                    "model_full_name": model_full_name, "model_id": model_id,
                    "tag_name": p["tag"], "sentiment": "pro",
                    "source_text": p.get("source", ""),
                    "confidence": p.get("confidence", 0.0),
                })
            for c in result.get("cons", []):
                tags.append({
                    "review_id": review_id, "owner_id": owner_id,
                    "model_full_name": model_full_name, "model_id": model_id,
                    "tag_name": c["tag"], "sentiment": "con",
                    "source_text": c.get("source", ""),
                    "confidence": c.get("confidence", 0.0),
                })
            if tags:
                return tags
            logger.warning(f"No tags for {review_id}, attempt {attempt + 1}")
            if attempt < self.max_retries - 1:
                await asyncio.sleep(1)
        return []

    async def _tag_one_and_save(self, review) -> int:
        """Tag a single review and save to DB, with concurrency control."""
        async with self._semaphore:
            await asyncio.sleep(self.interval)
            tags = await self.tag_one(
                review.review_id, review.owner_id or "匿名车主",
                review.model_full_name, review.model_id,
                review.best_review_text, review.worst_review_text,
            )
            from src.storage.db import session_scope
            with session_scope() as session:
                for t in tags:
                    session.add(ReviewTag(**t))
            logger.info(f"Tagged {review.review_id}: {len(tags)} tags")
            return len(tags)

    async def tag_batch(self) -> int:
        """批量标注所有待处理口碑。分页加载+并发控制，每 review 独立 commit。"""
        from src.storage.db import session_scope
        PAGE_SIZE = 100

        total = 0
        offset = 0
        while True:
            with session_scope() as session:
                tagged_ids = session.query(ReviewTag.review_id).distinct().subquery()
                page = session.query(OwnerReview).filter(
                    ~OwnerReview.review_id.in_(session.query(tagged_ids.c.review_id))
                ).offset(offset).limit(PAGE_SIZE).all()
            if not page:
                break

            tasks = [self._tag_one_and_save(review) for review in page]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, int):
                    total += r
                elif isinstance(r, Exception):
                    logger.error(f"Tag batch error: {r}")
            offset += PAGE_SIZE

        return total
