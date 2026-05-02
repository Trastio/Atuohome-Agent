import json
import asyncio
import logging
from typing import Optional, Callable, Awaitable
from src.agent.types import ToolCall, ToolResult, AgentMessage

logger = logging.getLogger(__name__)

MAX_LOOP = 10
TOOL_TIMEOUT = 60.0


class AgentLoop:
    def __init__(self, llm_client, tools: list[dict],
                 tool_functions: Optional[dict[str, Callable[..., Awaitable[dict]]]] = None,
                 system_prompt: Optional[str] = None,
                 messages: Optional[list[dict]] = None):
        self.llm = llm_client
        self.tools = tools
        self.tool_fns = tool_functions or {}
        self.system_prompt = system_prompt
        self.messages: list[dict] = messages if messages is not None else []
        if not self.messages and system_prompt:
            self.messages.append(AgentMessage.make_system(system_prompt))

    def add_user_message(self, text: str):
        self.messages.append(AgentMessage.make_user(text))

    async def run(self) -> dict:
        """Non-streaming run: returns final assistant message dict. Used by tests/batch."""
        loop_count = 0
        while loop_count < MAX_LOOP:
            loop_count += 1
            response = await self.llm.chat_nonstream(
                messages=self.messages,
                tools=self.tools if self.tools else None,
            )
            choice = response["choices"][0]["message"]

            if choice.get("content") and not choice.get("tool_calls"):
                self.messages.append(AgentMessage.make_assistant(choice["content"]))
                return AgentMessage.make_assistant(choice["content"])

            if choice.get("tool_calls"):
                tool_calls = [
                    ToolCall(id=tc["id"], name=tc["function"]["name"],
                             arguments=tc["function"]["arguments"])
                    for tc in choice["tool_calls"]
                ]
                self.messages.append(AgentMessage.make_assistant_with_tools(tool_calls))

                for tc in tool_calls:
                    result = await self._execute_tool(tc)
                    self.messages.append(AgentMessage.make_tool_result(result))
            else:
                break

        return AgentMessage.make_assistant("抱歉，处理超时，请简化问题重试。")

    async def run_streaming(self):
        """Async generator yielding (event_type, data) tuples for SSE streaming."""
        loop_count = 0
        while loop_count < MAX_LOOP:
            loop_count += 1
            response_stream = self.llm.chat_stream(
                messages=self.messages,
                tools=self.tools if self.tools else None,
            )

            content_chunks = []
            tool_calls: dict[int, dict] = {}
            finish = None

            async for chunk in response_stream:
                delta = chunk["choices"][0].get("delta", {})
                finish = chunk["choices"][0].get("finish_reason")

                if delta.get("content"):
                    content_chunks.append(delta["content"])
                    yield ("text", {"content": delta["content"]})

                if delta.get("tool_calls"):
                    for tc_delta in delta["tool_calls"]:
                        idx = tc_delta.get("index", 0)
                        if idx not in tool_calls:
                            tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                        if tc_delta.get("id"):
                            tool_calls[idx]["id"] += tc_delta["id"]
                        fn = tc_delta.get("function", {})
                        tool_calls[idx]["name"] += fn.get("name") or ""
                        tool_calls[idx]["arguments"] += fn.get("arguments") or ""

            if finish == "stop" and not tool_calls:
                content = "".join(content_chunks)
                self.messages.append(AgentMessage.make_assistant(content))
                yield ("done", {})
                return

            if tool_calls:
                tcs = [ToolCall(id=t["id"], name=t["name"], arguments=t["arguments"])
                       for t in tool_calls.values()]
                self.messages.append(AgentMessage.make_assistant_with_tools(tcs))

                for tc in tcs:
                    yield ("tool_call", {"name": tc.name, "args": tc.arguments})
                    result = await self._execute_tool(tc)
                    self.messages.append(AgentMessage.make_tool_result(result))
                    if result.is_error:
                        yield ("tool_result", {"name": tc.name, "error": result.error})
                    else:
                        yield ("tool_result", {"name": tc.name, "ok": True})

        yield ("error", {"message": "达到最大循环次数"})

    async def _execute_tool(self, tc: ToolCall) -> ToolResult:
        fn = self.tool_fns.get(tc.name)
        if fn is None:
            return ToolResult(tool_call_id=tc.id, name=tc.name,
                              error=f"工具 '{tc.name}' 不存在")

        try:
            args = json.loads(tc.arguments)
        except json.JSONDecodeError as e:
            return ToolResult(tool_call_id=tc.id, name=tc.name,
                              error=f"参数 JSON 解析失败: {e}")

        from src.tools.params import validate_params
        td = next((t for t in self.tools if t["function"]["name"] == tc.name), None)
        if td:
            valid, err_msg = validate_params(args, td["function"].get("parameters", {}))
            if not valid:
                return ToolResult(tool_call_id=tc.id, name=tc.name, error=err_msg)

        try:
            output = await asyncio.wait_for(fn(**args), timeout=TOOL_TIMEOUT)
            content = json.dumps(output, ensure_ascii=False)
            return ToolResult(tool_call_id=tc.id, name=tc.name, content=content)
        except asyncio.TimeoutError:
            return ToolResult(tool_call_id=tc.id, name=tc.name,
                              error=f"工具执行超时（{TOOL_TIMEOUT:.0f}秒）")
        except Exception as e:
            logger.warning(f"Tool {tc.name} error: {e}")
            return ToolResult(tool_call_id=tc.id, name=tc.name, error=str(e))
