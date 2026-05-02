import base64
import io
import logging
from collections import Counter
import jieba

logger = logging.getLogger(__name__)

STOP_WORDS = {"的", "了", "是", "在", "和", "就", "都", "也", "还", "有", "不", "与", "这", "那", "但", "及", "或"}


def _load_review_texts(model_id: str, text_field: str) -> str:
    from src.storage.db import session_scope
    from src.models.orm import OwnerReview
    with session_scope() as session:
        reviews = session.query(getattr(OwnerReview, text_field)).filter(
            OwnerReview.model_id == model_id
        ).all()
    return " ".join(r[0] for r in reviews if r[0])


def _generate_frequencies(text: str) -> dict:
    words = jieba.cut(text)
    filtered = [w for w in words if len(w) >= 2 and w not in STOP_WORDS]
    return dict(Counter(filtered))


def generate_wordcloud_image(model_id: str, sentiment: str = "pro") -> str:
    try:
        from wordcloud import WordCloud
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        logger.warning("wordcloud or matplotlib not installed, returning empty")
        return ""

    field = "best_review_text" if sentiment == "pro" else "worst_review_text"
    colormap = "Greens" if sentiment == "pro" else "Reds"
    text = _load_review_texts(model_id, field)
    if not text:
        return ""

    frequencies = _generate_frequencies(text)
    if not frequencies:
        return ""

    import os as _os
    font = None
    for candidate in [
        "C:/Windows/Fonts/msyh.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]:
        if _os.path.exists(candidate):
            font = candidate
            break

    wc = WordCloud(
        font_path=font,
        width=800, height=500,
        background_color="white",
        colormap=colormap,
        max_words=100,
        max_font_size=120,
    )
    wc.generate_from_frequencies(frequencies)

    buf = io.BytesIO()
    plt.figure(figsize=(10, 6.25))
    plt.imshow(wc, interpolation="bilinear")
    plt.axis("off")
    plt.tight_layout(pad=0)
    plt.savefig(buf, format="png", dpi=100, bbox_inches="tight")
    plt.close()
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()
