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


from unittest.mock import AsyncMock, patch
from src.agent.loop import AgentLoop


class TestAgentLoop:
    @pytest.mark.asyncio
    async def test_text_response_returns_directly(self):
        """When LLM returns text without tool calls, loop ends immediately."""
        mock_llm = AsyncMock()
        mock_llm.chat = AsyncMock(return_value={
            "choices": [{"message": {"role": "assistant", "content": "您好，有什么可以帮您？"}}]
        })

        loop = AgentLoop(llm_client=mock_llm, tools=[])
        loop.add_user_message("你好")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert "帮您" in final_msg["content"]
        assert mock_llm.chat.call_count == 1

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
        mock_llm.chat = mock_chat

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
        mock_llm.chat = mock_chat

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
