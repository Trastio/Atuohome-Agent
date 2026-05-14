import pytest
from pathlib import Path


class TestModeDeprecation:
    def test_same_question_no_mode_lock(self):
        from src.agent.prompts import get_prompt, UNIFIED_SYSTEM_PROMPT
        assert get_prompt("chat") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt("compare") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt("decision") == UNIFIED_SYSTEM_PROMPT

    def test_classify_intent_removed(self):
        import importlib
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("src.agent.router")


class TestComponentIsolation:
    def test_skill_loader_independent(self, tmp_path):
        (tmp_path / "test").mkdir()
        (tmp_path / "test" / "SKILL.md").write_text(
            "---\nname: test\ndescription: test\ntags: []\n---\n\nbody",
            encoding="utf-8",
        )
        from src.agent.skills import SkillLoader
        loader = SkillLoader(skills_dir=str(tmp_path))
        assert "test" in loader.skills

    @pytest.mark.asyncio
    async def test_task_manager_independent(self, tmp_path):
        from src.agent.task_manager import TaskManager
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="test")
        assert task.id == 1

    def test_background_manager_independent(self):
        from src.agent.background import BackgroundManager
        mgr = BackgroundManager(concurrency=1, persist=False)
        assert mgr is not None

    def test_compression_independent(self):
        from src.agent.compression import MainAgentCompression
        strategy = MainAgentCompression()
        result = strategy.micro_compact([{"role": "system", "content": "test"}])
        assert len(result) == 1


class TestAllToolsRegistered:
    def test_init_tools_registers_everything(self):
        from src.api.chat_routes import init_tools
        import src.api.chat_routes as mod
        old = mod._registry
        try:
            init_tools()
            assert mod._registry is not None
            tool_names = [td["function"]["name"] for td in mod._registry.get_all_descriptions()]
            assert "search_cars" in tool_names
            assert "load_skill" in tool_names
            assert "create_task" in tool_names
            assert "background_run" in tool_names
            assert "spawn_subagent" in tool_names
        finally:
            mod._registry = old
