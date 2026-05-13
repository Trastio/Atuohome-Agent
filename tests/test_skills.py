import pytest
from pathlib import Path
from src.agent.skills import SkillLoader


class TestSkillLoader:
    def _create_skill_file(self, tmpdir, name, description, tags, body):
        skill_dir = Path(tmpdir) / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(
            f"---\nname: {name}\ndescription: {description}\ntags: [{', '.join(tags)}]\n---\n\n{body}",
            encoding="utf-8",
        )

    def test_scan_discovers_skills(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], "电池续航知识")
        self._create_skill_file(tmp_path, "market", "市场分析", ["市场"], "市场方法")
        loader = SkillLoader(skills_dir=str(tmp_path))
        assert len(loader.skills) == 2
        assert "automotive" in loader.skills
        assert "market" in loader.skills

    def test_get_descriptions(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术知识", ["技术"], "正文")
        loader = SkillLoader(skills_dir=str(tmp_path))
        descs = loader.get_descriptions()
        assert len(descs) == 1
        assert descs[0]["name"] == "automotive"
        assert "汽车技术知识" in descs[0]["description"]

    def test_get_content_existing_skill(self, tmp_path):
        body = "## 电池续航计算\n60kWh 电池在 A0 级 SUV 属于中上水平"
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], body)
        loader = SkillLoader(skills_dir=str(tmp_path))
        content = loader.get_content("automotive")
        assert "电池续航计算" in content
        assert "60kWh" in content

    def test_get_content_nonexistent_skill(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], "正文")
        loader = SkillLoader(skills_dir=str(tmp_path))
        content = loader.get_content("nonexistent")
        assert "错误" in content or "不存在" in content
        assert "automotive" in content

    def test_skills_dir_not_exists(self):
        loader = SkillLoader(skills_dir="/nonexistent/path")
        assert len(loader.skills) == 0
        assert loader.get_descriptions() == []

    def test_skill_dataclass_fields(self, tmp_path):
        self._create_skill_file(tmp_path, "test", "测试", ["a", "b"], "正文内容")
        loader = SkillLoader(skills_dir=str(tmp_path))
        skill = loader.skills["test"]
        assert skill.name == "test"
        assert skill.description == "测试"
        assert skill.tags == ["a", "b"]
        assert "正文内容" in skill.body
        assert skill.path.exists()
