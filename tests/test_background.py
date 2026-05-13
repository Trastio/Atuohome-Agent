import pytest
import asyncio
from src.agent.background import BackgroundManager, RetryPolicy


class TestBackgroundManager:
    @pytest.mark.asyncio
    async def test_submit_returns_task_id(self):
        mgr = BackgroundManager(concurrency=2, persist=False)
        mgr.register_executor("test_type", self._ok_executor)
        task_id = await mgr.submit(task_type="test_type", params={"key": "val"})
        assert task_id is not None
        assert isinstance(task_id, str)

    @pytest.mark.asyncio
    async def test_check_status(self):
        mgr = BackgroundManager(concurrency=2, persist=False)
        mgr.register_executor("test_type", self._slow_executor)
        task_id = await mgr.submit(task_type="test_type", params={})
        task = mgr.check(task_id)
        assert task is not None
        assert task.task_type == "test_type"

    @pytest.mark.asyncio
    async def test_completion_callback(self):
        results = []
        mgr = BackgroundManager(concurrency=2, persist=False)
        mgr.register_executor("test_type", self._ok_executor)
        mgr.subscribe(lambda tid, status, result: results.append((tid, status, result)))
        task_id = await mgr.submit(task_type="test_type", params={})
        await asyncio.sleep(0.5)
        assert len(results) >= 1
        assert results[0][1] == "completed"

    @pytest.mark.asyncio
    async def test_retry_on_failure(self):
        attempt = [0]
        async def fail_executor(params):
            attempt[0] += 1
            if attempt[0] < 3:
                raise RuntimeError("fail")
            return {"ok": True}
        mgr = BackgroundManager(concurrency=2, persist=False,
                                default_retry=RetryPolicy(max_retries=3, initial_delay=0.1, max_delay=1.0))
        mgr.register_executor("retry_type", fail_executor)
        task_id = await mgr.submit(task_type="retry_type", params={})
        await asyncio.sleep(2)
        task = mgr.check(task_id)
        assert task.status == "completed"

    @pytest.mark.asyncio
    async def test_concurrency_limit(self):
        running = [0]
        max_running = [0]
        async def slow_executor(params):
            running[0] += 1
            max_running[0] = max(max_running[0], running[0])
            await asyncio.sleep(0.3)
            running[0] -= 1
            return {"done": True}
        mgr = BackgroundManager(concurrency=2, persist=False)
        mgr.register_executor("slow", slow_executor)
        ids = [await mgr.submit(task_type="slow", params={}) for _ in range(4)]
        await asyncio.sleep(2)
        assert max_running[0] <= 2

    async def _ok_executor(self, params):
        return {"ok": True}

    async def _slow_executor(self, params):
        await asyncio.sleep(0.1)
        return {"ok": True}


class TestRetryPolicy:
    def test_exponential_backoff(self):
        policy = RetryPolicy(max_retries=3, initial_delay=1.0, max_delay=60.0)
        assert policy.get_delay(0) == 1.0
        assert policy.get_delay(1) == 2.0
        assert policy.get_delay(2) == 4.0
        assert policy.get_delay(10) == 60.0  # capped
