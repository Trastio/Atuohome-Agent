import pytest
from src.agent.compression import (
    MainAgentCompression, SubagentCompression, compress_messages,
    _fix_message_pairs,
)
from src.agent.types import AgentMessage, ToolCall, ToolResult


def _make_messages(n_tools: int = 0, tool_result_size: int = 100) -> list[dict]:
    msgs = [AgentMessage.make_system("你是汽车顾问")]
    msgs.append(AgentMessage.make_user("你好"))
    msgs.append(AgentMessage.make_assistant("你好，有什么可以帮您？"))
    for i in range(n_tools):
        msgs.append(AgentMessage.make_user(f"查查第{i}个配置"))
        msgs.append(AgentMessage.make_assistant_with_tools([
            ToolCall(id=f"call_{i}", name="get_config", arguments='{"model_id": "test"}')
        ]))
        msgs.append(AgentMessage.make_tool_result(
            ToolResult(tool_call_id=f"call_{i}", name="get_config",
                       content="x" * tool_result_size)
        ))
    return msgs


class TestMainAgentMicroCompact:
    def test_replaces_old_large_tool_results(self):
        msgs = _make_messages(n_tools=8, tool_result_size=600)
        strategy = MainAgentCompression(micro_keep_recent=5, micro_min_length=500)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        full_count = sum(1 for m in tool_msgs if "now compacted" not in m.get("content", ""))
        assert full_count <= 5

    def test_preserves_system_and_recent(self):
        msgs = _make_messages(n_tools=3, tool_result_size=600)
        strategy = MainAgentCompression()
        result = strategy.micro_compact(msgs)
        assert result[0]["role"] == "system"
        assert result[-1]["role"] == "tool"

    def test_short_results_unchanged(self):
        msgs = _make_messages(n_tools=3, tool_result_size=200)
        strategy = MainAgentCompression(micro_min_length=500)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        assert all("now compacted" not in m.get("content", "") for m in tool_msgs)

    def test_does_not_mutate_original(self):
        msgs = _make_messages(n_tools=5, tool_result_size=600)
        original_content = msgs[-1]["content"]
        strategy = MainAgentCompression(micro_keep_recent=2, micro_min_length=500)
        strategy.micro_compact(msgs)
        assert msgs[-1]["content"] == original_content

    def test_compacted_content_includes_tool_name(self):
        msgs = _make_messages(n_tools=3, tool_result_size=600)
        strategy = MainAgentCompression(micro_keep_recent=1, micro_min_length=500)
        result = strategy.micro_compact(msgs)
        compacted = [m for m in result if m.get("role") == "tool" and "now compacted" in m.get("content", "")]
        assert any("get_config" in m["content"] for m in compacted)


class TestMainAgentAutoCompact:
    @pytest.mark.asyncio
    async def test_keeps_system_plus_recent(self):
        msgs = _make_messages(n_tools=8)
        strategy = MainAgentCompression(auto_keep_recent=5)
        result = await strategy.auto_compact(msgs)
        assert result[0]["role"] == "system"
        assert len(result) <= 7  # system + summary + 5 recent

    def test_should_auto_compact_above_threshold(self):
        msgs = [{"role": "user", "content": "x" * 1000}] * 500
        strategy = MainAgentCompression(auto_threshold_chars=100_000)
        assert strategy.should_auto_compact(msgs) is True

    def test_should_not_auto_compact_below_threshold(self):
        msgs = _make_messages(n_tools=2)
        strategy = MainAgentCompression(auto_threshold_chars=999_999)
        assert strategy.should_auto_compact(msgs) is False

    @pytest.mark.asyncio
    async def test_no_summary_without_llm(self):
        msgs = _make_messages(n_tools=8)
        strategy = MainAgentCompression(auto_keep_recent=5, llm_client=None)
        result = await strategy.auto_compact(msgs)
        summary_msgs = [m for m in result if m.get("content") and "对话摘要" in m.get("content", "")]
        assert len(summary_msgs) == 0  # no LLM → no summary


class TestSubagentMicroCompact:
    def test_keeps_only_2_recent(self):
        msgs = _make_messages(n_tools=5, tool_result_size=400)
        strategy = SubagentCompression(micro_keep_recent=2, micro_min_length=300)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        full_count = sum(1 for m in tool_msgs if "[Previous result:" not in m.get("content", ""))
        assert full_count <= 2


class TestSubagentAutoCompact:
    @pytest.mark.asyncio
    async def test_truncates_to_keep_last(self):
        msgs = _make_messages(n_tools=5)
        strategy = SubagentCompression(auto_max_messages=8, auto_keep_last=4)
        result = await strategy.auto_compact(msgs)
        assert len(result) <= 5  # system + keep_last(4)
        assert result[0]["role"] == "system"

    def test_should_auto_compact_by_message_count(self):
        msgs = _make_messages(n_tools=5)
        strategy = SubagentCompression(auto_max_messages=8, auto_keep_last=4)
        assert strategy.should_auto_compact(msgs) is True

    def test_should_not_auto_compact_short(self):
        msgs = _make_messages(n_tools=1)
        strategy = SubagentCompression(auto_max_messages=8, auto_keep_last=4)
        assert strategy.should_auto_compact(msgs) is False


class TestFixMessagePairs:
    def test_removes_orphan_tool_results(self):
        msgs = [
            AgentMessage.make_system("sys"),
            AgentMessage.make_tool_result(
                ToolResult(tool_call_id="orphan_1", name="ghost", content="lost")
            ),
            AgentMessage.make_user("hello"),
        ]
        result = _fix_message_pairs(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        assert len(tool_msgs) == 0

    def test_keeps_paired_tool_results(self):
        msgs = [
            AgentMessage.make_system("sys"),
            AgentMessage.make_assistant_with_tools([
                ToolCall(id="call_1", name="search", arguments='{}')
            ]),
            AgentMessage.make_tool_result(
                ToolResult(tool_call_id="call_1", name="search", content="ok")
            ),
        ]
        result = _fix_message_pairs(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        assert len(tool_msgs) == 1

    def test_multi_tool_partial_survival(self):
        msgs = [
            AgentMessage.make_system("sys"),
            AgentMessage.make_assistant_with_tools([
                ToolCall(id="call_a", name="search", arguments='{}'),
                ToolCall(id="call_b", name="get_config", arguments='{}'),
                ToolCall(id="call_c", name="compare", arguments='{}'),
            ]),
            AgentMessage.make_tool_result(
                ToolResult(tool_call_id="call_b", name="get_config", content="result_b")
            ),
        ]
        result = _fix_message_pairs(msgs)
        assistants = [m for m in result if m.get("role") == "assistant"]
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        assert len(assistants) == 1
        assert len(tool_msgs) == 1

    def test_cascade_orphan_cleanup(self):
        msgs = [
            AgentMessage.make_system("sys"),
            AgentMessage.make_assistant_with_tools([
                ToolCall(id="orphan_call", name="ghost", arguments='{}')
            ]),
            AgentMessage.make_user("hello"),
        ]
        result = _fix_message_pairs(msgs)
        assistants = [m for m in result if m.get("role") == "assistant" and m.get("tool_calls")]
        assert len(assistants) == 0


class TestCompressMessages:
    @pytest.mark.asyncio
    async def test_only_micro_when_below_auto_threshold(self):
        msgs = _make_messages(n_tools=3, tool_result_size=600)
        strategy = MainAgentCompression(micro_keep_recent=5, micro_min_length=500,
                                        auto_threshold_chars=999_999)
        result = await compress_messages(msgs, strategy)
        assert result[0]["role"] == "system"

    @pytest.mark.asyncio
    async def test_auto_triggers_when_above_threshold(self):
        msgs = [{"role": "user", "content": "x" * 1000}] * 500
        strategy = MainAgentCompression(auto_threshold_chars=100_000, auto_keep_recent=10)
        result = await compress_messages(msgs, strategy)
        assert len(result) <= 12  # system + summary + 10 recent
