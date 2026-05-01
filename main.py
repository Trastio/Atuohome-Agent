import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from src.api.routes import router as api_router
from src.visualization.dashboard import build_dashboard_data

app = FastAPI(title="汽车之家口碑分析 Agent", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(api_router)

templates = Jinja2Templates(directory="src/web/templates")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard/{model_id}")
def dashboard(request: Request, model_id: str):
    data = build_dashboard_data(model_id)
    return templates.TemplateResponse(request, "dashboard.html", data)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
