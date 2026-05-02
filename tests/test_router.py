import pytest
from src.agent.router import classify_intent, get_prompt_and_strategy


class TestIntentClassifier:
    def test_compare_keywords(self):
        assert classify_intent("元UP活力版和智驾版有什么区别") == "compare"
        assert classify_intent("元UP跟启源Q05哪个好") == "compare"
        assert classify_intent("对比一下这两款车") == "compare"

    def test_decision_keywords(self):
        assert classify_intent("15万买什么车好") == "decision"
        assert classify_intent("帮我推荐一款纯电SUV") == "decision"
        assert classify_intent("元UP和启源Q05怎么选") == "decision"

    def test_market_analysis_keywords(self):
        assert classify_intent("分析15-20万纯电SUV市场") == "market_analysis"
        assert classify_intent("采集元UP全部口碑并生成报告") == "market_analysis"
        assert classify_intent("生成SUV市场研究报告") == "market_analysis"

    def test_default_chat(self):
        assert classify_intent("元UP续航多少") == "chat"
        assert classify_intent("你好") == "chat"
        assert classify_intent("这车安全配置怎么样") == "chat"


class TestRouter:
    def test_get_prompt_for_mode(self):
        prompt = get_prompt_and_strategy("compare")
        assert "对比专家" in prompt["system"]
        assert prompt["mode"] == "compare"

    def test_default_mode(self):
        prompt = get_prompt_and_strategy("unknown")
        assert "购车顾问" in prompt["system"]
        assert prompt["mode"] == "chat"
