import logging
import asyncio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from src.api.schemas import ChatRequest, ChatSessionCreate, ChatSessionOut
from src.agent.types import AgentMessage
from src.agent.prompts import UNIFIED_SYSTEM_PROMPT
from src.agent.sse import sse_event
from src.agent.loop import AgentLoop
from src.conversation.manager import get_session_manager
from src.tools.registry import ToolRegistry
from src.nlp.llm_client import BaseLLMClient
from src.storage.db import session_scope
from src.models.orm import Conversation

router = APIRouter()
logger = logging.getLogger(__name__)
_registry: ToolRegistry | None = None
_registry_lock = asyncio.Lock()
_session_mgr = get_session_manager()

# Maps tool names to their component dependency
_COMPONENT_TOOLS: dict[str, list[str]] = {
    "skill_loader": ["load_skill"],
    "task_manager": ["create_task", "task_list", "task_get", "task_update", "task_cancel"],
    "background_manager": ["background_run", "check_background"],
    "subagent": ["spawn_subagent"],
}


async def create_task(subject: str, priority: str = "medium",
                      parent_id: int | None = None,
                      blocked_by: list[int] | None = None,
                      timeout: int | None = None) -> dict:
    """创建跟踪任务，用于跨会话的复杂工作管理。

    当用户的需求复杂，需要多步骤执行时，可以创建任务来跟踪进度。
    可创建子任务分解工作，设置依赖关系控制执行顺序。

    Args:
        subject: 任务描述
        priority: 优先级 (high/medium/low)
        parent_id: 父任务ID，用于子任务分解
        blocked_by: 依赖的任务ID列表
        timeout: 超时时间（秒）
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = await mgr.create(subject=subject, priority=priority,
                      parent_id=parent_id, blocked_by=blocked_by or [],
                      timeout=timeout)
    return task.to_dict()


async def task_list() -> dict:
    """列出所有任务，按优先级排序。

    返回所有任务及其状态，帮助了解整体进度。
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    tasks = mgr.list_tasks()
    return {"tasks": [t.to_dict() for t in tasks]}


async def task_get(task_id: int) -> dict:
    """获取任务详情。

    Args:
        task_id: 任务ID
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = mgr.get(task_id)
    if task is None:
        return {"error": f"任务 {task_id} 不存在"}
    return task.to_dict()


async def task_update(task_id: int, status: str | None = None,
                      failed_reason: str | None = None,
                      skipped_reason: str | None = None) -> dict:
    """更新任务状态。

    可用于标记任务开始、完成、失败、跳过等状态。

    Args:
        task_id: 任务ID
        status: 新状态 (in_progress/completed/failed/skipped)
        failed_reason: 失败原因（status=failed时填写）
        skipped_reason: 跳过原因（status=skipped时填写）
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    kwargs = {}
    if status:
        kwargs["status"] = status
    if failed_reason:
        kwargs["failed_reason"] = failed_reason
    if skipped_reason:
        kwargs["skipped_reason"] = skipped_reason
    task = await mgr.update(task_id, **kwargs)
    return task.to_dict()


async def task_cancel(task_id: int, cascade: bool = True) -> dict:
    """取消任务，默认级联取消所有子任务。

    Args:
        task_id: 任务ID
        cascade: 是否级联取消子任务
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = await mgr.cancel(task_id, cascade=cascade)
    return task.to_dict()



async def background_run(task_type: str, params: dict,
                         priority: str = "medium") -> dict:
    """提交后台异步任务，立即返回 task_id，不阻塞对话。

    常用 task_type：fetch_reviews（口碑采集）、export_data（数据导出）

    Args:
        task_type: 任务类型（需已注册的执行器名称）
        params: 任务参数
        priority: 优先级 (high/medium/low)
    """
    from src.agent.background import get_background_manager
    mgr = await get_background_manager()
    task_id = await mgr.submit(task_type=task_type, params=params, priority=priority)
    return {"task_id": task_id, "status": "pending", "message": "任务已提交，正在后台执行"}


async def check_background(task_id: str) -> dict:
    """查询后台任务状态和结果。

    Args:
        task_id: 后台任务ID
    """
    from src.agent.background import get_background_manager
    mgr = await get_background_manager()
    task = mgr.check(task_id)
    if task is None:
        return {"error": f"任务 {task_id} 不存在"}
    return {"task_id": task.task_id, "status": task.status,
            "result": task.result, "error": task.error}

async def spawn_subagent(task: str, focus: str = "") -> dict:
    """创建子 Agent 执行复杂任务，返回摘要。

    子 Agent 在独立上下文中运行，适用于复杂调研、多步骤分析。
    内置 todo 规划和 nag 提醒，完成后仅返回摘要。

    Args:
        task: 任务描述
        focus: 关注点（可选）
    """
    from src.agent.subagent import SubagentRunner
    llm = await _get_llm_client()
    runner = SubagentRunner(
        llm_client=llm,
        tool_registry=_registry,
        task=task,
        focus=focus,
    )
    summary = await runner.run()
    return {"summary": summary}


async def load_skill(skill_name: str) -> dict:
    """加载专业知识模块，增强分析能力。

    可用技能模块，当需要专业解读时可能有用：
    - automotive: 汽车技术知识（电池续航、性能参数、配置分析）
    - market: 市场分析方法（竞品框架、销量解读）
    - config: 配置对比方法（对比维度、差异识别）
    - decision: 购车决策框架（评分标准、推荐逻辑）

    Args:
        skill_name: 技能名称
    """
    from src.agent.skills import get_skill_loader
    loader = get_skill_loader()
    content = loader.get_content(skill_name)
    return {"skill": skill_name, "content": content}


async def compact_conversation() -> dict:
    """手动触发对话压缩，当对话过长影响理解时使用。

    压缩会保存完整对话记录，然后保留近期关键消息。
    当你发现对话太长导致你遗漏信息时，可以主动调用此工具。
    """
    return {"status": "handled_by_loop", "message": "压缩由AgentLoop内部处理"}


def init_tools():
    global _registry
    _registry = ToolRegistry()

    from src.tools.search import search_cars, get_model_detail, get_model_generations, get_similar_models
    from src.tools.config import get_trims, find_trim, get_config, compare_configs
    from src.tools.reviews import fetch_reviews, get_review_analysis, search_reviews
    from src.tools.news_price import search_news, get_dealer_price
    from src.tools.decision import elicit_preferences, score_models, explain_decision
    from src.tools.market import get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task, generate_report

    for fn in [
        search_cars, get_model_detail, get_model_generations, get_similar_models,
        get_trims, find_trim, get_config, compare_configs,
        fetch_reviews, get_review_analysis, search_reviews,
        search_news, get_dealer_price,
        elicit_preferences, score_models, explain_decision,
        get_sales_data, get_review_trends, get_competitive_matrix, export_data,
        schedule_task, generate_report,
    ]:
        _registry.register(fn)

    _registry.register(load_skill)
    _registry.register(compact_conversation)

    _registry.register(create_task)
    _registry.register(task_list)
    _registry.register(task_get)
    _registry.register(task_update)
    _registry.register(task_cancel)
    _registry.register(background_run)
    _registry.register(check_background)
    _registry.register(spawn_subagent)

    _register_default_executors()


def _register_default_executors():
    """Register default background executors lazily via sync wrapper."""
    from src.agent.background import _pending_registrations
    from src.tools.reviews import fetch_reviews
    from src.tools.market import get_competitive_matrix, export_data
    _pending_registrations.extend([
        ("fetch_reviews", fetch_reviews),
        ("competitive_matrix", get_competitive_matrix),
        ("export_data", export_data),
    ])


async def _ensure_tools():
    global _registry
    if _registry is not None:
        return
    async with _registry_lock:
        if _registry is not None:
            return
        init_tools()


_components_available = {
    "skill_loader": False,
    "task_manager": False,
    "background_manager": False,
    "subagent": True,  # subagent only needs LLM + tool registry
}


async def _subscribe_bg_to_task_manager():
    """Wire BackgroundManager events to TaskManager (soft coordination)."""
    from src.agent.background import get_background_manager
    from src.agent.task_manager import get_task_manager

    bg_mgr = await get_background_manager()
    task_mgr = await get_task_manager()

    async def on_bg_event(task_id: str, status: str, result: dict | None):
        try:
            task_records = task_mgr.list_tasks()
            for t in task_records:
                subject_lower = t.subject.lower()
                if task_id[:8] in subject_lower or f"background" in subject_lower:
                    if status == "completed":
                        await task_mgr.update(t.id, status="completed")
                    elif status == "failed":
                        reason = (result or {}).get("error", "后台任务执行失败")
                        await task_mgr.update(t.id, status="failed", failed_reason=reason)
                    break
        except Exception as e:
            logger.warning("BG→Task callback error: %s", e)

    bg_mgr.subscribe(on_bg_event)


async def init_components():
    """Initialize optional components with graceful degradation."""
    global _components_available

    try:
        from src.agent.skills import get_skill_loader
        loader = get_skill_loader()
        _components_available["skill_loader"] = True
        logger.info("SkillLoader initialized (%d skills)", len(loader.skills))
    except Exception as e:
        logger.error("SkillLoader failed: %s", e)

    try:
        from src.agent.task_manager import get_task_manager
        await get_task_manager()
        _components_available["task_manager"] = True
        logger.info("TaskManager initialized")
    except Exception as e:
        logger.error("TaskManager failed: %s", e)

    try:
        from src.agent.background import get_background_manager
        await get_background_manager()
        _components_available["background_manager"] = True
        logger.info("BackgroundManager initialized")
    except Exception as e:
        logger.error("BackgroundManager failed (degraded): %s", e)

    if _components_available["task_manager"] and _components_available["background_manager"]:
        try:
            await _subscribe_bg_to_task_manager()
            logger.info("BG↔Task soft coordination established")
        except Exception as e:
            logger.warning("BG↔Task coordination failed: %s", e)


def _build_dynamic_prompt() -> str:
    """Build system prompt reflecting currently available components."""
    prompt = UNIFIED_SYSTEM_PROMPT
    unavailable_sections = []

    if not _components_available.get("background_manager"):
        unavailable_sections.append("background_run / check_background")
    if not _components_available.get("task_manager"):
        unavailable_sections.append("create_task / task_list / task_get / task_update / task_cancel")
    if not _components_available.get("skill_loader"):
        unavailable_sections.append("load_skill")

    if unavailable_sections:
        note = "\n\n⚠️ **当前不可用功能**：" + "、".join(unavailable_sections) + "。请使用其他可用工具完成用户需求。"
        prompt += note

    return prompt


def _filter_tools_by_availability(tools: list[dict]) -> list[dict]:
    """Remove tools whose component dependency is unavailable."""
    unavailable_tools: set[str] = set()
    for component, tool_names in _COMPONENT_TOOLS.items():
        if not _components_available.get(component, True):
            unavailable_tools.update(tool_names)

    if not unavailable_tools:
        return tools

    return [t for t in tools if t["function"]["name"] not in unavailable_tools]


_llm_client: BaseLLMClient | None = None
_llm_lock = asyncio.Lock()


async def _get_llm_client():
    global _llm_client
    if _llm_client is not None:
        return _llm_client
    async with _llm_lock:
        if _llm_client is not None:
            return _llm_client
        _llm_client = BaseLLMClient()
        return _llm_client


async def close_llm_client():
    global _llm_client
    if _llm_client:
        await _llm_client.close()
        _llm_client = None


@router.post("/chat/send")
async def chat_send(req: ChatRequest):
    await _ensure_tools()

    session_id = req.session_id
    if session_id:
        messages = _session_mgr.resume_session(session_id)
        if messages is None:
            raise HTTPException(410, "会话已过期，请创建新会话")
    else:
        session_id, messages = _session_mgr.create_session()

    messages.append(AgentMessage.make_user(req.message))
    llm = await _get_llm_client()

    # Dynamic tools and prompt based on component availability
    all_tools = _registry.get_all_descriptions()
    tools = _filter_tools_by_availability(all_tools)
    system_prompt = _build_dynamic_prompt()

    tool_fns = {name: _registry.get_function(name) for name in
                [td["function"]["name"] for td in tools]}

    loop = AgentLoop(llm_client=llm, tools=tools, tool_functions=tool_fns,
                     system_prompt=system_prompt,
                     messages=messages)

    async def event_stream():
        try:
            yield sse_event("meta", {"session_id": session_id})
            async for event_type, data in loop.run_streaming():
                yield sse_event(event_type, data)
            _session_mgr.save_messages(session_id, loop.messages)
        except Exception as e:
            logger.error(f"SSE stream error: {e}", exc_info=True)
            yield sse_event("error", {"message": f"服务异常: {str(e)[:200]}"})
            yield sse_event("done", {})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/sessions", response_model=ChatSessionOut)
async def create_session(req: ChatSessionCreate):
    sid, msgs = _session_mgr.create_session(user_id=req.user_id)
    return ChatSessionOut(session_id=sid, created_at="", message_count=len(msgs))


@router.get("/chat/sessions/{session_id}")
async def get_session_info(session_id: str):
    with session_scope() as session:
        conv = session.query(Conversation).filter_by(session_id=session_id).first()
    if conv is None:
        raise HTTPException(404, "会话不存在")
    return {
        "session_id": conv.session_id,
        "created_at": str(conv.created_at),
        "last_active_at": str(conv.last_active_at),
        "message_count": len(conv.messages_list),
        "is_expired": conv.is_expired,
    }
