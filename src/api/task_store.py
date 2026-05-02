"""Shared in-memory task store for background tasks."""

_task_store: dict[str, dict] = {}


def create_task(task_id: str, status: str = "pending", progress: str = "") -> dict:
    entry = {"status": status, "progress": progress, "error": None}
    _task_store[task_id] = entry
    return entry


def get_task(task_id: str) -> dict | None:
    return _task_store.get(task_id)


def update_task(task_id: str, **kwargs):
    if task_id in _task_store:
        _task_store[task_id].update(kwargs)
