"""Task store backed by SQLite for persistence across restarts."""
import logging

logger = logging.getLogger(__name__)


def create_task(task_id: str, status: str = "pending", progress: str = "") -> dict:
    from src.storage.db import session_scope
    from src.models.orm import TaskRecord
    try:
        with session_scope() as session:
            record = TaskRecord(task_id=task_id, status=status, progress=progress)
            session.add(record)
        return {"task_id": task_id, "status": status, "progress": progress, "error": None}
    except Exception as e:
        logger.error(f"create_task failed: {e}")
        return {"task_id": task_id, "status": "error", "progress": "", "error": str(e)}


def get_task(task_id: str) -> dict | None:
    from src.storage.db import session_scope
    from src.models.orm import TaskRecord
    try:
        with session_scope() as session:
            record = session.query(TaskRecord).filter_by(task_id=task_id).first()
            if record is None:
                return None
            return {
                "task_id": record.task_id,
                "status": record.status,
                "progress": record.progress or "",
                "error": record.error,
            }
    except Exception as e:
        logger.error(f"get_task failed: {e}")
        return None


def update_task(task_id: str, **kwargs):
    from src.storage.db import session_scope
    from src.models.orm import TaskRecord
    try:
        with session_scope() as session:
            record = session.query(TaskRecord).filter_by(task_id=task_id).first()
            if record is None:
                return
            for key, value in kwargs.items():
                if hasattr(record, key):
                    setattr(record, key, value)
    except Exception as e:
        logger.error(f"update_task failed: {e}")
