import asyncio
import random
import logging
from playwright.async_api import async_playwright, Browser

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
]

VIEWPORTS = [(1920, 1080), (1366, 768), (1536, 864)]


class ReviewFetcher:
    BASE_URL = "https://k.autohome.com.cn"

    def __init__(self, headless: bool = True, min_delay: float = 2.0, max_delay: float = 5.0):
        self.headless = headless
        self.min_delay = min_delay
        self.max_delay = max_delay
        self._playwright = None
        self._browser: Browser | None = None

    def build_url(self, series_id: str, page: int = 1) -> str:
        if page == 1:
            return f"{self.BASE_URL}/{series_id}/koubei/"
        return f"{self.BASE_URL}/{series_id}/koubei/index_{page}.html"

    def random_delay(self) -> float:
        return random.uniform(self.min_delay, self.max_delay)

    def random_ua(self) -> str:
        return random.choice(USER_AGENTS)

    def random_viewport(self) -> dict:
        w, h = random.choice(VIEWPORTS)
        return {"width": w, "height": h}

    async def _ensure_browser(self) -> Browser:
        if self._browser and not self._browser.is_connected():
            logger.warning("Browser disconnected, recreating...")
            self._browser = None
        if not self._browser:
            if self._playwright:
                try:
                    await self._playwright.stop()
                except Exception:
                    pass
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(headless=self.headless)
        return self._browser

    async def fetch_page(self, url: str, retries: int = 3) -> str:
        browser = await self._ensure_browser()
        last_error = None
        for attempt in range(retries):
            context = await browser.new_context(
                user_agent=self.random_ua(),
                viewport=self.random_viewport(),
            )
            try:
                page = await context.new_page()
                await page.goto(url, wait_until="networkidle", timeout=30000)
                content = await page.content()
                return content
            except Exception as e:
                last_error = e
                logger.warning(f"Fetch attempt {attempt + 1}/{retries} failed: {e}")
                if attempt < retries - 1:
                    await asyncio.sleep(2 ** attempt * 2)
            finally:
                await context.close()
        raise RuntimeError(f"Failed to fetch {url}: {last_error}")

    async def close(self):
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = None
        self._playwright = None


_shared_fetcher: ReviewFetcher | None = None
_fetcher_lock = asyncio.Lock()


def get_shared_fetcher() -> ReviewFetcher:
    global _shared_fetcher
    if _shared_fetcher is None:
        _shared_fetcher = ReviewFetcher(headless=True)
    return _shared_fetcher


async def get_shared_fetcher_async() -> ReviewFetcher:
    global _shared_fetcher
    async with _fetcher_lock:
        if _shared_fetcher is None:
            _shared_fetcher = ReviewFetcher(headless=True)
        return _shared_fetcher


async def close_shared_fetcher():
    global _shared_fetcher
    if _shared_fetcher:
        await _shared_fetcher.close()
        _shared_fetcher = None
