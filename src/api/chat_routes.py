import uuid
import os
import json
import logging
import asyncio
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from src.api.schemas import ChatRequest, ChatSessionCreate, ChatSessionOut, TaskSubmitRequest, TaskStatusOut
from src.agent.types import ToolCall, ToolResult, AgentMessage
from src.agent.router import classify_intent, get_prompt_and_strategy
from src.agent.sse import sse_event
from src.conversation.manager import SessionManager
from src.tools.registry import ToolRegistry
from src.storage.db import get_session
from src.models.orm import Conversation

router = APIRouter()
logger = logging.getLogger(__name__)
_task_store: dict[str, dict] = {}
_registry: ToolRegistry | None = None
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


def _get_llm_client():
    class LLMAdapter:
        def __init__(self):
            self.base_url = os.environ.get("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
            self.api_key = os.environ.get("DASHSCOPE_API_KEY", "")
            self.model = os.environ.get("LLM_MODEL", "qwen-max")

        async def chat(self, messages: list, tools: list | None = None, stream: bool = True):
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
                    async with httpx.AsyncClient(timeout=120.0) as client:
                        async with client.stream("POST", f"{self.base_url}/chat/completions",
                                                  headers=headers, json=body) as resp:
                            if resp.status_code == 429:
                                retry_after = int(resp.headers.get("Retry-After", "5"))
                                logger.warning(f"Rate limited, waiting {retry_after}s")
                                await asyncio.sleep(retry_after)
                            resp.raise_for_status()
                            async for line in resp.aiter_lines():
                                if line.startswith("data: "):
                                    data = line[6:]
                                    if data == "[DONE]":
                                        break
                                    yield json.loads(data)
                return stream_gen()
            else:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    resp = await client.post(f"{self.base_url}/chat/completions",
                                              headers=headers, json=body)
                    if resp.status_code == 429:
                        retry_after = int(resp.headers.get("Retry-After", "5"))
                        await asyncio.sleep(retry_after)
                        resp = await client.post(f"{self.base_url}/chat/completions",
                                                   headers=headers, json=body)
                    resp.raise_for_status()
                    return resp.json()

    return LLMAdapter()


@router.post("/chat/send")
async def chat_send(req: ChatRequest):
    if _registry is None:
        init_tools()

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

    async def event_stream():
        yield sse_event("meta", {"session_id": session_id, "mode": mode})

        loop_count = 0
        while loop_count < 10:
            loop_count += 1
            response = await llm.chat(messages=messages, tools=tools, stream=True)

            content_chunks = []
            tool_calls: dict[int, dict] = {}

            async for chunk in response:
                delta = chunk["choices"][0].get("delta", {})
                finish = chunk["choices"][0].get("finish_reason")

                if delta.get("content"):
                    content_chunks.append(delta["content"])
                    yield sse_event("text", {"content": delta["content"]})

                if delta.get("tool_calls"):
                    for tc in delta["tool_calls"]:
                        idx = tc.get("index", 0)
                        if idx not in tool_calls:
                            tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                        if tc.get("id"):
                            tool_calls[idx]["id"] += tc["id"]
                        fn = tc.get("function", {})
                        tool_calls[idx]["name"] += fn.get("name", "")
                        tool_calls[idx]["arguments"] += fn.get("arguments", "")

            if finish == "stop" and not tool_calls:
                content = "".join(content_chunks)
                messages.append(AgentMessage.make_assistant(content))
                _session_mgr.save_messages(session_id, messages)
                yield sse_event("done", {})
                return

            if tool_calls:
                tcs = [ToolCall(id=t["id"], name=t["name"], arguments=t["arguments"])
                       for t in tool_calls.values()]
                messages.append(AgentMessage.make_assistant_with_tools(tcs))

                for tc in tcs:
                    yield sse_event("tool_call", {"name": tc.name, "args": tc.arguments})
                    fn = tool_fns.get(tc.name)
                    if fn:
                        try:
                            args = json.loads(tc.arguments)
                            from src.tools.params import validate_params
                            td = next((t for t in tools if t["function"]["name"] == tc.name), None)
                            if td:
                                valid, err_msg = validate_params(args, td["function"].get("parameters", {}))
                                if not valid:
                                    result = ToolResult(tool_call_id=tc.id, name=tc.name, error=err_msg)
                                    messages.append(AgentMessage.make_tool_result(result))
                                    yield sse_event("tool_result", {"name": tc.name, "error": result.error})
                                    continue
                            output = await asyncio.wait_for(fn(**args), timeout=60.0)
                            content = json.dumps(output, ensure_ascii=False)
                            result = ToolResult(tool_call_id=tc.id, name=tc.name, content=content)
                        except asyncio.TimeoutError:
                            result = ToolResult(tool_call_id=tc.id, name=tc.name,
                                               error="工具执行超时（60秒）")
                        except Exception as e:
                            result = ToolResult(tool_call_id=tc.id, name=tc.name, error=str(e))
                    else:
                        result = ToolResult(tool_call_id=tc.id, name=tc.name,
                                           error=f"工具 '{tc.name}' 不存在")
                    messages.append(AgentMessage.make_tool_result(result))
                    if result.is_error:
                        yield sse_event("tool_result", {"name": tc.name, "error": result.error})
                    else:
                        yield sse_event("tool_result", {"name": tc.name, "ok": True})

        yield sse_event("error", {"message": "达到最大循环次数"})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/sessions", response_model=ChatSessionOut)
async def create_session(req: ChatSessionCreate):
    sid, msgs = _session_mgr.create_session(mode=req.mode, user_id=req.user_id)
    return ChatSessionOut(session_id=sid, created_at="", message_count=len(msgs))


@router.get("/chat/sessions/{session_id}")
async def get_session_info(session_id: str):
    session = get_session()
    conv = session.query(Conversation).filter_by(session_id=session_id).first()
    session.close()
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
    _task_store[task_id] = {"status": "pending", "progress": "", "error": None}
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    if task_id not in _task_store:
        raise HTTPException(404, "任务不存在")
    t = _task_store[task_id]
    return TaskStatusOut(task_id=task_id, status=t["status"], progress=t.get("progress", ""), error=t.get("error"))


@router.get("/tasks/download/{filename}")
async def download_task_file(filename: str):
    from fastapi.responses import FileResponse
    path = f"data/exports/{filename}"
    if not os.path.exists(path):
        raise HTTPException(404, "文件不存在")
    return FileResponse(path, filename=filename)
