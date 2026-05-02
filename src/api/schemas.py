from pydantic import BaseModel, Field, ConfigDict
from datetime import date, datetime
from typing import Optional


class FetchRequest(BaseModel):
    input: str = Field(description="车型 URL 或关键词")
    max_pages: Optional[int] = Field(default=None, description="最大采集页数")


class FetchResponse(BaseModel):
    task_id: str
    status: str = "started"
    message: str


class TaskStatus(BaseModel):
    task_id: str
    status: str
    progress: str = ""
    error: Optional[str] = None


class ReviewTagOut(BaseModel):
    tag_name: str
    sentiment: str
    source_text: Optional[str] = None
    confidence: float


class ReviewOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    review_id: str
    owner_id: str
    model_full_name: str
    model_id: str
    purchase_date: Optional[date] = None
    best_review_text: str
    worst_review_text: str
    fetched_at: datetime
    tags: list[ReviewTagOut] = []


class ReviewListResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    model_id: str
    total: int
    page: int
    page_size: int
    reviews: list[ReviewOut]


class TagAggregation(BaseModel):
    tag: str
    count: int
    owner_count: int


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    model_id: str
    model_name: str
    review_count: int
    insufficient_data: bool
    top_pros: list[TagAggregation]
    top_cons: list[TagAggregation]


class VisualizationResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    model_id: str
    model_name: str
    review_count: int
    insufficient_data: bool
    bar_chart: dict
    pro_wordcloud_b64: str
    con_wordcloud_b64: str
    generated_at: str


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str
    mode: Optional[str] = None  # chat | compare | decision | market_analysis


class ChatSessionCreate(BaseModel):
    mode: Optional[str] = "chat"
    user_id: Optional[str] = "default"


class ChatSessionOut(BaseModel):
    session_id: str
    created_at: str
    message_count: int


class TaskSubmitRequest(BaseModel):
    task_type: str
    params: dict = {}


class TaskStatusOut(BaseModel):
    task_id: str
    status: str
    progress: str
    error: Optional[str] = None
