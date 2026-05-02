from datetime import date, datetime
from sqlalchemy import Column, String, Date, Float, JSON, DateTime, ForeignKey, Integer, func
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class OwnerReview(Base):
    __tablename__ = "owner_reviews"

    review_id = Column(String, primary_key=True)
    owner_id = Column(String, nullable=True)
    model_full_name = Column(String, nullable=False)
    model_id = Column(String, nullable=False, index=True)
    purchase_date = Column(Date, nullable=True)
    best_review_text = Column(String, nullable=False)
    worst_review_text = Column(String, nullable=False)
    raw_json = Column(JSON, nullable=True)
    fetched_at = Column(DateTime, default=func.now())


class ReviewTag(Base):
    __tablename__ = "review_tags"

    id = Column(Integer, primary_key=True, autoincrement=True)
    review_id = Column(String, ForeignKey("owner_reviews.review_id"), nullable=False, index=True)
    owner_id = Column(String, nullable=False)
    model_full_name = Column(String, nullable=False)
    model_id = Column(String, nullable=False, index=True)
    tag_name = Column(String, nullable=False)
    sentiment = Column(String, nullable=False)  # "pro" or "con"
    source_text = Column(String, nullable=True)
    confidence = Column(Float, nullable=False, default=0.0)


class Conversation(Base):
    __tablename__ = "conversations"

    session_id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False, default="default")
    messages = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, default=func.now())
    last_active_at = Column(DateTime, default=func.now())

    @property
    def is_expired(self) -> bool:
        from datetime import datetime, timedelta, timezone
        if self.last_active_at is None:
            return False
        now = datetime.now(timezone.utc)
        last = self.last_active_at
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        return now - last > timedelta(hours=24)

    @property
    def messages_list(self) -> list:
        return self.messages if isinstance(self.messages, list) else []

    def set_messages(self, msgs: list):
        from datetime import datetime, timezone
        self.messages = msgs
        self.last_active_at = datetime.now(timezone.utc)


class TaskRecord(Base):
    __tablename__ = "task_records"

    task_id = Column(String, primary_key=True)
    status = Column(String, nullable=False, default="pending")
    progress = Column(String, nullable=True)
    error = Column(String, nullable=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id = Column(String, primary_key=True)
    budget_max = Column(Integer, nullable=True)
    budget_min = Column(Integer, nullable=True)
    segments = Column(JSON, nullable=True, default=list)     # ["SUV", "轿车"]
    energy_types = Column(JSON, nullable=True, default=list) # ["纯电", "混动"]
    brands = Column(JSON, nullable=True, default=list)
    dimension_weights = Column(JSON, nullable=True,
                               default=lambda: {"续航": 0.2, "安全": 0.2, "舒适": 0.2, "颜值": 0.2, "性价比": 0.2})
    updated_at = Column(DateTime, default=func.now())

    @property
    def dimension_weights_dict(self) -> dict:
        weights = self.dimension_weights or {
            "续航": 0.2, "安全": 0.2, "舒适": 0.2, "颜值": 0.2, "性价比": 0.2}
        return dict(weights)
