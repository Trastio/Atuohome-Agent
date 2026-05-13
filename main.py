import os
import asyncio
import uvicorn
from dotenv import load_dotenv
load_dotenv(override=True)
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.storage.db import init_db, _engine
    from src.api.chat_routes import init_tools, init_components
    if _engine is None:
        init_db()
    init_tools()
    await init_components()
    import asyncio as _asyncio
    cleanup_task = _asyncio.create_task(_periodic_cleanup())
    preload_task = _asyncio.create_task(_preload_series_index())
    yield
    cleanup_task.cancel()
    preload_task.cancel()
    from src.scraper.fetcher import close_shared_fetcher
    from src.api.chat_routes import close_llm_client
    from src.api.autohome_api import close_autohome_api
    from src.nlp.tagger import close_tagger
    await close_shared_fetcher()
    await close_llm_client()
    await close_autohome_api()
    await close_tagger()


async def _preload_series_index():
    """启动时后台预构建车系索引，消除首次查询冷启动延迟"""
    try:
        await asyncio.sleep(2)
        from src.api.autohome_api import get_autohome_api
        api = await get_autohome_api()
        index = await api.build_series_index()
        logging.getLogger(__name__).info(f"车系索引预构建完成，共 {len(index)} 个车系")
    except asyncio.CancelledError:
        pass
    except Exception:
        logging.getLogger(__name__).warning("车系索引预构建失败", exc_info=True)


async def _periodic_cleanup():
    """Clean expired sessions every 6 hours."""
    from src.conversation.manager import get_session_manager
    while True:
        try:
            await asyncio.sleep(6 * 3600)
            count = get_session_manager().cleanup_expired_sessions()
            if count:
                logging.getLogger(__name__).info(f"Cleaned {count} expired sessions")
        except asyncio.CancelledError:
            break
        except Exception:
            logging.getLogger(__name__).warning("Periodic cleanup failed", exc_info=True)


app = FastAPI(title="汽车之家口碑分析 Agent", version="0.1.0", lifespan=lifespan)
# CORS: production uses specific origins via CORS_ORIGINS env var; dev defaults to all
_cors_origins = os.environ.get("CORS_ORIGINS", "*").split(",") or ["*"]
app.add_middleware(CORSMiddleware, allow_origins=_cors_origins, allow_methods=["*"], allow_headers=["*"])

from src.api.chat_routes import router as chat_router
app.include_router(chat_router)
from pathlib import Path
_tpl_dir = Path(__file__).parent / "src" / "web" / "templates"
_templates = None
if _tpl_dir.exists():
    _templates = Jinja2Templates(directory=str(_tpl_dir))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    if _templates is not None:
        return RedirectResponse(url="/chat")
    return RedirectResponse(url="/docs")


@app.get("/chat")
async def chat_page(request: Request):
    if _templates is None:
        return {"message": "Chat UI not available. Use the API endpoint /api/chat instead."}
    return _templates.TemplateResponse(request, "chat.html", {"request": request})


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
