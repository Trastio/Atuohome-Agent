"""回填脚本：对数据库中已有口碑使用 LLM 增量提取标签

用法：
  uv run python scripts/backfill_tags.py              # 回填所有车型（增量，跳过已有标签）
  uv run python scripts/backfill_tags.py 7538         # 只回填指定 series_id
  uv run python scripts/backfill_tags.py 7538 --force  # 强制重新提取（清除旧标签后重新提取全部）
"""
import asyncio
import argparse
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


async def backfill_model(model_id: str, force: bool = False):
    """对单个车型的口碑用 LLM 提取标签

    force=False（默认）: 增量模式，只提取无标签的口碑
    force=True: 强制模式，先清除旧标签，再重新提取全部口碑
    """
    from src.storage.db import session_scope
    from src.models.orm import OwnerReview, ReviewTag
    from src.nlp.tagger import get_tagger

    with session_scope() as session:
        reviews = session.query(OwnerReview).filter(
            OwnerReview.model_id == model_id
        ).all()

        if not reviews:
            logger.info(f"车型 {model_id} 无口碑数据，跳过")
            return 0

    logger.info(f"车型 {model_id}: {len(reviews)} 条口碑")

    review_dicts = [
        {
            "review_id": r.review_id,
            "best_review_text": r.best_review_text or "",
            "worst_review_text": r.worst_review_text or "",
            "owner_id": r.owner_id or "",
            "model_full_name": r.model_full_name or "",
        }
        for r in reviews
        if (r.best_review_text or "").strip() or (r.worst_review_text or "").strip()
    ]

    if not review_dicts:
        logger.info(f"车型 {model_id}: 无有效文本，跳过")
        return 0

    if force:
        with session_scope() as session:
            deleted = session.query(ReviewTag).filter(
                ReviewTag.model_id == model_id
            ).delete()
            logger.info(f"车型 {model_id}: 强制模式，清除 {deleted} 个旧标签")
        to_process = review_dicts
    else:
        with session_scope() as session:
            rows = session.query(ReviewTag.review_id).filter(
                ReviewTag.model_id == model_id
            ).distinct().all()
            existing_ids = {r[0] for r in rows}

        to_process = [rd for rd in review_dicts if rd["review_id"] not in existing_ids]

    if not to_process:
        logger.info(f"车型 {model_id}: 所有口碑已有标签，跳过（使用 --force 强制重新提取）")
        return 0

    mode = "强制重新提取" if force else "增量补充"
    logger.info(f"车型 {model_id}: {mode}, 处理 {len(to_process)}/{len(review_dicts)} 条")

    tagger_instance = await get_tagger()
    llm_results = await tagger_instance.batch_extract(to_process, concurrency=10)

    saved = 0
    with session_scope() as session:
        for rid, tags in llm_results.items():
            if not tags:
                continue
            session.query(ReviewTag).filter(
                ReviewTag.review_id == rid
            ).delete()
            review_info = next((r for r in to_process if r["review_id"] == rid), {})
            for tag in tags:
                session.add(ReviewTag(
                    review_id=rid,
                    owner_id=review_info.get("owner_id", ""),
                    model_full_name=review_info.get("model_full_name", ""),
                    model_id=model_id,
                    tag_name=tag["tag_name"],
                    sentiment=tag["sentiment"],
                    source_text=tag.get("source_text", ""),
                    confidence=tag.get("confidence", 0.8),
                ))
            saved += 1

    logger.info(f"车型 {model_id}: LLM 提取完成，{saved} 条口碑补充了标签")
    return saved


async def main():
    parser = argparse.ArgumentParser(description="LLM 标签回填")
    parser.add_argument("model_id", nargs="?", help="指定车型 series_id，不填则回填所有")
    parser.add_argument("--force", action="store_true", help="强制重新提取（清除旧标签）")
    args = parser.parse_args()

    from src.nlp.tagger import close_tagger

    from src.storage.db import init_db, _engine
    if _engine is None:
        init_db()

    try:
        if args.model_id:
            await backfill_model(args.model_id, force=args.force)
        else:
            from src.storage.db import session_scope
            from src.models.orm import OwnerReview

            with session_scope() as session:
                model_ids = [r[0] for r in session.query(OwnerReview.model_id).distinct().all()]

            logger.info(f"发现 {len(model_ids)} 个车型，开始逐个回填")
            total = 0
            for mid in model_ids:
                saved = await backfill_model(mid, force=args.force)
                total += saved
            logger.info(f"全部回填完成，共补充 {total} 条口碑的标签")
    finally:
        await close_tagger()


if __name__ == "__main__":
    asyncio.run(main())
