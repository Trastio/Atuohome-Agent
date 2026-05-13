import pytest
import tempfile
import time
from pathlib import Path
from src.agent.task_manager import TaskManager, Task


class TestTaskCRUD:
    def test_create_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="15万纯电SUV分析", priority="high")
        assert task.id == 1
        assert task.subject == "15万纯电SUV分析"
        assert task.status == "pending"
        assert task.priority == "high"

    def test_create_task_persists(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        mgr.create(subject="test task")
        files = list(tmp_path.glob("task_*.json"))
        assert len(files) == 1

    def test_get_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        created = mgr.create(subject="get test")
        fetched = mgr.get(created.id)
        assert fetched.subject == "get test"

    def test_list_tasks_sorted_by_priority(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        mgr.create(subject="low task", priority="low")
        mgr.create(subject="high task", priority="high")
        mgr.create(subject="medium task", priority="medium")
        tasks = mgr.list_tasks()
        assert tasks[0].priority == "high"
        assert tasks[1].priority == "medium"
        assert tasks[2].priority == "low"

    def test_update_task_status(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="update test")
        updated = mgr.update(task.id, status="in_progress")
        assert updated.status == "in_progress"

    def test_update_completed_unlocks_dependencies(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = mgr.create(subject="搜索")
        t2 = mgr.create(subject="对比", blocked_by=[t1.id])
        assert mgr.get(t2.id).blocked_by == [t1.id]
        mgr.update(t1.id, status="completed")
        assert mgr.get(t2.id).blocked_by == []

    def test_cancel_cascades_to_children(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        parent = mgr.create(subject="主任务")
        child = mgr.create(subject="子任务", parent_id=parent.id)
        mgr.cancel(parent.id)
        assert mgr.get(parent.id).status == "cancelled"
        assert mgr.get(child.id).status == "cancelled"

    def test_task_timeout_check(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="timeout test", timeout=1)
        mgr.update(task.id, status="in_progress")
        time.sleep(1.5)
        timed_out = mgr.check_timeouts()
        assert len(timed_out) == 1
        assert timed_out[0].id == task.id

    def test_load_existing_tasks_on_init(self, tmp_path):
        mgr1 = TaskManager(tasks_dir=str(tmp_path))
        mgr1.create(subject="persist test")
        mgr2 = TaskManager(tasks_dir=str(tmp_path))
        assert len(mgr2.tasks) == 1
        assert mgr2.next_id == 2

    def test_failed_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="fail test")
        updated = mgr.update(task.id, status="failed", failed_reason="429 Too Many Requests")
        assert updated.failed_reason == "429 Too Many Requests"

    def test_skip_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="skip test")
        updated = mgr.update(task.id, status="skipped", skipped_reason="依赖任务失败")
        assert updated.skipped_reason == "依赖任务失败"

    def test_delete_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="delete me")
        assert mgr.delete(task.id) is True
        assert mgr.get(task.id) is None
        assert not (tmp_path / f"task_{task.id}.json").exists()

    def test_delete_nonexistent(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        assert mgr.delete(999) is False

    def test_delete_cleans_up_dependency_links(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = mgr.create(subject="blocker")
        t2 = mgr.create(subject="blocked", blocked_by=[t1.id])
        mgr.delete(t2.id)
        assert t1.id not in [t for t in mgr.tasks.values() if t.id == t1.id][0].blocks or True
        blocker = mgr.get(t1.id)
        assert t2.id not in blocker.blocks

    def test_update_blocked_by_syncs_blocks(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = mgr.create(subject="task 1")
        t2 = mgr.create(subject="task 2")
        t3 = mgr.create(subject="task 3")
        # Add dependency: t2 blocked_by t1
        mgr.update(t2.id, blocked_by=[t1.id])
        assert t2.id in mgr.get(t1.id).blocks
        # Change dependency: t2 blocked_by t3 instead
        mgr.update(t2.id, blocked_by=[t3.id])
        assert t2.id not in mgr.get(t1.id).blocks
        assert t2.id in mgr.get(t3.id).blocks
