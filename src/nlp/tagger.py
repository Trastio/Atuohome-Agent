import asyncio
import logging
from src.nlp.llm_client import LLMClient
from src.models.orm import OwnerReview, ReviewTag

logger = logging.getLogger(__name__)


class ReviewTagger:
    def __init__(self, llm_client: LLMClient, interval: float = 1.5, max_retries: int = 2):
        self.llm = llm_client
        self.interval = interval
        self.max_retries = max_retries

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

    async def tag_batch(self, session) -> int:
        pending = self.get_pending_reviews(session)
        total = 0
        for review in pending:
            await asyncio.sleep(self.interval)
            tags = await self.tag_one(
                review.review_id, review.owner_id or "匿名车主",
                review.model_full_name, review.model_id,
                review.best_review_text, review.worst_review_text,
            )
            for t in tags:
                session.add(ReviewTag(**t))
            session.commit()
            total += len(tags)
            logger.info(f"Tagged {review.review_id}: {len(tags)} tags")
        return total
