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
