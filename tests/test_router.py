import pytest
from src.agent.router import get_prompt as router_get_prompt, classify_intent
from src.agent.prompts import UNIFIED_SYSTEM_PROMPT


class TestRouterDeprecation:
    def test_classify_intent_returns_unified(self):
        assert classify_intent("元UP和启源Q05哪个好") == "unified"
        assert classify_intent("15万买什么车好") == "unified"
        assert classify_intent("分析市场趋势") == "unified"
        assert classify_intent("你好") == "unified"

    def test_router_get_prompt_returns_unified(self):
        assert router_get_prompt("chat") == UNIFIED_SYSTEM_PROMPT
        assert router_get_prompt("compare") == UNIFIED_SYSTEM_PROMPT
        assert router_get_prompt("decision") == UNIFIED_SYSTEM_PROMPT
        assert router_get_prompt("unknown") == UNIFIED_SYSTEM_PROMPT

    def test_router_get_prompt_none_mode(self):
        assert router_get_prompt(None) == UNIFIED_SYSTEM_PROMPT
