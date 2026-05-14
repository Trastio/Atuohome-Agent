import pytest
from src.agent.prompts import get_prompt, UNIFIED_SYSTEM_PROMPT


class TestClassifyIntentRemoved:
    """Router module has been removed. Intent classification is now handled by the LLM."""

    def test_no_router_module_exists(self):
        """Verify router.py was removed — import should fail."""
        import importlib
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("src.agent.router")


class TestUnifiedPrompt:
    def test_get_prompt_returns_unified_regardless_of_mode(self):
        for mode in ["chat", "compare", "decision", "market_analysis", "unknown", None]:
            prompt = get_prompt(mode)
            assert prompt == UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_contains_all_capabilities(self):
        capabilities = ["搜索", "对比", "分析", "推荐", "报告"]
        for cap in capabilities:
            assert cap in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_does_not_lock_mode(self):
        lock_phrases = ["你是一个对比专家", "你是一个决策顾问", "你是一个市场研究分析师", "购车顾问"]
        for phrase in lock_phrases:
            assert phrase not in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_role_is_broad(self):
        assert "汽车之家智能助手" in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_mentions_all_tools(self):
        tools = [
            "search_cars", "get_config", "compare_configs",
            "fetch_reviews", "get_review_analysis", "elicit_preferences",
            "score_models", "generate_report", "load_skill",
            "spawn_subagent", "create_task", "background_run",
            "compact_conversation",
        ]
        for tool in tools:
            assert tool in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_mentions_all_existing_tools(self):
        tools = [
            "get_trims", "get_model_detail", "get_model_generations",
            "get_similar_models", "search_news", "get_dealer_price",
            "explain_decision", "search_reviews", "get_sales_data",
            "get_review_trends", "get_competitive_matrix", "export_data",
        ]
        for tool in tools:
            assert tool in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_has_async_review_note(self):
        assert "异步" in UNIFIED_SYSTEM_PROMPT or "采集" in UNIFIED_SYSTEM_PROMPT
        assert "collecting" in UNIFIED_SYSTEM_PROMPT
        assert "extracting_tags" in UNIFIED_SYSTEM_PROMPT
