import uuid
import os
import json
import logging
import asyncio
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from src.api.schemas import ChatRequest, ChatSessionCreate, ChatSessionOut, TaskSubmitRequest, TaskStatusOut
from src.api.task_store import create_task, get_task
from src.agent.types import AgentMessage
from src.agent.router import classify_intent, get_prompt_and_strategy
from src.agent.sse import sse_event
from src.agent.loop import AgentLoop
from src.conversation.manager import SessionManager
from src.tools.registry import ToolRegistry
from src.storage.db import session_scope
from src.models.orm import Conversation

router = APIRouter()
logger = logging.getLogger(__name__)
_registry: ToolRegistry | None = None
_registry_lock = asyncio.Lock()
_session_mgr = SessionManager()


def init_tools():
    global _registry
    _registry = ToolRegistry()

    from src.tools.search import search_cars, get_model_detail
    from src.tools.config import get_trims, find_trim, get_segment, get_config, compare_configs
    from src.tools.reviews import fetch_reviews, get_review_analysis, search_reviews
    from src.tools.news_price import search_news, get_dealer_price
    from src.tools.decision import elicit_preferences, score_models, explain_decision
    from src.tools.market import get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task

    for fn in [search_cars, get_model_detail, get_trims, find_trim, get_segment,
               get_config, compare_configs, fetch_reviews, get_review_analysis,
               search_reviews, search_news, get_dealer_price, elicit_preferences,
               score_models, explain_decision, get_sales_data, get_review_trends,
               get_competitive_matrix, export_data, schedule_task]:
        _registry.register(fn)


async def _ensure_tools():
    global _registry
    if _registry is not None:
        return
    async with _registry_lock:
        if _registry is not None:
            return
        init_tools()


class _LLMAdapter:
    """OpenAI-compatible streaming/non-streaming LLM client."""

    def __init__(self):
        self.base_url = os.environ.get("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        self.model = os.environ.get("LLM_MODEL", "qwen-max")
        if not self.api_key:
            logger.warning("DASHSCOPE_API_KEY 未设置，LLM 调用将失败。请设置环境变量后重启。")

    async def chat(self, messages: list, tools: list | None = None, stream: bool = True,
                    max_retries: int = 3):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 2048,
            "temperature": 0,
            "stream": stream,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        if stream:
            async def stream_gen():
                for attempt in range(max_retries):
                    async with httpx.AsyncClient(timeout=120.0) as client:
                        async with client.stream("POST", f"{self.base_url}/chat/completions",
                                                  headers=headers, json=body) as resp:
                            if resp.status_code == 429:
                                retry_after = int(resp.headers.get("Retry-After", "5"))
                                logger.warning(f"Rate limited (attempt {attempt + 1}/{max_retries}), waiting {retry_after}s")
                                await asyncio.sleep(retry_after)
                                if attempt < max_retries - 1:
                                    continue
                                raise RuntimeError("Rate limited after max retries")
                            resp.raise_for_status()
                            async for line in resp.aiter_lines():
                                if line.startswith("data: "):
                                    data = line[6:]
                                    if data == "[DONE]":
                                        break
                                    yield json.loads(data)
                            return
            return stream_gen()
        else:
            for attempt in range(max_retries):
                async with httpx.AsyncClient(timeout=60.0) as client:
                    resp = await client.post(f"{self.base_url}/chat/completions",
                                              headers=headers, json=body)
                    if resp.status_code == 429:
                        retry_after = int(resp.headers.get("Retry-After", "5"))
                        logger.warning(f"Rate limited (attempt {attempt + 1}/{max_retries}), waiting {retry_after}s")
                        await asyncio.sleep(retry_after)
                        if attempt == max_retries - 1:
                            raise RuntimeError("Rate limited after max retries")
                        continue
                    resp.raise_for_status()
                    return resp.json()


_llm_client: _LLMAdapter | None = None


def _get_llm_client():
    global _llm_client
    if _llm_client is None:
        _llm_client = _LLMAdapter()
    return _llm_client


@router.post("/chat/send")
async def chat_send(req: ChatRequest):
    await _ensure_tools()

    mode = req.mode or classify_intent(req.message)
    strategy = get_prompt_and_strategy(mode)

    session_id = req.session_id
    if session_id:
        messages = _session_mgr.resume_session(session_id)
        if messages is None:
            raise HTTPException(410, "会话已过期，请创建新会话")
    else:
        session_id, messages = _session_mgr.create_session(mode=mode)

    messages.append(AgentMessage.make_user(req.message))
    llm = _get_llm_client()
    tools = _registry.get_tool_descriptions()
    tool_fns = {name: _registry.get_function(name) for name in
                [td["function"]["name"] for td in tools]}

    loop = AgentLoop(llm_client=llm, tools=tools, tool_functions=tool_fns,
                     messages=messages)

    async def event_stream():
        yield sse_event("meta", {"session_id": session_id, "mode": mode})
        async for event_type, data in loop.run_streaming():
            yield sse_event(event_type, data)
        _session_mgr.save_messages(session_id, loop.messages)

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/sessions", response_model=ChatSessionOut)
async def create_session(req: ChatSessionCreate):
    sid, msgs = _session_mgr.create_session(mode=req.mode, user_id=req.user_id)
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


@router.post("/tasks/submit")
async def submit_task(req: TaskSubmitRequest):
    task_id = str(uuid.uuid4())[:8]
    create_task(task_id)
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    t = get_task(task_id)
    if t is None:
        raise HTTPException(404, "任务不存在")
    return TaskStatusOut(task_id=task_id, status=t["status"], progress=t.get("progress", ""), error=t.get("error"))


@router.get("/tasks/download/{filename}")
async def download_task_file(filename: str):
    from pathlib import Path
    from fastapi.responses import FileResponse
    # Sanitize: strip any directory traversal attempts
    safe_name = Path(filename).name
    export_dir = Path("data/exports").resolve()
    file_path = (export_dir / safe_name).resolve()
    if not str(file_path).startswith(str(export_dir)):
        raise HTTPException(404, "文件不存在")
    if not file_path.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(str(file_path), filename=safe_name)
