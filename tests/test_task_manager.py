import pytest
import tempfile
import asyncio
import time
from pathlib import Path
from src.agent.task_manager import TaskManager, Task


class TestTaskCRUD:
    @pytest.mark.asyncio
    async def test_create_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="15万纯电SUV分析", priority="high")
        assert task.id == 1
        assert task.subject == "15万纯电SUV分析"
        assert task.status == "pending"
        assert task.priority == "high"

    @pytest.mark.asyncio
    async def test_create_task_persists(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        await mgr.create(subject="test task")
        files = list(tmp_path.glob("task_*.json"))
        assert len(files) == 1

    @pytest.mark.asyncio
    async def test_get_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        created = await mgr.create(subject="get test")
        fetched = mgr.get(created.id)
        assert fetched.subject == "get test"

    @pytest.mark.asyncio
    async def test_list_tasks_sorted_by_priority(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        await mgr.create(subject="low task", priority="low")
        await mgr.create(subject="high task", priority="high")
        await mgr.create(subject="medium task", priority="medium")
        tasks = mgr.list_tasks()
        assert tasks[0].priority == "high"
        assert tasks[1].priority == "medium"
        assert tasks[2].priority == "low"

    @pytest.mark.asyncio
    async def test_update_task_status(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="update test")
        updated = await mgr.update(task.id, status="in_progress")
        assert updated.status == "in_progress"

    @pytest.mark.asyncio
    async def test_update_completed_unlocks_dependencies(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = await mgr.create(subject="搜索")
        t2 = await mgr.create(subject="对比", blocked_by=[t1.id])
        assert mgr.get(t2.id).blocked_by == [t1.id]
        await mgr.update(t1.id, status="completed")
        assert mgr.get(t2.id).blocked_by == []

    @pytest.mark.asyncio
    async def test_cancel_cascades_to_children(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        parent = await mgr.create(subject="主任务")
        child = await mgr.create(subject="子任务", parent_id=parent.id)
        await mgr.cancel(parent.id)
        assert mgr.get(parent.id).status == "cancelled"
        assert mgr.get(child.id).status == "cancelled"

    @pytest.mark.asyncio
    async def test_task_timeout_check(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="timeout test", timeout=1)
        await mgr.update(task.id, status="in_progress")
        time.sleep(1.5)
        timed_out = mgr.check_timeouts()
        assert len(timed_out) == 1
        assert timed_out[0].id == task.id

    @pytest.mark.asyncio
    async def test_load_existing_tasks_on_init(self, tmp_path):
        mgr1 = TaskManager(tasks_dir=str(tmp_path))
        await mgr1.create(subject="persist test")
        mgr2 = TaskManager(tasks_dir=str(tmp_path))
        assert len(mgr2.tasks) == 1
        assert mgr2.next_id == 2

    @pytest.mark.asyncio
    async def test_failed_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="fail test")
        updated = await mgr.update(task.id, status="failed", failed_reason="429 Too Many Requests")
        assert updated.failed_reason == "429 Too Many Requests"

    @pytest.mark.asyncio
    async def test_skip_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="skip test")
        updated = await mgr.update(task.id, status="skipped", skipped_reason="依赖任务失败")
        assert updated.skipped_reason == "依赖任务失败"

    @pytest.mark.asyncio
    async def test_delete_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = await mgr.create(subject="delete me")
        assert await mgr.delete(task.id) is True
        assert mgr.get(task.id) is None
        assert not (tmp_path / f"task_{task.id}.json").exists()

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        assert await mgr.delete(999) is False

    @pytest.mark.asyncio
    async def test_delete_cleans_up_dependency_links(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = await mgr.create(subject="blocker")
        t2 = await mgr.create(subject="blocked", blocked_by=[t1.id])
        await mgr.delete(t2.id)
        blocker = mgr.get(t1.id)
        assert t2.id not in blocker.blocks

    @pytest.mark.asyncio
    async def test_update_blocked_by_syncs_blocks(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = await mgr.create(subject="task 1")
        t2 = await mgr.create(subject="task 2")
        t3 = await mgr.create(subject="task 3")
        await mgr.update(t2.id, blocked_by=[t1.id])
        assert t2.id in mgr.get(t1.id).blocks
        await mgr.update(t2.id, blocked_by=[t3.id])
        assert t2.id not in mgr.get(t1.id).blocks
        assert t2.id in mgr.get(t3.id).blocks

    @pytest.mark.asyncio
    async def test_concurrent_create_no_id_collision(self, tmp_path):
        """Verify lock prevents ID collisions under concurrent writes."""
        mgr = TaskManager(tasks_dir=str(tmp_path))
        tasks = await asyncio.gather(*[
            mgr.create(subject=f"concurrent task {i}")
            for i in range(10)
        ])
        ids = [t.id for t in tasks]
        assert len(set(ids)) == 10, f"Duplicate IDs found: {ids}"
