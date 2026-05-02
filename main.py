import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from src.api.routes import router as api_router
from src.visualization.dashboard import build_dashboard_data

app = FastAPI(title="汽车之家口碑分析 Agent", version="0.1.0")
# 开发/演示阶段允许所有来源，正式部署时请替换为实际域名列表
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(api_router)

from src.api.chat_routes import router as chat_router, init_tools
app.include_router(chat_router)


@app.on_event("startup")
async def startup():
    from src.storage.db import init_db
    init_db()
    init_tools()


@app.on_event("shutdown")
async def shutdown():
    from src.scraper.fetcher import close_shared_fetcher
    await close_shared_fetcher()

from pathlib import Path
_tpl_dir = Path(__file__).parent / "src" / "web" / "templates"
templates = Jinja2Templates(directory=str(_tpl_dir))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard/{model_id}")
def dashboard(request: Request, model_id: str):
    data = build_dashboard_data(model_id)
    return templates.TemplateResponse(request, "dashboard.html", data)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
