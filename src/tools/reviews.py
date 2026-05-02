"""口碑工具：封装已有采集、分析、搜索能力"""
import logging
import re

logger = logging.getLogger(__name__)


async def fetch_reviews(series_id: str, max_pages: int | None = None) -> dict:
    """触发某车型口碑采集。series_id 为汽车之家车系 ID"""
    try:
        from src.scraper.fetcher import get_shared_fetcher
        from src.scraper.collector import ReviewCollector

        fetcher = get_shared_fetcher()
        collector = ReviewCollector(fetcher)
        saved = await collector.collect(series_id, max_pages)
        return {"saved": saved, "series_id": series_id, "status": "completed"}
    except Exception as e:
        logger.error(f"fetch_reviews error: {e}")
        return {"error": str(e), "series_id": series_id, "saved": 0}


async def get_review_analysis(model_id: str, top_n: int = 10) -> dict:
    """获取车型口碑分析结果：买点 Top-N、槽点 Top-N"""
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import func

        with session_scope() as session:
            cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()

            pros = (
                session.query(ReviewTag.tag_name, func.count().label("cnt"),
                              func.avg(ReviewTag.confidence).label("avg_conf"))
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
                .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(top_n).all()
            )
            cons = (
                session.query(ReviewTag.tag_name, func.count().label("cnt"),
                              func.avg(ReviewTag.confidence).label("avg_conf"))
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
                .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(top_n).all()
            )
            name_row = session.query(OwnerReview.model_full_name).filter(
                OwnerReview.model_id == model_id).first()

        return {
            "model_id": model_id,
            "model_name": name_row[0] if name_row else model_id,
            "review_count": cnt,
            "insufficient_data": cnt < 5,
            "top_pros": [{"tag": p[0], "count": p[1], "avg_confidence": round(p[2] or 0, 3)} for p in pros],
            "top_cons": [{"tag": c[0], "count": c[1], "avg_confidence": round(c[2] or 0, 3)} for c in cons],
        }
    except Exception as e:
        logger.error(f"get_review_analysis error: {e}")
        return {"error": str(e), "model_id": model_id}


async def search_reviews(model_id: str, keyword: str) -> dict:
    """在已采集口碑中搜索关键词，使用 jieba 分词 + LIKE 组合匹配返回相关原文片段"""
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview
        import jieba

        tokens = list(jieba.cut(keyword))

        with session_scope() as session:
            reviews = session.query(OwnerReview).filter(
                OwnerReview.model_id == model_id,
                (OwnerReview.best_review_text.contains(keyword)) |
                (OwnerReview.worst_review_text.contains(keyword))
            ).limit(20).all()

            existing_ids = {r.review_id for r in reviews}

            # Also search by jieba tokens
            if len(tokens) > 1:
                for token in tokens:
                    if len(token) < 2:
                        continue
                    extra = session.query(OwnerReview).filter(
                        OwnerReview.model_id == model_id,
                        ~OwnerReview.review_id.in_(existing_ids),
                        (OwnerReview.best_review_text.contains(token)) |
                        (OwnerReview.worst_review_text.contains(token))
                    ).limit(10).all()
                    for r in extra:
                        if r.review_id not in existing_ids:
                            existing_ids.add(r.review_id)
                            reviews.append(r)

            # Extract snippets within session
            results = []
            seen = set()
            for r in reviews:
                if r.review_id in seen:
                    continue
                seen.add(r.review_id)
                snippet = ""
                for field in [r.best_review_text, r.worst_review_text]:
                    text = field or ""
                    for kw in [keyword] + [t for t in tokens if len(t) >= 2]:
                        if kw in text:
                            idx = text.index(kw)
                            start = max(0, idx - 20)
                            end = min(len(text), idx + len(kw) + 30)
                            snippet = "..." + text[start:end] + "..."
                            break
                    if snippet:
                        break

                results.append({
                    "owner_id": r.owner_id or "匿名车主",
                    "model_full_name": r.model_full_name,
                    "snippet": snippet or (r.best_review_text or r.worst_review_text)[:80] + "...",
                })

        return {"results": results[:30], "keyword": keyword, "model_id": model_id, "count": len(results[:30])}
    except Exception as e:
        logger.error(f"search_reviews error: {e}")
        return {"error": str(e), "keyword": keyword}
