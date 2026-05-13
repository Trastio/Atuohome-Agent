import logging
import asyncio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from src.api.schemas import ChatRequest, ChatSessionCreate, ChatSessionOut
from src.agent.types import AgentMessage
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


def init_tools():
    global _registry
    _registry = ToolRegistry()

    from src.tools.search import search_cars, get_model_detail, get_model_generations, get_similar_models
    from src.tools.config import get_trims, find_trim, get_config, compare_configs
    from src.tools.reviews import fetch_reviews, get_review_analysis, search_reviews
    from src.tools.news_price import search_news, get_dealer_price
    from src.tools.decision import elicit_preferences, score_models, explain_decision
    from src.tools.market import get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task, generate_report

    _registry.register(search_cars)
    _registry.register(get_model_detail)
    _registry.register(get_model_generations)
    _registry.register(get_similar_models)
    _registry.register(get_trims)
    _registry.register(find_trim)
    _registry.register(get_config)
    _registry.register(compare_configs)
    _registry.register(fetch_reviews)
    _registry.register(get_review_analysis)
    _registry.register(search_reviews)
    _registry.register(search_news)
    _registry.register(get_dealer_price)
    _registry.register(elicit_preferences)
    _registry.register(score_models)
    _registry.register(explain_decision)
    _registry.register(get_sales_data)
    _registry.register(get_review_trends)
    _registry.register(get_competitive_matrix)
    _registry.register(export_data)
    _registry.register(schedule_task)
    _registry.register(generate_report)


async def _ensure_tools():
    global _registry
    if _registry is not None:
        return
    async with _registry_lock:
        if _registry is not None:
            return
        init_tools()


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
    tools = _registry.get_all_descriptions()
    tool_fns = {name: _registry.get_function(name) for name in
                [td["function"]["name"] for td in tools]}

    from src.agent.prompts import UNIFIED_SYSTEM_PROMPT
    loop = AgentLoop(llm_client=llm, tools=tools, tool_functions=tool_fns,
                     system_prompt=UNIFIED_SYSTEM_PROMPT,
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
