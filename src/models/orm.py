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
