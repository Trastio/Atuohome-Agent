import pytest
import json
import os
from datetime import datetime, timedelta, timezone
from src.models.orm import Conversation, UserPreference, Base


class TestConversationModel:
    def test_create_conversation(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        conv = Conversation(
            session_id="sess_001",
            messages=json.dumps([{"role": "user", "content": "你好"}]),
            created_at=now,
            last_active_at=now,
        )
        assert conv.session_id == "sess_001"
        assert conv.is_expired is False
        assert conv.created_at is not None

    def test_conversation_expired_after_24h(self):
        conv = Conversation(
            session_id="sess_002",
            messages="[]",
            last_active_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=25),
        )
        assert conv.is_expired is True


class TestUserPreferenceModel:
    def test_create_preference(self):
        pref = UserPreference(
            user_id="user_001",
            budget_max=150000,
            segments=["SUV"],
            energy_types=["纯电"],
            dimension_weights={
                "续航": 0.35, "性价比": 0.30, "安全": 0.20, "舒适": 0.10, "颜值": 0.05
            },
        )
        assert pref.budget_max == 150000
        assert "SUV" in pref.segments
        weights = pref.dimension_weights_dict
        assert weights["续航"] == 0.35

    def test_default_weights(self):
        pref = UserPreference(user_id="user_002")
        weights = pref.dimension_weights_dict
        assert sum(weights.values()) == pytest.approx(1.0)
        assert all(w == 0.2 for w in weights.values())


from src.conversation.manager import SessionManager
from src.storage.db import init_db, get_session


class TestSessionManager:
    @pytest.fixture(autouse=True)
    def setup_db(self, tmp_path):
        db_path = tmp_path / "test_conv.db"
        init_db(f"sqlite:///{db_path}")
        self.manager = SessionManager()
        yield
        # Manually reset globals so the file can be removed
        import src.storage.db as db_mod
        if db_mod._engine:
            db_mod._engine.dispose()
            db_mod._engine = None
            db_mod._SessionLocal = None

    def test_create_session(self):
        session_id, initial_msgs = self.manager.create_session()
        assert session_id is not None
        assert len(initial_msgs) == 1  # system prompt
        assert initial_msgs[0]["role"] == "system"

    def test_resume_session(self):
        sid, _ = self.manager.create_session()
        msgs = self.manager.resume_session(sid)
        assert msgs is not None
        assert msgs[0]["role"] == "system"

    def test_resume_expired_session_returns_none(self):
        sid, _ = self.manager.create_session()
        session = get_session()
        conv = session.query(Conversation).filter_by(session_id=sid).first()
        conv.last_active_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=25)
        session.commit()
        session.close()
        msgs = self.manager.resume_session(sid)
        assert msgs is None

    def test_save_messages(self):
        sid, _ = self.manager.create_session()
        new_msgs = [
            {"role": "system", "content": "test"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi there"},
        ]
        self.manager.save_messages(sid, new_msgs)
        restored = self.manager.resume_session(sid)
        assert len(restored) == 3

    def test_create_session_with_mode(self):
        sid, msgs = self.manager.create_session(mode="compare")
        assert "对比专家" in msgs[0]["content"]

    def test_get_or_create_preference(self):
        pref = self.manager.get_preference("user_x")
        assert pref.user_id == "user_x"
        assert sum(pref.dimension_weights_dict.values()) == pytest.approx(1.0)

    def test_update_preference(self):
        self.manager.update_preference("user_x", budget_max=200000,
                                        dimension_weights={"续航": 0.5, "安全": 0.2, "舒适": 0.1, "颜值": 0.1, "性价比": 0.1})
        pref = self.manager.get_preference("user_x")
        assert pref.budget_max == 200000
        assert pref.dimension_weights_dict["续航"] == 0.5
