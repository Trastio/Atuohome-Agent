"""口碑工具：封装已有采集、分析、搜索能力"""
import asyncio
import logging
import time

logger = logging.getLogger(__name__)

_background_tasks: dict[str, asyncio.Task] = {}
_task_status: dict[str, dict] = {}

COLLECT_TIMEOUT = 600
TAG_EXTRACT_TIMEOUT = 900

_series_name_cache: dict[str, str] = {}


async def _get_series_display_name(series_id: str) -> str:
    """从车系索引获取车系名称（如'银河E5'），带缓存"""
    if series_id in _series_name_cache:
        return _series_name_cache[series_id]
    try:
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        index = await api.build_series_index()
        info = index.get(series_id)
        name = info.get("name", "") if info else ""
        _series_name_cache[series_id] = name
        return name
    except Exception as e:
        logger.warning(f"获取车系名称失败: {e}")
        return ""


def _fix_model_full_name(series_id: str, correct_name: str):
    """修复数据库中 model_full_name 缺少车系名的口碑和标签"""
    if not correct_name:
        return
    from src.storage.db import session_scope
    from src.models.orm import OwnerReview, ReviewTag

    with session_scope() as session:
        bad_reviews = session.query(OwnerReview).filter(
            OwnerReview.model_id == series_id,
            ~OwnerReview.model_full_name.startswith(correct_name),
        ).all()
        if bad_reviews:
            for r in bad_reviews:
                old_name = r.model_full_name
                if correct_name not in old_name:
                    r.model_full_name = f"{correct_name} {old_name}".strip()
            session.flush()
            logger.info(f"修复 {len(bad_reviews)} 条口碑的 model_full_name")

        bad_tags = session.query(ReviewTag).filter(
            ReviewTag.model_id == series_id,
            ~ReviewTag.model_full_name.startswith(correct_name),
        ).all()
        if bad_tags:
            for t in bad_tags:
                old_name = t.model_full_name
                if correct_name not in old_name:
                    t.model_full_name = f"{correct_name} {old_name}".strip()
            session.flush()
            logger.info(f"修复 {len(bad_tags)} 条标签的 model_full_name")


def _is_task_stale(status_dict: dict | None) -> bool:
    """检查任务是否超时（采集超过10分钟或标签提取超过15分钟）"""
    if not status_dict:
        return False
    started = status_dict.get("started_at", 0)
    if not started:
        return False
    elapsed = time.time() - started
    current_status = status_dict.get("status", "")
    if current_status == "collecting" and elapsed > COLLECT_TIMEOUT:
        return True
    if current_status == "extracting_tags" and elapsed > TAG_EXTRACT_TIMEOUT:
        return True
    return False


async def _check_total_reviews(series_id: str) -> int | None:
    """通过口碑 API 查询该车型的总口碑数，返回 rowcount 或 None"""
    try:
        import json
        import re
        from src.scraper.fetcher import get_shared_fetcher_async
        from src.scraper.collector import KAOUBEI_API

        fetcher = await get_shared_fetcher_async()
        url = f"{KAOUBEI_API}?pm=3&seriesId={series_id}&pageIndex=1&pageSize=10&yearid=0&ge=0&seriesSummaryKey=0&order=0"
        html = await fetcher.fetch_page(url)
        if not html:
            return None

        match = re.search(r'<pre>(.*?)</pre>', html, re.DOTALL)
        json_str = match.group(1) if match else html

        data = json.loads(json_str)
        result = data.get("result", {})
        rowcount = result.get("rowcount", 0)
        return rowcount if rowcount > 0 else None
    except Exception as e:
        logger.warning(f"查询总口碑数失败: {e}")
        return None


async def _background_collect(series_id: str, max_pages: int | None = None):
    """后台采集口碑并提取标签，分两阶段更新任务状态

    阶段1: 采集口碑数据（不调用LLM），完成后状态变为 extracting_tags
    阶段2: LLM 增量提取标签，完成后状态变为 completed
    """
    _task_status[series_id] = {"status": "collecting", "started_at": time.time()}
    try:
        from src.scraper.fetcher import get_shared_fetcher_async
        from src.scraper.collector import ReviewCollector

        fetcher = await get_shared_fetcher_async()
        collector = ReviewCollector(fetcher)
        saved = await collector.collect(series_id, max_pages, use_llm=False)

        _task_status[series_id] = {
            "status": "extracting_tags",
            "saved": saved,
            "started_at": time.time(),
            "collect_completed_at": time.time(),
        }
        logger.info(f"后台采集完成: {series_id}, 保存 {saved} 条，开始 LLM 标签提取")

        def on_tag_progress(processed, total, skipped):
            if series_id in _task_status:
                _task_status[series_id]["tag_progress"] = {
                    "processed": processed,
                    "total": total,
                    "skipped": skipped,
                }

        llm_saved = await collector._llm_extract_all_tags(
            _get_all_reviews_for_model(series_id), series_id,
            progress_callback=on_tag_progress,
        )

        _task_status[series_id] = {
            "status": "completed",
            "saved": saved,
            "llm_saved": llm_saved,
            "completed_at": time.time(),
        }
        logger.info(f"后台任务全部完成: {series_id}, 采集 {saved} 条, LLM 标签 {llm_saved} 条")
    except Exception as e:
        _task_status[series_id] = {"status": "failed", "error": str(e)}
        logger.error(f"后台采集失败: {series_id}, {e}")
    finally:
        _background_tasks.pop(series_id, None)


def _get_all_reviews_for_model(model_id: str) -> list[dict]:
    """从数据库获取某车型所有口碑，供 LLM 提取使用"""
    from src.storage.db import session_scope
    from src.models.orm import OwnerReview

    with session_scope() as session:
        reviews = session.query(OwnerReview).filter(
            OwnerReview.model_id == model_id
        ).all()
        result = []
        for r in reviews:
            best = r.best_review_text or ""
            worst = r.worst_review_text or ""
            has_text = bool(best.strip() or worst.strip())
            result.append({
                "review_id": r.review_id,
                "best_review_text": best,
                "worst_review_text": worst,
                "owner_id": r.owner_id or "",
                "model_full_name": r.model_full_name or "",
                "_has_text": has_text,
            })
    return result


async def _background_tag_only(series_id: str):
    """仅对已有口碑执行 LLM 标签提取（不重新采集）"""
    _task_status[series_id] = {
        "status": "extracting_tags",
        "saved": 0,
        "started_at": time.time(),
    }
    try:
        from src.scraper.fetcher import get_shared_fetcher_async
        from src.scraper.collector import ReviewCollector

        reviews = _get_all_reviews_for_model(series_id)
        _task_status[series_id]["saved"] = len(reviews)

        fetcher = await get_shared_fetcher_async()
        collector = ReviewCollector(fetcher)

        def on_tag_progress(processed, total, skipped):
            if series_id in _task_status:
                _task_status[series_id]["tag_progress"] = {
                    "processed": processed,
                    "total": total,
                    "skipped": skipped,
                }

        llm_saved = await collector._llm_extract_all_tags(
            reviews, series_id, progress_callback=on_tag_progress
        )

        _task_status[series_id] = {
            "status": "completed",
            "saved": len(reviews),
            "llm_saved": llm_saved,
            "completed_at": time.time(),
        }
        logger.info(f"标签提取完成: {series_id}, 口碑 {len(reviews)} 条, LLM 标签 {llm_saved} 条")
    except Exception as e:
        _task_status[series_id] = {"status": "failed", "error": str(e)}
        logger.error(f"标签提取失败: {series_id}, {e}")
    finally:
        _background_tasks.pop(series_id, None)


async def fetch_reviews(series_id: str, max_pages: int | None = None) -> dict:
    """触发某车型口碑采集。series_id 为汽车之家车系 ID

    采集全量口碑数据并使用 LLM 增量提取标签。由于采集和 LLM 提取耗时较长，
    该工具会在后台异步执行，立即返回采集状态。请稍后再调用 get_review_analysis 获取分析结果。
    """
    try:
        existing = _task_status.get(series_id)

        if existing and existing.get("status") == "failed":
            _task_status.pop(series_id, None)
            existing = None

        if _is_task_stale(existing):
            logger.warning(f"任务超时，清除状态: {series_id}, status={existing.get('status')}")
            _task_status.pop(series_id, None)
            _background_tasks.pop(series_id, None)
            existing = None

        if existing and existing.get("status") in ("collecting", "extracting_tags"):
            status = existing.get("status")
            saved = existing.get("saved", 0)
            if status == "collecting":
                msg = "该车型口碑正在采集中，请稍后再调用 get_review_analysis 获取分析结果。"
            else:
                msg = f"口碑已采集 {saved} 条，正在提取标签中，请稍后再调用 get_review_analysis 获取分析结果。"
            return {
                "series_id": series_id,
                "status": status,
                "saved": saved,
                "message": msg,
            }

        if existing and existing.get("status") == "completed":
            from src.storage.db import session_scope
            from src.models.orm import OwnerReview
            with session_scope() as session:
                cnt = session.query(OwnerReview).filter(
                    OwnerReview.model_id == series_id).count()
            return {
                "series_id": series_id,
                "status": "completed",
                "saved": existing.get("saved", 0),
                "review_count": cnt,
                "message": "口碑采集已完成，请调用 get_review_analysis 获取分析结果。",
            }

        from src.storage.db import session_scope
        from src.models.orm import OwnerReview, ReviewTag
        with session_scope() as session:
            db_count = session.query(OwnerReview).filter(
                OwnerReview.model_id == series_id).count()
            if db_count > 0:
                has_text_cnt = session.query(OwnerReview).filter(
                    OwnerReview.model_id == series_id,
                    ((OwnerReview.best_review_text != None) & (OwnerReview.best_review_text != "")) |
                    ((OwnerReview.worst_review_text != None) & (OwnerReview.worst_review_text != ""))
                ).count()
                tagged_cnt = session.query(ReviewTag.review_id).filter(
                    ReviewTag.model_id == series_id
                ).distinct().count()
                coverage = tagged_cnt / has_text_cnt if has_text_cnt > 0 else 0

                if db_count >= 5 and coverage >= 0.8:
                    total = await _check_total_reviews(series_id)
                    need_incremental = total and db_count < total
                    if need_incremental:
                        logger.info(f"车型 {series_id} 已有 {db_count}/{total} 条口碑，触发增量采集")
                        task = asyncio.create_task(_background_collect(series_id))
                        _background_tasks[series_id] = task
                        return {
                            "series_id": series_id,
                            "status": "collecting",
                            "saved": db_count,
                            "total_reviews": total,
                            "message": f"已有 {db_count} 条口碑（API共约{total}条），正在补充采集，请稍后再调用 get_review_analysis 获取分析结果。",
                        }
                    logger.info(f"车型 {series_id} 已有 {db_count} 条口碑，标签覆盖率 {coverage:.1%}，无需重新采集")
                    display_name = await _get_series_display_name(series_id)
                    _fix_model_full_name(series_id, display_name)
                    _task_status[series_id] = {
                        "status": "completed",
                        "saved": db_count,
                        "llm_saved": tagged_cnt,
                        "completed_at": time.time(),
                    }
                    return {
                        "series_id": series_id,
                        "status": "completed",
                        "saved": db_count,
                        "review_count": db_count,
                        "message": "口碑采集已完成，请调用 get_review_analysis 获取分析结果。",
                    }

                if db_count >= 5 and coverage < 0.8:
                    total = await _check_total_reviews(series_id)
                    need_incremental = total and db_count < total
                    if need_incremental:
                        logger.info(f"车型 {series_id} 已有 {db_count} 条但API总量 {total} 条，触发增量采集+标签提取")
                        task = asyncio.create_task(_background_collect(series_id))
                        _background_tasks[series_id] = task
                        return {
                            "series_id": series_id,
                            "status": "collecting",
                            "saved": db_count,
                            "total_reviews": total,
                            "message": f"已有 {db_count} 条口碑（API共约{total}条），正在补充采集和标签提取，请稍后再调用 get_review_analysis 获取分析结果。",
                        }
                    logger.info(f"车型 {series_id} 已有 {db_count} 条口碑但标签覆盖率仅 {coverage:.1%}，仅触发标签提取")
                    task = asyncio.create_task(_background_tag_only(series_id))
                    _background_tasks[series_id] = task
                    return {
                        "series_id": series_id,
                        "status": "extracting_tags",
                        "saved": db_count,
                        "message": f"已有 {db_count} 条口碑，标签覆盖率不足，正在补充标签提取，请稍后再调用 get_review_analysis 获取分析结果。",
                    }

        total = await _check_total_reviews(series_id)
        total_str = f"（共约{total}条）" if total else ""
        time_est = "3-10分钟" if total and total > 500 else "1-3分钟"

        task = asyncio.create_task(_background_collect(series_id, max_pages))
        _background_tasks[series_id] = task

        return {
            "series_id": series_id,
            "status": "collecting",
            "total_reviews": total,
            "message": f"已启动后台口碑采集{total_str}，采集和 LLM 标签提取预计需要{time_est}。请稍后再调用 get_review_analysis 获取分析结果。",
        }
    except Exception as e:
        logger.error(f"fetch_reviews error: {e}")
        return {"error": str(e), "series_id": series_id, "saved": 0}


# 维度关键词映射，用于将口碑标签归类到评价维度
_DIMENSION_KEYWORDS = {
    "外观": ["外观", "颜值", "设计", "好看", "造型", "颜色", "漆面", "车身"],
    "空间": ["空间", "后排", "后备箱", "乘坐", "头部空间", "腿部空间", "储物"],
    "配置": ["配置", "功能", "智能", "车机", "屏幕", "辅助驾驶", "自动驾驶", "L2"],
    "动力": ["动力", "加速", "提速", "超车", "起步", "电机", "推背感"],
    "续航": ["续航", "电池", "能耗", "用电", "充电", "电耗", "里程"],
    "舒适": ["舒适", "座椅", "隔音", "减震", "悬挂", "空调", "静谧", "滤震"],
    "操控": ["操控", "方向盘", "转向", "底盘", "手感", "路感", "支撑"],
    "性价比": ["性价比", "价格", "实惠", "值得", "划算", "保值", "优惠"],
    "安全": ["安全", "刹车", "制动", "气囊", "稳定", "防碰撞"],
    "内饰": ["内饰", "用料", "做工", "质感", "仪表盘", "氛围灯"],
}


def _build_dimension_table(pros: list, cons: list, model_name: str, review_count: int) -> list[dict]:
    """将口碑标签按维度归类，生成多维度口碑评价表数据

    每个维度包含：好评次数、差评次数、净口碑、代表标签、结论
    """
    # 将标签归类到维度
    dim_pros: dict[str, list[dict]] = {}
    dim_cons: dict[str, list[dict]] = {}

    for pro in pros:
        tag, count = pro[0], pro[1]
        matched_dim = _match_dimension(tag)
        if matched_dim:
            dim_pros.setdefault(matched_dim, []).append({"tag": tag, "count": count})

    for con in cons:
        tag, count = con[0], con[1]
        matched_dim = _match_dimension(tag)
        if matched_dim:
            dim_cons.setdefault(matched_dim, []).append({"tag": tag, "count": count})

    # 按固定维度顺序生成表格行
    dimensions = []
    seen_dims = set()
    # 先按出现顺序排列有数据的维度
    all_pro_dims = list(dim_pros.keys())
    all_con_dims = list(dim_cons.keys())
    ordered_dims = []
    for d in _DIMENSION_KEYWORDS:
        if d in all_pro_dims or d in all_con_dims:
            ordered_dims.append(d)
            seen_dims.add(d)

    for dim_name in ordered_dims:
        pro_items = dim_pros.get(dim_name, [])
        con_items = dim_cons.get(dim_name, [])
        pro_total = sum(p["count"] for p in pro_items)
        con_total = sum(c["count"] for c in con_items)
        net = pro_total - con_total

        # 代表性标签（取提及最多的）
        top_pro_tags = [p["tag"] for p in sorted(pro_items, key=lambda x: x["count"], reverse=True)[:3]]
        top_con_tags = [c["tag"] for c in sorted(con_items, key=lambda x: x["count"], reverse=True)[:3]]

        # 自动生成结论
        if net > 5:
            verdict = "优势突出"
        elif net > 0:
            verdict = "整体偏好"
        elif net == 0:
            verdict = "褒贬不一"
        elif net > -5:
            verdict = "略有不足"
        else:
            verdict = "明显短板"

        dimensions.append({
            "dimension": dim_name,
            "pro_count": pro_total,
            "con_count": con_total,
            "net_score": net,
            "top_pro_tags": top_pro_tags,
            "top_con_tags": top_con_tags,
            "verdict": verdict,
        })

    return dimensions


def _match_dimension(tag: str) -> str | None:
    """将标签匹配到对应的评价维度"""
    for dim, keywords in _DIMENSION_KEYWORDS.items():
        if any(kw in tag for kw in keywords):
            return dim
    return None


async def get_review_analysis(model_id: str, top_n: int = 10) -> dict:
    """获取车型口碑分析结果：买点 Top-N、槽点 Top-N

    model_id 为汽车之家车系 ID（series_id），从 ReviewTag 表读取标签。
    如果口碑数据不足，返回 insufficient_data=true，提示先调用 fetch_reviews 采集。
    如果标签覆盖率低，自动触发 LLM 增量提取（仅处理无标签的口碑，不会阻塞太久）。
    """
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import func

        bg = _task_status.get(model_id)
        if bg and bg.get("status") == "failed":
            _task_status.pop(model_id, None)
            return {
                "model_id": model_id,
                "review_count": 0,
                "insufficient_data": True,
                "data_source": "上次采集失败",
                "top_pros": [],
                "top_cons": [],
                "message": "上次后台采集失败（系统错误），请重新调用 fetch_reviews 触发采集。",
            }

        if _is_task_stale(bg):
            logger.warning(f"get_review_analysis: 任务超时，清除状态: {model_id}")
            _task_status.pop(model_id, None)
            _background_tasks.pop(model_id, None)
            bg = None

        if bg and bg.get("status") == "collecting":
            return {
                "model_id": model_id,
                "review_count": 0,
                "insufficient_data": True,
                "data_source": "口碑正在采集中",
                "top_pros": [],
                "top_cons": [],
                "message": "该车型口碑正在后台采集中，请稍等2-5分钟后再试。",
            }

        if bg and bg.get("status") == "extracting_tags":
            saved = bg.get("saved", 0)
            return {
                "model_id": model_id,
                "review_count": saved,
                "insufficient_data": True,
                "data_source": f"口碑已采集{saved}条，标签提取中",
                "top_pros": [],
                "top_cons": [],
                "message": f"该车型已采集 {saved} 条口碑，正在提取标签中，请稍等3-8分钟后再试。",
            }

        with session_scope() as session:
            cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()

        if cnt < 5:
            bg_now = _task_status.get(model_id)
            if bg_now and bg_now.get("status") == "collecting":
                return {
                    "model_id": model_id,
                    "review_count": 0,
                    "insufficient_data": True,
                    "data_source": "口碑正在采集中",
                    "top_pros": [],
                    "top_cons": [],
                    "message": "该车型口碑正在后台采集中，请稍等2-5分钟后再试。",
                }
            if bg_now and bg_now.get("status") == "extracting_tags":
                saved = bg_now.get("saved", 0)
                return {
                    "model_id": model_id,
                    "review_count": saved,
                    "insufficient_data": True,
                    "data_source": f"口碑已采集{saved}条，标签提取中",
                    "top_pros": [],
                    "top_cons": [],
                    "message": f"该车型已采集 {saved} 条口碑，正在提取标签中，请稍等3-8分钟后再试。",
                }

            total = await _check_total_reviews(model_id)
            total_info = f"（API显示共约{total}条）" if total else ""
            return {
                "model_id": model_id,
                "review_count": cnt,
                "insufficient_data": True,
                "data_source": "暂无口碑数据" if cnt == 0 else f"口碑数据不足（仅{cnt}条）",
                "top_pros": [],
                "top_cons": [],
                "message": f"该车型口碑数据不足{total_info}，请先调用 fetch_reviews 采集口碑数据，等待1-3分钟后再调用本工具获取分析结果。",
            }

        with session_scope() as session:
            cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()

            has_text_cnt = session.query(OwnerReview).filter(
                OwnerReview.model_id == model_id,
                ((OwnerReview.best_review_text != None) & (OwnerReview.best_review_text != "")) |
                ((OwnerReview.worst_review_text != None) & (OwnerReview.worst_review_text != ""))
            ).count()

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

            tagged_cnt = session.query(ReviewTag.review_id).filter(
                ReviewTag.model_id == model_id
            ).distinct().count()

        model_name = await _get_series_display_name(model_id)
        if not model_name:
            model_name = name_row[0] if name_row else model_id

        if cnt > 0:
            coverage = tagged_cnt / has_text_cnt if has_text_cnt > 0 else 0
            need_llm = (not pros and not cons) or coverage < 0.8

            if need_llm:
                bg_now = _task_status.get(model_id)
                is_running = bg_now and bg_now.get("status") in ("collecting", "extracting_tags")
                if not is_running:
                    total = await _check_total_reviews(model_id)
                    if total and cnt < total:
                        logger.info(f"车型 {model_id} 口碑不完整({cnt}/{total})，触发增量采集+标签提取")
                        task = asyncio.create_task(_background_collect(model_id))
                        _background_tasks[model_id] = task
                    else:
                        untagged_cnt = has_text_cnt - tagged_cnt
                        if untagged_cnt > 10:
                            logger.info(f"车型 {model_id} 标签覆盖率低({coverage:.1%})，启动后台LLM标签补充")
                            task = asyncio.create_task(_background_tag_only(model_id))
                            _background_tasks[model_id] = task

        # 构建维度口碑表数据
        dimension_table_data = _build_dimension_table(pros, cons, model_name, cnt)

        return {
            "model_id": model_id,
            "model_name": model_name,
            "review_count": cnt,
            "insufficient_data": False,
            "data_source": f"汽车之家车主口碑（{cnt}条）" if cnt > 0 else "暂无口碑数据",
            "top_pros": [{"tag": p[0], "count": p[1], "avg_confidence": round(p[2] or 0, 3)} for p in pros],
            "top_cons": [{"tag": c[0], "count": c[1], "avg_confidence": round(c[2] or 0, 3)} for c in cons],
            "interactive": {
                "type": "dimension_table",
                "model_name": model_name,
                "review_count": cnt,
                "dimensions": dimension_table_data,
                "pros": [{"tag": p[0], "count": p[1]} for p in pros],
                "cons": [{"tag": c[0], "count": c[1]} for c in cons],
                "wordcloud": (
                    [{"text": p[0], "weight": p[1], "sentiment": "pro"} for p in pros] +
                    [{"text": c[0], "weight": c[1], "sentiment": "con"} for c in cons]
                ),
                "data_source": f"汽车之家车主口碑（{cnt}条）" if cnt > 0 else "暂无口碑数据",
            },
        }
    except Exception as e:
        logger.error(f"get_review_analysis error: {e}")
        return {"error": str(e), "model_id": model_id}


async def search_reviews(model_id: str, keyword: str) -> dict:
    """在已采集口碑中搜索关键词，使用 jieba 分词 + LIKE 组合匹配返回相关原文片段"""
    try:
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview

        try:
            import jieba
            tokens = list(jieba.cut(keyword))
        except ImportError:
            tokens = [keyword]

        with session_scope() as session:
            reviews = session.query(OwnerReview).filter(
                OwnerReview.model_id == model_id,
                (OwnerReview.best_review_text.contains(keyword)) |
                (OwnerReview.worst_review_text.contains(keyword))
            ).limit(20).all()

            existing_ids = {r.review_id for r in reviews}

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


async def _llm_backfill_for_analysis(model_id: str) -> dict | None:
    """使用 LLM 对无标签的口碑增量提取标签并持久化

    自动查询该车型所有口碑，跳过已有标签的口碑，只提取缺失的标签。
    不会删除已有标签，避免数据丢失。
    """
    try:
        from src.nlp.tagger import get_tagger
        from src.storage.db import session_scope
        from src.models.orm import OwnerReview, ReviewTag

        with session_scope() as session:
            all_reviews = session.query(OwnerReview).filter(
                OwnerReview.model_id == model_id
            ).all()

        if not all_reviews:
            return None

        review_dicts = [
            {
                "review_id": r.review_id,
                "best_review_text": r.best_review_text or "",
                "worst_review_text": r.worst_review_text or "",
                "owner_id": r.owner_id or "",
                "model_full_name": r.model_full_name or "",
            }
            for r in all_reviews
            if (r.best_review_text or "").strip() or (r.worst_review_text or "").strip()
        ]

        if not review_dicts:
            return None

        with session_scope() as session:
            tagged_ids = {t[0] for t in session.query(ReviewTag.review_id).filter(
                ReviewTag.model_id == model_id
            ).distinct().all()}

        untagged = [r for r in review_dicts if r["review_id"] not in tagged_ids]
        if not untagged:
            logger.info(f"车型 {model_id}: 所有口碑已有标签，无需 LLM 回填")
            return None

        logger.info(f"车型 {model_id}: LLM 增量回填 {len(untagged)}/{len(review_dicts)} 条无标签口碑")

        tagger = await get_tagger()
        llm_results = await tagger.batch_extract(untagged, concurrency=10)
        if not llm_results:
            return None

        with session_scope() as session:
            for rid, tags in llm_results.items():
                review_info = next((r for r in untagged if r["review_id"] == rid), {})
                session.query(ReviewTag).filter(ReviewTag.review_id == rid).delete()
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

        from sqlalchemy import func
        with session_scope() as session:
            pro_rows = (
                session.query(ReviewTag.tag_name, func.count().label("cnt"),
                              func.avg(ReviewTag.confidence).label("avg_conf"))
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
                .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(10).all()
            )
            con_rows = (
                session.query(ReviewTag.tag_name, func.count().label("cnt"),
                              func.avg(ReviewTag.confidence).label("avg_conf"))
                .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
                .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(10).all()
            )
            return {"pros": list(pro_rows), "cons": list(con_rows)}
    except Exception as e:
        logger.error(f"LLM 增量标签提取失败: {e}")
        return None
