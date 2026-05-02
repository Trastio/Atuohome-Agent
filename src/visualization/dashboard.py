from datetime import datetime
from src.visualization.bar_chart import bar_chart_to_json
from src.visualization.wordcloud_gen import generate_wordcloud_image
from src.storage.db import session_scope
from src.models.orm import OwnerReview


def build_dashboard_data(model_id: str) -> dict:
    with session_scope() as session:
        review_count = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()
        model_name_result = session.query(OwnerReview.model_full_name).filter(
            OwnerReview.model_id == model_id
        ).first()
    model_name = model_name_result[0] if model_name_result else model_id

    return {
        "model_id": model_id,
        "model_name": model_name,
        "review_count": review_count,
        "insufficient_data": review_count < 5,
        "bar_chart": bar_chart_to_json(model_id),
        "pro_wordcloud_b64": generate_wordcloud_image(model_id, "pro"),
        "con_wordcloud_b64": generate_wordcloud_image(model_id, "con"),
        "generated_at": datetime.now().isoformat(),
    }


async def build_dashboard_data_async(model_id: str) -> dict:
    import asyncio
    return await asyncio.to_thread(build_dashboard_data, model_id)
