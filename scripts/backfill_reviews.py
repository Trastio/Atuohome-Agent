"""回补旧数据：对缺少 spec_id/score 等字段的记录重新从 API 采集补全。
同时删除空文本记录。

用法: python scripts/backfill_reviews.py [--dry-run]
"""
import asyncio
import json
import sqlite3
import random
import sys

DB_PATH = "data/autohome.db"


async def backfill(dry_run: bool = False):
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    log = logging.getLogger("backfill")

    # 1. Delete empty-text records
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        DELETE FROM review_tags WHERE review_id IN (
            SELECT review_id FROM owner_reviews
            WHERE (best_review_text IS NULL OR best_review_text = '')
              AND (worst_review_text IS NULL OR worst_review_text = '')
        )
    """)
    deleted_tags = c.rowcount
    c.execute("""
        DELETE FROM owner_reviews
        WHERE (best_review_text IS NULL OR best_review_text = '')
          AND (worst_review_text IS NULL OR worst_review_text = '')
    """)
    deleted_reviews = c.rowcount
    conn.commit()
    log.info(f"Deleted {deleted_reviews} empty-text reviews and {deleted_tags} tags")

    if dry_run:
        log.info("Dry run, skipping API backfill")
        conn.close()
        return

    # 2. Find models needing backfill
    c.execute("""
        SELECT model_id, COUNT(*) as total,
               SUM(CASE WHEN spec_id IS NOT NULL THEN 1 ELSE 0 END) as has_spec
        FROM owner_reviews
        GROUP BY model_id
        HAVING SUM(CASE WHEN spec_id IS NULL THEN 1 ELSE 0 END) > 0
        ORDER BY total DESC
    """)
    models = c.fetchall()

    # 3. Init API
    sys.path.insert(0, ".")
    from dotenv import load_dotenv
    load_dotenv(override=True)
    from src.api.autohome_api import AutohomeAPI
    api = AutohomeAPI()
    series_index = await api.build_series_index()

    total_updated = 0

    for model_id, total, has_spec in models:
        series_info = series_index.get(model_id, {})
        series_name = series_info.get("name", model_id)
        missing = total - has_spec
        log.info(f"Processing {series_name} ({model_id}): {missing} need backfill")

        c.execute("SELECT review_id FROM owner_reviews WHERE model_id = ? AND spec_id IS NULL", (model_id,))
        existing_ids = {row[0] for row in c.fetchall()}
        if not existing_ids:
            continue

        updated = 0
        page = 1
        consecutive_empty = 0

        while consecutive_empty < 3 and existing_ids:
            await asyncio.sleep(random.uniform(0.3, 0.8))
            result = await api.fetch_koubei_page(model_id, page_index=page, page_size=20)
            if not result or not result.get("list"):
                consecutive_empty += 1
                page += 1
                continue

            consecutive_empty = 0
            pagecount = result.get("pagecount", 1)

            for item in result["list"]:
                parsed = api.parse_koubei_item(item, series_name)
                rid = parsed["review_id"]
                if rid not in existing_ids:
                    continue

                dimensions = json.dumps(parsed.get("dimensions"), ensure_ascii=False) if parsed.get("dimensions") else None
                use_purposes = json.dumps(parsed.get("use_purposes"), ensure_ascii=False) if parsed.get("use_purposes") else None
                dim_reviews = json.dumps(parsed.get("dimension_reviews"), ensure_ascii=False) if parsed.get("dimension_reviews") else None
                raw_json = json.dumps(parsed, ensure_ascii=False)

                c.execute("""
                    UPDATE owner_reviews SET
                        spec_id = ?, spec_name = ?, score = ?, dimensions = ?,
                        buy_price = ?, fuel_consumption = ?, mileage = ?, city = ?,
                        use_purposes = ?, dimension_reviews = ?, raw_json = ?
                    WHERE review_id = ?
                """, (
                    parsed.get("spec_id"), parsed.get("spec_name"), parsed.get("score"),
                    dimensions, parsed.get("buy_price"), parsed.get("fuel_consumption"),
                    parsed.get("mileage"), parsed.get("city"), use_purposes, dim_reviews,
                    raw_json, rid
                ))
                if c.rowcount > 0:
                    updated += 1
                    existing_ids.discard(rid)

            conn.commit()
            if page >= pagecount:
                break
            page += 1

        log.info(f"  {series_name}: updated {updated}, {len(existing_ids)} still missing")
        total_updated += updated

    # 4. Stats
    c.execute("SELECT COUNT(*) FROM owner_reviews")
    total_reviews = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM owner_reviews WHERE spec_id IS NOT NULL")
    has_spec = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM owner_reviews WHERE score IS NOT NULL")
    has_score = c.fetchone()[0]

    conn.close()
    await api.close()

    log.info(f"=== Backfill Complete ===")
    log.info(f"Updated: {total_updated} reviews")
    log.info(f"Total: {total_reviews}, spec_id: {has_spec} ({has_spec/total_reviews*100:.1f}%), score: {has_score} ({has_score/total_reviews*100:.1f}%)")


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    asyncio.run(backfill(dry_run=dry_run))
