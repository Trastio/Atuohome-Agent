import pytest
import os
from src.storage.db import init_db, get_session
from src.models.orm import OwnerReview, ReviewTag


@pytest.fixture
def db_session(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(f"sqlite:///{db_path}")
    session = get_session()
    yield session
    session.close()
    import src.storage.db as db_mod
    if db_mod._engine:
        db_mod._engine.dispose()
        db_mod._engine = None
        db_mod._SessionLocal = None


class TestStorage:
    def test_insert_and_query_review(self, db_session):
        review = OwnerReview(
            review_id="k_test_1",
            owner_id="测试车主",
            model_full_name="测试车型",
            model_id="00001",
            best_review_text="好",
            worst_review_text="不好",
            raw_json={},
        )
        db_session.add(review)
        db_session.commit()

        result = db_session.query(OwnerReview).filter_by(review_id="k_test_1").first()
        assert result.owner_id == "测试车主"
        # fetched_at is set on commit
        assert result.fetched_at is not None

    def test_upsert_dedup(self, db_session):
        r1 = OwnerReview(review_id="k_dup", model_full_name="X", model_id="1",
                         best_review_text="a", worst_review_text="b", raw_json={})
        db_session.add(r1)
        db_session.commit()

        # 尝试插入同 ID 记录，更新文本
        from sqlalchemy.dialects.sqlite import insert
        stmt = insert(OwnerReview).values(
            review_id="k_dup", model_full_name="X", model_id="1",
            best_review_text="c", worst_review_text="d", raw_json={}
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["review_id"],
            set_=dict(best_review_text="c", worst_review_text="d")
        )
        db_session.execute(stmt)
        db_session.commit()
        db_session.expire_all()  # Core级upsert绕过了ORM，需刷新身份映射

        result = db_session.query(OwnerReview).filter_by(review_id="k_dup").first()
        assert result.best_review_text == "c"  # updated

    def test_tag_relation(self, db_session):
        review = OwnerReview(
            review_id="k_tag_test", model_full_name="X", model_id="1",
            best_review_text="好", worst_review_text="坏", raw_json={},
        )
        db_session.add(review)
        db_session.commit()

        tag = ReviewTag(
            review_id="k_tag_test", owner_id="车主A",
            model_full_name="X", model_id="1", tag_name="省油",
            sentiment="pro", source_text="很省油", confidence=0.9,
        )
        db_session.add(tag)
        db_session.commit()

        tags = db_session.query(ReviewTag).filter_by(review_id="k_tag_test").all()
        assert len(tags) == 1
        assert tags[0].tag_name == "省油"
