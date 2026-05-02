import uuid
import logging
import os
from fastapi import APIRouter, BackgroundTasks, HTTPException
from src.api.schemas import (
    FetchRequest, FetchResponse, TaskStatus, ReviewListResponse, ReviewOut,
    ReviewTagOut, AnalysisResponse, TagAggregation, VisualizationResponse,
)
from src.storage.db import session_scope
from src.models.orm import OwnerReview, ReviewTag
from src.scraper.fetcher import ReviewFetcher
from src.scraper.collector import ReviewCollector
from src.nlp.llm_client import LLMClient
from src.nlp.tagger import ReviewTagger
from src.visualization.dashboard import build_dashboard_data

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)

_task_store: dict[str, dict] = {}


def _get_env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


async def _run_collect_and_tag(task_id: str, input_str: str, max_pages: int | None):
    try:
        _task_store[task_id]["status"] = "running"
        _task_store[task_id]["progress"] = "正在初始化..."

        fetcher = ReviewFetcher(headless=True)
        collector = ReviewCollector(fetcher)
        llm = LLMClient(
            base_url=_get_env("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            api_key=_get_env("DASHSCOPE_API_KEY", ""),
            model=_get_env("LLM_MODEL", "qwen-max"),
        )
        tagger = ReviewTagger(llm, interval=1.5)

        target = await collector.resolve_target(input_str)
        series_id = target["series_id"]
        _task_store[task_id]["progress"] = f"开始采集车系 {series_id}..."

        saved = await collector.collect(series_id, max_pages)
        _task_store[task_id]["progress"] = f"采集完成，共 {saved} 条口碑。开始 LLM 分析..."

        with session_scope() as session:
            tag_count = await tagger.tag_batch(session)

        await fetcher.close()
        _task_store[task_id]["status"] = "completed"
        _task_store[task_id]["progress"] = f"完成！采集 {saved} 条，提取 {tag_count} 个标签"
    except Exception as e:
        logger.exception(f"Task {task_id} failed")
        _task_store[task_id]["status"] = "failed"
        _task_store[task_id]["error"] = str(e)


@router.post("/reviews/fetch", response_model=FetchResponse)
async def trigger_fetch(req: FetchRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())[:8]
    _task_store[task_id] = {"status": "pending", "progress": "", "error": None}
    background_tasks.add_task(_run_collect_and_tag, task_id, req.input, req.max_pages)
    return FetchResponse(task_id=task_id, message=f"采集任务已启动，task_id: {task_id}")


@router.get("/reviews/fetch/{task_id}/status", response_model=TaskStatus)
async def fetch_status(task_id: str):
    if task_id not in _task_store:
        raise HTTPException(404, "任务不存在")
    t = _task_store[task_id]
    return TaskStatus(task_id=task_id, status=t["status"], progress=t.get("progress", ""), error=t.get("error"))


@router.get("/models/{model_id}/reviews", response_model=ReviewListResponse)
async def list_reviews(model_id: str, page: int = 1, page_size: int = 20):
    with session_scope() as session:
        total = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()
        reviews = (
            session.query(OwnerReview)
            .filter(OwnerReview.model_id == model_id)
            .order_by(OwnerReview.fetched_at.desc())
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        result = []
        for r in reviews:
            tags_q = session.query(ReviewTag).filter(ReviewTag.review_id == r.review_id).all()
            tags_out = [ReviewTagOut(tag_name=t.tag_name, sentiment=t.sentiment,
                                      source_text=t.source_text, confidence=t.confidence)
                         for t in tags_q]
            result.append(ReviewOut(
                review_id=r.review_id, owner_id=r.owner_id or "匿名车主",
                model_full_name=r.model_full_name, model_id=r.model_id,
                purchase_date=r.purchase_date, best_review_text=r.best_review_text,
                worst_review_text=r.worst_review_text, fetched_at=r.fetched_at, tags=tags_out,
            ))
    return ReviewListResponse(model_id=model_id, total=total, page=page, page_size=page_size, reviews=result)


@router.get("/models/{model_id}/reviews/analysis", response_model=AnalysisResponse)
async def get_analysis(model_id: str, top_n: int = 10):
    from sqlalchemy import func
    with session_scope() as session:
        name_row = session.query(OwnerReview.model_full_name).filter(OwnerReview.model_id == model_id).first()
        cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()
        pros_q = (
            session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
            .group_by(ReviewTag.tag_name).order_by(func.count(ReviewTag.review_id.distinct()).desc()).limit(top_n).all()
        )
        cons_q = (
            session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
            .group_by(ReviewTag.tag_name).order_by(func.count(ReviewTag.review_id.distinct()).desc()).limit(top_n).all()
        )
    return AnalysisResponse(
        model_id=model_id, model_name=name_row[0] if name_row else model_id,
        review_count=cnt, insufficient_data=cnt < 5,
        top_pros=[TagAggregation(tag=p[0], count=p[1], owner_count=p[1]) for p in pros_q],
        top_cons=[TagAggregation(tag=c[0], count=c[1], owner_count=c[1]) for c in cons_q],
    )


@router.get("/models/{model_id}/reviews/visualization", response_model=VisualizationResponse)
async def get_visualization(model_id: str):
    data = build_dashboard_data(model_id)
    return VisualizationResponse(**data)
