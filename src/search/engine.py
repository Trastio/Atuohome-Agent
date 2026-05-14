"""多引擎搜索层 — Tavily + DuckDuckGo 双引擎降级链

遵循 OpenClaw 的 provider 模式：每个搜索引擎实现统一接口，
按优先级排队，一个失败自动切换下一个。
"""
from __future__ import annotations
import json
import logging
import os
import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    title: str
    url: str
    description: str = ""
    raw_content: Optional[str] = None
    source: str = ""  # provider name


# ---- Provider Interface (遵循 OpenClaw WebSearchProviderPlugin 模式) ----


class SearchProvider(ABC):
    """搜索引擎统一接口。每个引擎是一个独立插件。"""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def search(self, query: str, num_results: int = 5,
                     lang: str = "zh", country: str = "cn") -> list[SearchResult]: ...

    @property
    def requires_key(self) -> bool:
        return False

    def is_configured(self) -> bool:
        return True


# ---- Tavily Provider ----

class TavilyProvider(SearchProvider):
    """基于 Tavily Search API（针对 LLM 优化的搜索）"""

    name = "tavily"

    def __init__(self, api_key: str = ""):
        self._api_key = api_key or os.environ.get("TAVILY_API_KEY", "")
        self._client = None

    @property
    def requires_key(self) -> bool:
        return True

    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def _get_client(self):
        if self._client is None:
            try:
                from tavily import AsyncTavilyClient
                self._client = AsyncTavilyClient(api_key=self._api_key)
            except ImportError:
                raise RuntimeError("tavily-python not installed. Run: pip install tavily-python")
        return self._client

    async def search(self, query: str, num_results: int = 5,
                     lang: str = "zh", country: str = "cn") -> list[SearchResult]:
        if not self._api_key:
            raise ValueError("TAVILY_API_KEY not configured")

        client = await self._get_client()
        # Tavily search_depth="advanced" includes raw_content
        response = await client.search(
            query=query,
            search_depth="advanced",
            max_results=num_results,
            include_raw_content=True,
            include_domains=["autohome.com.cn"],
        )

        results = []
        for r in (response.get("results") or [])[:num_results]:
            results.append(SearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                description=r.get("content", ""),
                raw_content=r.get("raw_content", ""),
                source="tavily",
            ))
        return results


# ---- DuckDuckGo Provider（OpenClaw 的 keyless 保底策略） ----

class DuckDuckGoProvider(SearchProvider):
    """免费、无需 API Key 的搜索保底方案。支持旧版 duckduckgo_search 和新版 ddgs。"""

    name = "duckduckgo"

    def is_configured(self) -> bool:
        try:
            from ddgs import DDGS  # noqa: F401
            return True
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # noqa: F401
                return True
            except ImportError:
                return False

    async def search(self, query: str, num_results: int = 5,
                     lang: str = "zh", country: str = "cn") -> list[SearchResult]:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS

        loop = asyncio.get_event_loop()

        def _do_search():
            with DDGS() as ddgs:
                try:
                    return list(ddgs.text(query, max_results=num_results))
                except TypeError:
                    return list(ddgs.text(keywords=query, max_results=num_results,
                                          region=f"{country}-{lang}"))

        raw_results = await loop.run_in_executor(None, _do_search)

        results = []
        for r in raw_results:
            results.append(SearchResult(
                title=r.get("title", ""),
                url=r.get("href", r.get("link", "")),
                description=r.get("body", r.get("description", "")),
                source="duckduckgo",
            ))
        return results


# ---- 搜索引擎编排器（OpenClaw resolveWebSearchCandidates 思想） ----

class SearchEngine:
    """多引擎降级链：按可用性排队，一个失败自动切下一个。

    对应 OpenClaw 的 resolveWebSearchCandidates() + runWebSearch()。
    """

    def __init__(self, providers: list[SearchProvider] | None = None,
                 max_retries: int = 2, retry_delay: float = 1.0):
        self._providers = providers or []
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def add_provider(self, provider: SearchProvider):
        self._providers.append(provider)

    def _get_candidates(self) -> list[SearchProvider]:
        """按配置状态排序：有 key 的优先 → keyless 保底"""
        configured = [p for p in self._providers if p.is_configured()]
        return configured if configured else self._providers

    async def search(self, query: str, num_results: int = 5) -> list[SearchResult]:
        candidates = self._get_candidates()
        if not candidates:
            raise RuntimeError("没有可用的搜索引擎")

        last_error = None
        for provider in candidates:
            for attempt in range(self.max_retries + 1):
                try:
                    results = await provider.search(query, num_results)
                    if results:
                        logger.info(f"Search '{query[:30]}...' via {provider.name}: {len(results)} results")
                        return results
                    break  # 有响应但无结果，不重试，换下一个引擎
                except Exception as e:
                    last_error = e
                    logger.warning(f"{provider.name} attempt {attempt + 1} failed: {e}")
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.retry_delay * (attempt + 1))

        raise RuntimeError(f"所有搜索引擎均失败。最后错误: {last_error}")


# ---- 全局单例 ----

_global_engine: SearchEngine | None = None


def get_search_engine() -> SearchEngine:
    global _global_engine
    if _global_engine is None:
        tavily_key = os.environ.get("TAVILY_API_KEY", "")
        providers = []
        if tavily_key:
            providers.append(TavilyProvider(tavily_key))
        providers.append(DuckDuckGoProvider())
        _global_engine = SearchEngine(providers)
    return _global_engine


def init_search_engine(tavily_api_key: str = "") -> SearchEngine:
    global _global_engine
    key = tavily_api_key or os.environ.get("TAVILY_API_KEY", "")
    providers = []
    if key:
        providers.append(TavilyProvider(key))
    providers.append(DuckDuckGoProvider())
    _global_engine = SearchEngine(providers)
    return _global_engine
