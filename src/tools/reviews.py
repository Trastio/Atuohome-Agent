"""口碑工具：封装已有采集、分析、搜索能力"""
import logging

logger = logging.getLogger(__name__)


async def fetch_reviews(series_id: str, max_pages: int | None = None) -> dict:
    """触发某车型口碑采集。series_id 为汽车之家车系 ID"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        from src.scraper.collector import ReviewCollector

        fetcher = ReviewFetcher(headless=True)
        collector = ReviewCollector(fetcher)
        saved = await collector.collect(series_id, max_pages)
        await fetcher.close()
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
                session.query(ReviewTag.tag_name, func.count().label("cnt"))
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
                .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(top_n).all()
            )
            cons = (
                session.query(ReviewTag.tag_name, func.count().label("cnt"))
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
            "top_pros": [{"tag": p[0], "count": p[1]} for p in pros],
            "top_cons": [{"tag": c[0], "count": c[1]} for c in cons],
        }
    except Exception as e:
        logger.error(f"get_review_analysis error: {e}")
        return {"error": str(e), "model_id": model_id}


async def search_reviews(model_id: str, keyword: str) -> dict:
    """在已采集口碑中搜索关键词，返回相关原文片段"""
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview

        with session_scope() as session:
            reviews = session.query(OwnerReview).filter(
                OwnerReview.model_id == model_id,
                (OwnerReview.best_review_text.contains(keyword)) |
                (OwnerReview.worst_review_text.contains(keyword))
            ).limit(20).all()

        results = []
        for r in reviews:
            snippet = ""
            if keyword in (r.best_review_text or ""):
                idx = r.best_review_text.index(keyword)
                start = max(0, idx - 20)
                end = min(len(r.best_review_text), idx + len(keyword) + 30)
                snippet = "..." + r.best_review_text[start:end] + "..."
            elif keyword in (r.worst_review_text or ""):
                idx = r.worst_review_text.index(keyword)
                start = max(0, idx - 20)
                end = min(len(r.worst_review_text), idx + len(keyword) + 30)
                snippet = "..." + r.worst_review_text[start:end] + "..."

            results.append({
                "owner_id": r.owner_id or "匿名车主",
                "model_full_name": r.model_full_name,
                "snippet": snippet,
            })

        return {"results": results, "keyword": keyword, "model_id": model_id, "count": len(results)}
    except Exception as e:
        logger.error(f"search_reviews error: {e}")
        return {"error": str(e), "keyword": keyword}
