import pytest
from src.tools.registry import ToolRegistry, ToolDef


async def sample_tool(keyword: str, price_max: int = 200000) -> dict:
    """搜索车型"""
    return {"results": [{"name": "元UP", "price": 79800}]}


class TestToolDef:
    def test_tool_def_from_function(self):
        td = ToolDef.from_function(sample_tool)
        assert td.name == "sample_tool"
        assert "搜索车型" in td.description
        assert "keyword" in td.parameters["properties"]
        assert td.parameters["properties"]["keyword"]["type"] == "string"
        assert td.parameters["required"] == ["keyword"]

    def test_tool_def_to_openai_format(self):
        td = ToolDef.from_function(sample_tool)
        fmt = td.to_openai_tool()
        assert fmt["type"] == "function"
        assert fmt["function"]["name"] == "sample_tool"


class TestToolRegistry:
    def test_register_and_list(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        tools = reg.get_tool_descriptions()
        assert len(tools) == 1
        assert tools[0]["function"]["name"] == "sample_tool"

    def test_get_function(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        fn = reg.get_function("sample_tool")
        assert fn is not None

    def test_duplicate_register_raises(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        with pytest.raises(ValueError, match="already registered"):
            reg.register(sample_tool)
