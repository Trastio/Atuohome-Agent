import pytest
from src.agent.subagent import TodoManager, TodoItem


class TestTodoManager:
    def test_update_creates_items(self):
        mgr = TodoManager()
        mgr.update(["搜索元UP配置", "搜索启源Q05配置", "生成对比摘要"])
        assert len(mgr.todos) == 3
        assert mgr.todos[0].status == "pending"

    def test_max_20_items(self):
        mgr = TodoManager()
        items = [f"任务{i}" for i in range(25)]
        mgr.update(items)
        assert len(mgr.todos) == 20

    def test_only_one_in_progress(self):
        mgr = TodoManager()
        mgr.update(["任务1", "任务2", "任务3"])
        mgr.set_in_progress("0")
        mgr.set_in_progress("1")
        in_progress = [t for t in mgr.todos if t.status == "in_progress"]
        assert len(in_progress) == 1
        assert in_progress[0].id == "1"

    def test_render_shows_progress(self):
        mgr = TodoManager()
        mgr.update(["搜索配置", "对比差异"])
        mgr.set_in_progress("0")
        rendered = mgr.render()
        assert ">" in rendered
        assert "0/2" in rendered

    def test_nag_reminder_counter(self):
        mgr = TodoManager()
        assert mgr.rounds_since_todo == 0
        mgr.update(["task1"])
        assert mgr.rounds_since_todo == 0

    def test_complete_item(self):
        mgr = TodoManager()
        mgr.update(["task1", "task2"])
        mgr.set_in_progress("0")
        mgr.complete("0")
        assert mgr.todos[0].status == "completed"
        assert mgr.rounds_since_todo == 0
