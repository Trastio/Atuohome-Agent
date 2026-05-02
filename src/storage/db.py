from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from src.models.orm import Base

_engine = None
_SessionLocal = None


def init_db(db_url: str = "sqlite:///data/autohome.db"):
    global _engine, _SessionLocal
    _engine = create_engine(db_url, echo=False)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)


def get_session() -> Session:
    if _SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _SessionLocal()


@contextmanager
def session_scope():
    """Context manager that commits on success, rolls back on exception, always closes."""
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
