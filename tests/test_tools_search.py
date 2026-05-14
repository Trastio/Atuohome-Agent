import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from src.tools.search import search_cars, get_model_detail


class TestSearchCars:
    @pytest.mark.asyncio
    async def test_search_returns_models(self):
        mock_engine = MagicMock()
        mock_engine.search = AsyncMock(return_value=[
            MagicMock(url="https://www.autohome.com.cn/series/56321/",
                      title="元UP 2025款", description="test",
                      source="tavily")
        ])
        with patch("src.tools.search.get_search_engine", return_value=mock_engine):
            result = await search_cars(keyword="元UP")
            assert result["count"] == 1
            assert "元UP" in result["models"][0]["name"]

    @pytest.mark.asyncio
    async def test_search_empty_result(self):
        mock_engine = MagicMock()
        mock_engine.search = AsyncMock(return_value=[])
        with patch("src.tools.search.get_search_engine", return_value=mock_engine):
            result = await search_cars(keyword="不存在的车")
            assert result["count"] == 0
            assert result["models"] == []


class TestGetModelDetail:
    @pytest.mark.asyncio
    async def test_get_detail_structure(self):
        with patch("src.tools.search._get_model_detail_basic", new=AsyncMock(
            return_value={"model_id": "56321", "name": "元UP 2025款",
                          "price_range": "暂无报价"}
        )):
            # Mock crawl4ai unavailable so we hit the fallback
            with patch.dict("sys.modules", {"crawl4ai": None}):
                result = await get_model_detail("56321")
                assert result["model_id"] == "56321"
                assert "name" in result
