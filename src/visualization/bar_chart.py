from pyecharts.charts import Bar
from pyecharts import options as opts
from src.storage.db import session_scope
from src.models.orm import ReviewTag
from sqlalchemy import func


def bar_chart_to_json(model_id: str) -> dict:
    with session_scope() as session:
        pros_q = (
            session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
            .group_by(ReviewTag.tag_name)
            .order_by(func.count(ReviewTag.review_id.distinct()).desc())
            .limit(10).all()
        )
        cons_q = (
            session.query(ReviewTag.tag_name, func.count(ReviewTag.review_id.distinct()).label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
            .group_by(ReviewTag.tag_name)
            .order_by(func.count(ReviewTag.review_id.distinct()).desc())
            .limit(10).all()
        )
    return {
        "pros": [{"tag": p[0], "count": p[1]} for p in pros_q],
        "cons": [{"tag": c[0], "count": c[1]} for c in cons_q],
    }
