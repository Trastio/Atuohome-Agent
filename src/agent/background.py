from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Awaitable, Literal, Optional

logger = logging.getLogger(__name__)


@dataclass
class RetryPolicy:
    max_retries: int = 3
    initial_delay: float = 1.0
    max_delay: float = 60.0

    def get_delay(self, attempt: int) -> float:
        delay = self.initial_delay * (2 ** attempt)
        return min(delay, self.max_delay)


@dataclass
class BackgroundTask:
    task_id: str
    task_type: str
    params: dict
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    priority: Literal["high", "medium", "low"] = "medium"
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    retry_count: int = 0


_Callback = Callable[[str, str, Optional[dict]], Awaitable[None]]


class BackgroundManager:
    def __init__(self, semaphore: int = 5, persist: bool = True,
                 registry_path: str = ".tasks/background_registry.json",
                 default_retry: RetryPolicy | None = None):
        self.semaphore = asyncio.Semaphore(semaphore)
        self.registry_path = Path(registry_path) if persist else None
        self.default_retry = default_retry or RetryPolicy()
        self.executors: dict[str, Callable] = {}
        self.tasks: dict[str, BackgroundTask] = {}
        self._callbacks: list[_Callback] = []
        self._running_tasks: set[asyncio.Task] = set()

    def register_executor(self, task_type: str, fn: Callable):
        self.executors[task_type] = fn

    def subscribe(self, callback: _Callback):
        self._callbacks.append(callback)

    async def submit(self, task_type: str, params: dict,
                     priority: str = "medium") -> str:
        if task_type not in self.executors:
            raise ValueError(f"No executor registered for '{task_type}'")
        task_id = str(uuid.uuid4())
        bg_task = BackgroundTask(
            task_id=task_id, task_type=task_type,
            params=params, priority=priority,
        )
        self.tasks[task_id] = bg_task
        self._persist()
        atask = asyncio.create_task(self._run(bg_task))
        self._running_tasks.add(atask)
        atask.add_done_callback(self._running_tasks.discard)
        return task_id

    def check(self, task_id: str) -> Optional[BackgroundTask]:
        return self.tasks.get(task_id)

    async def _run(self, bg_task: BackgroundTask):
        async with self.semaphore:
            bg_task.status = "running"
            bg_task.started_at = datetime.now().isoformat()
            self._persist()

            retry = self.default_retry
            for attempt in range(retry.max_retries + 1):
                try:
                    result = await asyncio.wait_for(
                        self.executors[bg_task.task_type](bg_task.params),
                        timeout=300,
                    )
                    bg_task.status = "completed"
                    bg_task.result = result
                    bg_task.completed_at = datetime.now().isoformat()
                    self._persist()
                    await self._notify(bg_task.task_id, "completed", result)
                    return
                except asyncio.TimeoutError:
                    bg_task.error = "Timeout"
                except Exception as e:
                    bg_task.error = str(e)

                bg_task.retry_count = attempt + 1
                if attempt < retry.max_retries:
                    delay = retry.get_delay(attempt)
                    logger.info("Retrying %s in %.1fs (attempt %d)", bg_task.task_id, delay, attempt + 1)
                    await asyncio.sleep(delay)

            bg_task.status = "failed"
            bg_task.completed_at = datetime.now().isoformat()
            self._persist()
            await self._notify(bg_task.task_id, "failed", {"error": bg_task.error})

    async def _notify(self, task_id: str, status: str, result: dict | None):
        for cb in self._callbacks:
            try:
                await cb(task_id, status, result)
            except Exception as e:
                logger.warning("Callback error: %s", e)

    def _persist(self):
        if self.registry_path is None:
            return
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        data = {tid: asdict(t) for tid, t in self.tasks.items()}
        tmp_path = self.registry_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.registry_path)


_background_manager: BackgroundManager | None = None


async def get_background_manager() -> BackgroundManager:
    global _background_manager
    if _background_manager is None:
        _background_manager = BackgroundManager()
    return _background_manager
