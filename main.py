import os
import asyncio
import uvicorn
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from src.api.routes import router as api_router
from src.visualization.dashboard import build_dashboard_data_async

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.storage.db import init_db, _engine
    from src.api.chat_routes import init_tools
    if _engine is None:
        init_db()
    init_tools()
    # Schedule periodic cleanup
    import asyncio as _asyncio
    cleanup_task = _asyncio.create_task(_periodic_cleanup())
    yield
    cleanup_task.cancel()
    from src.scraper.fetcher import close_shared_fetcher
    from src.api.chat_routes import _llm_client
    await close_shared_fetcher()
    if _llm_client:
        await _llm_client.close()


async def _periodic_cleanup():
    """Clean expired sessions every 6 hours."""
    while True:
        try:
            await asyncio.sleep(6 * 3600)
            from src.conversation.manager import SessionManager
            count = SessionManager().cleanup_expired_sessions()
            if count:
                logging.getLogger(__name__).info(f"Cleaned {count} expired sessions")
        except asyncio.CancelledError:
            break
        except Exception:
            logging.getLogger(__name__).warning("Periodic cleanup failed", exc_info=True)


app = FastAPI(title="汽车之家口碑分析 Agent", version="0.1.0", lifespan=lifespan)
# CORS: production uses specific origins via CORS_ORIGINS env var; dev defaults to all
_cors_origins = os.environ.get("CORS_ORIGINS", "*").split(",")
app.add_middleware(CORSMiddleware, allow_origins=_cors_origins, allow_methods=["*"], allow_headers=["*"])
app.include_router(api_router)

from src.api.chat_routes import router as chat_router
app.include_router(chat_router)
from pathlib import Path
_tpl_dir = Path(__file__).parent / "src" / "web" / "templates"
templates = Jinja2Templates(directory=str(_tpl_dir))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard/{model_id}")
async def dashboard(request: Request, model_id: str):
    data = await build_dashboard_data_async(model_id)
    return templates.TemplateResponse(request, "dashboard.html", data)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
