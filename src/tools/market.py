"""市场研究工具：销量、趋势、竞品矩阵、导出、周期调度"""
import asyncio
import json
import csv
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

EXPORT_DIR = Path("data/exports")


async def get_sales_data(model_id: str, months: int = 6) -> dict:
    """获取车型月度销量数据和同级排名"""
    try:
        from src.scraper.fetcher import get_shared_fetcher
        fetcher = get_shared_fetcher()
        url = f"https://xl.16888.com/{model_id}/"
        html = await fetcher.fetch_page(url)

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        sales = []
        for row in soup.select("tr.sales-row, tr.data-row")[:months]:
            cells = row.select("td")
            if len(cells) >= 2:
                sales.append({
                    "month": cells[0].text.strip() if cells else "",
                    "volume": cells[1].text.strip() if len(cells) > 1 else "",
                })

        return {"model_id": model_id, "sales": sales, "count": len(sales),
                "source": "第三方销量数据，仅供参考",
                "status": "partial" if sales else "unavailable"}
    except Exception as e:
        logger.error(f"get_sales_data error: {e}")
        return {"error": str(e), "model_id": model_id, "sales": [], "status": "unavailable",
                "note": "销量数据源当前不可用，可能是第三方网站结构变更。此功能依赖外部数据，返回结果可能不完整。"}


async def get_review_trends(model_id: str, period: str = "6m") -> dict:
    """口碑数量/情感/标签的时间变化趋势（基于已有数据库）"""
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import func, extract

        with session_scope() as session:
            reviews = (
                session.query(
                    func.strftime("%Y-%m", OwnerReview.fetched_at).label("month"),
                    func.count().label("cnt")
                )
                .filter(OwnerReview.model_id == model_id)
                .group_by("month").order_by("month").all()
            )

            pros_trend = (
                session.query(
                    func.strftime("%Y-%m", OwnerReview.fetched_at).label("month"),
                    func.count().label("cnt")
                )
                .join(OwnerReview, ReviewTag.review_id == OwnerReview.review_id)
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
                .group_by("month").order_by("month").all()
            )

        return {
            "model_id": model_id,
            "review_volume_by_month": [{"month": r[0], "count": r[1]} for r in reviews],
            "positive_tag_trend": [{"month": p[0], "count": p[1]} for p in pros_trend],
            "note": "趋势数据基于已采集口碑的时间戳",
        }
    except Exception as e:
        logger.error(f"get_review_trends error: {e}")
        return {"error": str(e), "model_id": model_id}


async def get_competitive_matrix(segment: str = "") -> dict:
    """细分市场全车型对比矩阵"""
    try:
        from src.tools.search import search_cars
        from src.tools.reviews import get_review_analysis
        search_result = await search_cars(keyword=segment)
        models = search_result.get("models", [])

        async def _analyze_one(m):
            mid = m.get("series_id", "")
            if not mid:
                return None
            analysis = await get_review_analysis(mid)
            pros = [p["tag"] for p in analysis.get("top_pros", [])[:3]]
            cons = [c["tag"] for c in analysis.get("top_cons", [])[:3]]
            return {
                "model_name": m.get("name", mid),
                "model_id": mid,
                "review_count": analysis.get("review_count", 0),
                "top_pros": pros,
                "top_cons": cons,
            }

        results = await asyncio.gather(*[_analyze_one(m) for m in models])
        matrix = [r for r in results if r is not None]

        return {"segment": segment, "models": matrix, "count": len(matrix)}
    except Exception as e:
        logger.error(f"get_competitive_matrix error: {e}")
        return {"error": str(e), "segment": segment}


def _sanitize_csv_row(row: dict, headers: list) -> dict:
    """Prevent CSV formula injection by prefixing dangerous chars with single quote."""
    dangerous_prefixes = ("=", "+", "-", "@")
    result = {}
    for h in headers:
        val = row.get(h, "")
        if isinstance(val, str) and val.startswith(dangerous_prefixes):
            val = "'" + val
        result[h] = val
    return result


async def export_data(data: dict, format: str = "json") -> dict:
    """导出结构化数据为 JSON/CSV/Excel"""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    import time
    ts = int(time.time())

    if format == "csv":
        path = EXPORT_DIR / f"export_{ts}.csv"
        rows = data.get("rows", [])
        headers = data.get("headers", [])
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows([_sanitize_csv_row(r, headers) for r in rows])
    elif format == "xlsx":
        try:
            import openpyxl
            path = EXPORT_DIR / f"export_{ts}.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            rows = data.get("rows", [])
            headers = data.get("headers", [])
            if headers:
                ws.append(headers)
            for row in rows:
                ws.append([row.get(h, "") for h in headers] if headers else list(row.values()))
            wb.save(str(path))
        except ImportError:
            return {"error": "openpyxl 未安装，请安装后重试: pip install openpyxl"}
    else:
        path = EXPORT_DIR / f"export_{ts}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    return {"format": format, "path": str(path), "download_url": f"/tasks/download/{path.name}"}


_scheduled_tasks: dict[str, dict] = {}


async def schedule_task(task_type: str = "", model_id: str = "", frequency: str = "weekly",
                         action: str = "create", task_id: str = "") -> dict:
    """创建/查询/暂停/删除周期性任务

    注意：当前为存根实现，任务仅记录在内存中，服务器重启后丢失，暂未实现真正的后台定时执行。
    """
    if action == "create":
        tid = f"sched_{len(_scheduled_tasks):04d}"
        _scheduled_tasks[tid] = {
            "task_id": tid, "type": task_type, "model_id": model_id,
            "frequency": frequency, "status": "active",
        }
        return {
            "task_id": tid, "status": "active",
            "message": f"已创建{frequency}采集任务（注意：后台调度暂未实现，任务仅记录在内存中）",
            "note": "周期性任务功能开发中，当前仅记录任务配置，重启后丢失。",
        }
    elif action == "list":
        return {"tasks": list(_scheduled_tasks.values())}
    elif action == "pause":
        if task_id and task_id in _scheduled_tasks:
            _scheduled_tasks[task_id]["status"] = "paused"
            return {"status": "paused", "task_id": task_id}
        return {"error": "请提供有效的 task_id"}
    elif action == "delete":
        if task_id and task_id in _scheduled_tasks:
            _scheduled_tasks.pop(task_id, None)
            return {"status": "deleted", "task_id": task_id}
        return {"error": "请提供有效的 task_id"}
    return {"error": "未知操作，支持: create/list/pause/delete"}
