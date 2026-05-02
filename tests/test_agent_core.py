import pytest
from dataclasses import asdict
from src.agent.types import ToolCall, ToolResult, AgentMessage


class TestToolTypes:
    def test_tool_call_from_dict(self):
        tc = ToolCall(
            id="call_1",
            name="search_cars",
            arguments='{"price_max": 150000}',
        )
        assert tc.id == "call_1"
        assert tc.name == "search_cars"

    def test_tool_result_format(self):
        tr = ToolResult(
            tool_call_id="call_1",
            name="search_cars",
            content='{"models": [{"name": "元UP", "price": 79800}]}',
        )
        assert tr.tool_call_id == "call_1"
        assert "元UP" in tr.content

    def test_tool_result_error(self):
        tr = ToolResult(
            tool_call_id="call_2",
            name="get_config",
            error="403 Forbidden",
        )
        assert tr.is_error is True

    def test_agent_message_roles(self):
        assert AgentMessage.make_user("hello")["role"] == "user"
        assert AgentMessage.make_assistant("hi")["role"] == "assistant"
        call = ToolCall(id="c1", name="f", arguments="{}")
        assert AgentMessage.make_assistant_with_tools([call])["role"] == "assistant"
        result = ToolResult(tool_call_id="c1", name="f", content="ok")
        assert AgentMessage.make_tool_result(result)["role"] == "tool"


from unittest.mock import AsyncMock, MagicMock, patch
from src.agent.loop import AgentLoop


class TestAgentLoop:
    @pytest.mark.asyncio
    async def test_text_response_returns_directly(self):
        """When LLM returns text without tool calls, loop ends immediately."""
        mock_llm = AsyncMock()
        mock_llm.chat_nonstream = AsyncMock(return_value={
            "choices": [{"message": {"role": "assistant", "content": "您好，有什么可以帮您？"}}]
        })

        loop = AgentLoop(llm_client=mock_llm, tools=[])
        loop.add_user_message("你好")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert "帮您" in final_msg["content"]
        assert mock_llm.chat_nonstream.call_count == 1

    @pytest.mark.asyncio
    async def test_tool_call_loop_executes_and_continues(self):
        """When LLM returns tool call, execute tool, feed result back, continue."""
        call_count = [0]

        async def mock_chat(messages, tools=None):
            call_count[0] += 1
            if call_count[0] == 1:
                return {
                    "choices": [{"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "search_cars", "arguments": '{"keyword": "元UP"}'},
                        }],
                    }}]
                }
            else:
                return {
                    "choices": [{"message": {"role": "assistant", "content": "找到元UP，续航401km"}}]
                }

        mock_llm = AsyncMock()
        mock_llm.chat_nonstream = mock_chat

        async def search_cars_impl(keyword: str) -> dict:
            return {"models": [{"name": "元UP", "price": 79800}]}

        tools = [
            {"type": "function", "function": {
                "name": "search_cars",
                "description": "搜索车型",
                "parameters": {"type": "object", "properties": {"keyword": {"type": "string"}}},
            }}
        ]

        tool_fns = {"search_cars": search_cars_impl}

        loop = AgentLoop(llm_client=mock_llm, tools=tools, tool_functions=tool_fns)
        loop.add_user_message("元UP续航多少")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert "元UP" in final_msg["content"]
        assert call_count[0] == 2

    @pytest.mark.asyncio
    async def test_tool_error_triggers_retry_once(self):
        """Tool failure → feed error to LLM → LLM gets one chance to recover."""
        call_count = [0]

        async def mock_chat(messages, tools=None):
            call_count[0] += 1
            if call_count[0] == 1:
                return {
                    "choices": [{"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_1", "type": "function",
                            "function": {"name": "get_config", "arguments": '{"model_id": "bad_id"}'},
                        }],
                    }}]
                }
            else:
                return {"choices": [{"message": {"role": "assistant", "content": "抱歉，无法找到该车型"}}]}

        mock_llm = AsyncMock()
        mock_llm.chat_nonstream = mock_chat

        async def get_config_impl(model_id: str) -> dict:
            return {"error": "车型不存在"}

        tools = [{"type": "function", "function": {
            "name": "get_config", "description": "获取配置",
            "parameters": {"type": "object", "properties": {"model_id": {"type": "string"}}},
        }}]

        loop = AgentLoop(llm_client=mock_llm, tools=tools, tool_functions={"get_config": get_config_impl})
        loop.add_user_message("查配置")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert call_count[0] == 2  # tool returned error → LLM retried


class TestAgentLoopStreaming:
    """Tests for run_streaming() — the production SSE code path."""

    async def _stream_chunks(self, chunks: list[dict]):
        for c in chunks:
            yield c

    @pytest.mark.asyncio
    async def test_text_streaming(self):
        """Text-only response yields text chunks then done event."""
        mock_llm = AsyncMock()

        async def stream_gen():
            for chunk in [
                {"choices": [{"delta": {"content": "您好"}, "finish_reason": None}]},
                {"choices": [{"delta": {"content": "，有什么可以帮您？"}, "finish_reason": "stop"}]},
            ]:
                yield chunk

        mock_llm.chat_stream = MagicMock(return_value=stream_gen())

        loop = AgentLoop(llm_client=mock_llm, tools=[])
        loop.add_user_message("你好")

        events = []
        async for event_type, data in loop.run_streaming():
            events.append((event_type, data))

        texts = [d["content"] for t, d in events if t == "text"]
        assert "".join(texts) == "您好，有什么可以帮您？"
        assert events[-1] == ("done", {})
        assert mock_llm.chat_stream.call_count == 1

    @pytest.mark.asyncio
    async def test_tool_call_streaming(self):
        """Tool call yields tool_call event, executes, yields tool_result, continues."""
        call_count = [0]

        async def stream_gen():
            call_count[0] += 1
            if call_count[0] == 1:
                for chunk in [
                    {"choices": [{"delta": {"tool_calls": [
                        {"index": 0, "id": "call_1", "function": {"name": "search_cars", "arguments": ""}}
                    ]}, "finish_reason": None}]},
                    {"choices": [{"delta": {"tool_calls": [
                        {"index": 0, "function": {"arguments": '{"keyword": "元UP"}'}}
                    ]}, "finish_reason": "stop"}]},
                ]:
                    yield chunk
            else:
                yield {"choices": [{"delta": {"content": "找到元UP，续航401km"}, "finish_reason": "stop"}]}

        mock_llm = AsyncMock()
        mock_llm.chat_stream = MagicMock(side_effect=lambda **kwargs: stream_gen())

        async def search_cars_impl(keyword: str) -> dict:
            return {"models": [{"name": "元UP", "price": 79800}]}

        tools = [{"type": "function", "function": {
            "name": "search_cars", "description": "搜索车型",
            "parameters": {"type": "object", "properties": {"keyword": {"type": "string"}}},
        }}]

        loop = AgentLoop(llm_client=mock_llm, tools=tools,
                         tool_functions={"search_cars": search_cars_impl})
        loop.add_user_message("元UP怎么样")

        events = []
        async for event_type, data in loop.run_streaming():
            events.append((event_type, data))

        assert any(e[0] == "tool_call" for e in events)
        assert any(e[0] == "tool_result" for e in events)
        texts = [d["content"] for t, d in events if t == "text"]
        assert "元UP" in "".join(texts)
        assert events[-1] == ("done", {})
        assert call_count[0] == 2

    @pytest.mark.asyncio
    async def test_tool_error_streaming(self):
        """Tool failure yields error tool_result, LLM gets a chance to recover."""
        call_count = [0]

        async def stream_gen():
            call_count[0] += 1
            if call_count[0] == 1:
                yield {"choices": [{"delta": {"tool_calls": [
                    {"index": 0, "id": "call_1", "function": {"name": "get_config", "arguments": '{"model_id": "bad"}'}}
                ]}, "finish_reason": "stop"}]}
            else:
                yield {"choices": [{"delta": {"content": "抱歉，无法找到该车型"}, "finish_reason": "stop"}]}

        mock_llm = AsyncMock()
        mock_llm.chat_stream = MagicMock(side_effect=lambda **kwargs: stream_gen())

        async def get_config_impl(model_id: str) -> dict:
            raise ValueError("车型不存在")

        tools = [{"type": "function", "function": {
            "name": "get_config", "description": "获取配置",
            "parameters": {"type": "object", "properties": {"model_id": {"type": "string"}}},
        }}]

        loop = AgentLoop(llm_client=mock_llm, tools=tools,
                         tool_functions={"get_config": get_config_impl})
        loop.add_user_message("查配置")

        events = []
        async for event_type, data in loop.run_streaming():
            events.append((event_type, data))

        tool_results = [d for t, d in events if t == "tool_result"]
        assert any("error" in d for d in tool_results)
        assert call_count[0] == 2

    @pytest.mark.asyncio
    async def test_preloaded_messages(self):
        """AgentLoop with preloaded messages skips system prompt injection."""
        mock_llm = AsyncMock()

        async def stream_gen():
            yield {"choices": [{"delta": {"content": "好的"}, "finish_reason": "stop"}]}

        mock_llm.chat_stream = MagicMock(return_value=stream_gen())

        preloaded = [
            {"role": "system", "content": "你是汽车顾问"},
            {"role": "user", "content": "推荐SUV"},
        ]
        loop = AgentLoop(llm_client=mock_llm, tools=[], messages=preloaded)

        events = []
        async for event_type, data in loop.run_streaming():
            events.append((event_type, data))

        assert events[-1] == ("done", {})
        # system prompt should be preserved
        assert loop.messages[0]["role"] == "system"


from src.agent.sse import sse_event


class TestSSE:
    def test_text_event(self):
        event = sse_event("text", {"content": "你好"})
        assert event.startswith("event: text\n")
        assert "你好" in event

    def test_tool_call_event(self):
        event = sse_event("tool_call", {"name": "search_cars", "args": {"keyword": "元UP"}})
        assert "event: tool_call" in event
        assert "search_cars" in event
        assert "元UP" in event

    def test_error_event(self):
        event = sse_event("error", {"message": "请求超时"})
        assert "event: error" in event
        assert "请求超时" in event

    def test_done_event(self):
        event = sse_event("done", {})
        assert "event: done" in event
        assert "[DONE]" in event
