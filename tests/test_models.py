import pytest
from datetime import date, datetime
from src.models.orm import Base, OwnerReview, ReviewTag


class TestOwnerReview:
    def test_create_review_minimal_fields(self):
        review = OwnerReview(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            model_id="56321",
            purchase_date=date(2025, 3, 15),
            best_review_text="用电成本极低，空间宽敞",
            worst_review_text="高速隔音差，内饰塑料感强",
            raw_json={"source": "test"},
        )
        assert review.review_id == "k_12345"
        assert review.owner_id == "阿飞喜欢车"

    def test_review_owner_id_default_for_anonymous(self):
        review = OwnerReview(
            review_id="k_99999",
            model_full_name="测试车型",
            model_id="00000",
            best_review_text="不错",
            worst_review_text="还行",
            raw_json={},
        )
        assert review.owner_id is None


class TestReviewTag:
    def test_create_pro_tag(self):
        tag = ReviewTag(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            tag_name="用电成本极低",
            sentiment="pro",
            source_text="电费才花了三百多块钱",
            confidence=0.95,
        )
        assert tag.sentiment == "pro"
        assert tag.confidence == 0.95

    def test_create_con_tag(self):
        tag = ReviewTag(
            review_id="k_12345",
            owner_id="阿飞喜欢车",
            model_full_name="元UP 2025款 智驾版 401KM 活力版",
            tag_name="高速隔音差",
            sentiment="con",
            source_text="胎噪和风噪就比较明显",
            confidence=0.90,
        )
        assert tag.sentiment == "con"
