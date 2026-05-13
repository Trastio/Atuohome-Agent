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
