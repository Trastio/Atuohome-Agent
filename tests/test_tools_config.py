import pytest
from unittest.mock import AsyncMock, patch
from src.tools.config import find_trim, _parse_price, compare_configs


class TestFindTrim:
    @pytest.mark.asyncio
    async def test_find_base_trim(self):
        with patch("src.tools.config.get_shared_fetcher") as mock_get_fetcher:
            mock_fetcher = AsyncMock()
            mock_fetcher.fetch_page.return_value = "<html></html>"
            mock_get_fetcher.return_value = mock_fetcher
            result = await find_trim("56321", "入门款")
            assert result["series_id"] == "56321"

    @pytest.mark.asyncio
    async def test_find_top_trim(self):
        with patch("src.tools.config.get_shared_fetcher") as mock_get_fetcher:
            mock_fetcher = AsyncMock()
            mock_fetcher.fetch_page.return_value = "<html></html>"
            mock_get_fetcher.return_value = mock_fetcher
            result = await find_trim("56321", "顶配")
            assert result["match_type"] in ("highest", "fallback")


class TestParsePrice:
    def test_parse_simple(self):
        assert _parse_price("7.98万") == 7.98

    def test_parse_with_comma(self):
        assert _parse_price("15.88万元") == 15.88


class TestCompareConfigs:
    @pytest.mark.asyncio
    async def test_requires_2_to_4_ids(self):
        result = await compare_configs(["56321"])
        assert "error" in result
