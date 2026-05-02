import pytest
from unittest.mock import AsyncMock, patch
from src.tools.search import search_cars, get_model_detail


class TestSearchCars:
    @pytest.mark.asyncio
    async def test_search_returns_models(self):
        with patch("src.tools.search.ModelSearcher") as mock_searcher_cls:
            mock_searcher = AsyncMock()
            mock_searcher.search.return_value = [
                {"series_id": "56321", "name": "元UP 2025款"}
            ]
            mock_searcher_cls.return_value = mock_searcher
            result = await search_cars(keyword="元UP")
            assert result["count"] == 1
            assert "元UP" in result["models"][0]["name"]

    @pytest.mark.asyncio
    async def test_search_empty_result(self):
        with patch("src.tools.search.ModelSearcher") as mock_searcher_cls:
            mock_searcher = AsyncMock()
            mock_searcher.search.return_value = []
            mock_searcher_cls.return_value = mock_searcher
            result = await search_cars(keyword="不存在的车")
            assert result["count"] == 0
            assert result["models"] == []


class TestGetModelDetail:
    @pytest.mark.asyncio
    async def test_get_detail_structure(self):
        with patch("src.tools.search.get_shared_fetcher") as mock_get_fetcher:
            mock_fetcher = AsyncMock()
            mock_fetcher.fetch_page.return_value = (
                "<html><head><title>元UP 2025款</title></head><body></body></html>"
            )
            mock_get_fetcher.return_value = mock_fetcher
            result = await get_model_detail("56321")
            assert result["model_id"] == "56321"
            assert "name" in result
