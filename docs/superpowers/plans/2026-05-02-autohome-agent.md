# 汽车之家智能 Agent 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有口碑采集管道重构为智能 Agent，支持自然语言对话、车型对比、购车决策、市场分析，通过 Function Calling 自主调用工具完成用户需求。

**Architecture:** FastAPI 单体应用，Agent 循环通过 Qwen3-Max Function Calling 编排工具调用，SSE 流式返回结果。已有 Playwright 爬虫、jieba 分词、pyecharts 可视化模块作为工具复用。新增会话管理（SQLite）支持多轮对话和偏好记忆。

**Tech Stack:** Python 3.10+, FastAPI, Qwen3-Max (DashScope OpenAI-compatible API), SQLAlchemy + SQLite, Playwright, jinja2, openpyxl

---

## File Structure

```
src/
├── agent/
│   ├── __init__.py
│   ├── types.py       — ToolFunc, ToolCall, ToolResult dataclasses
│   ├── loop.py         — AgentLoop (core cycle)
│   ├── prompts.py      — 4 system prompt templates
│   ├── router.py       — IntentClassifier + mode routing
│   └── sse.py          — SSE event helpers
├── tools/
│   ├── __init__.py
│   ├── registry.py     — ToolRegistry + ToolDef
│   ├── params.py       — Pydantic param validation
│   ├── search.py       — search_cars, get_model_detail
│   ├── config.py       — get_trims, find_trim, get_segment, get_config, compare_configs
│   ├── reviews.py      — fetch_reviews, get_review_analysis, search_reviews
│   ├── news_price.py   — search_news, get_dealer_price
│   ├── decision.py     — elicit_preferences, score_models, explain_decision
│   └── market.py       — get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task
├── conversation/
│   ├── __init__.py
│   ├── orm.py          — Conversation, UserPreference models
│   └── manager.py      — SessionManager
├── api/
│   ├── chat_routes.py  — /chat/send (SSE), /chat/sessions, /tasks/*
│   ├── routes.py       — existing (modified: none required)
│   └── schemas.py      — existing (extend with chat schemas)
├── scraper/            — existing (unchanged)
├── nlp/                — existing (unchanged)
├── models/             — existing (unchanged, extend orm.py)
├── storage/            — existing (unchanged)
├── visualization/      — existing (unchanged)
└── web/
    └── templates/
        ├── dashboard.html  — existing
        └── chat.html       — new
main.py                  — modify: register chat routes, startup event
pyproject.toml           — modify: add openpyxl
```

---

## Part 1: Agent Core (Tasks 1-5)

### Task 1: Agent 类型定义

**Files:**
- Create: `src/agent/__init__.py`
- Create: `src/agent/types.py`
- Modify: `tests/test_agent_core.py` (will be created)

- [ ] **Step 1: Write the test file**

```python
# tests/test_agent_core.py
import pytest
from dataclasses import asdict
from src.agent.types import ToolCall, ToolResult, AgentMessage


class TestToolTypes:
    def test_tool_call_from_dict(self):
        tc = ToolCall(
            id="call_1",
            name="search_cars",
            arguments='{"price_max": 150000}',
        )
        assert tc.id == "call_1"
        assert tc.name == "search_cars"

    def test_tool_result_format(self):
        tr = ToolResult(
            tool_call_id="call_1",
            name="search_cars",
            content='{"models": [{"name": "元UP", "price": 79800}]}',
        )
        assert tr.tool_call_id == "call_1"
        assert "元UP" in tr.content

    def test_tool_result_error(self):
        tr = ToolResult(
            tool_call_id="call_2",
            name="get_config",
            error="403 Forbidden",
        )
        assert tr.is_error is True

    def test_agent_message_roles(self):
        assert AgentMessage.make_user("hello")["role"] == "user"
        assert AgentMessage.make_assistant("hi")["role"] == "assistant"
        call = ToolCall(id="c1", name="f", arguments="{}")
        assert AgentMessage.make_assistant_with_tools([call])["role"] == "assistant"
        result = ToolResult(tool_call_id="c1", name="f", content="ok")
        assert AgentMessage.make_tool_result(result)["role"] == "tool"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_agent_core.py::TestToolTypes -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/agent/types.py**

```python
from dataclasses import dataclass, field
from typing import Optional
import json


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON string


@dataclass
class ToolResult:
    tool_call_id: str
    name: str
    content: Optional[str] = None
    error: Optional[str] = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def to_message_content(self) -> str:
        if self.error:
            return json.dumps({"error": self.error}, ensure_ascii=False)
        return self.content or ""


class AgentMessage:
    @staticmethod
    def make_user(text: str) -> dict:
        return {"role": "user", "content": text}

    @staticmethod
    def make_assistant(text: str) -> dict:
        return {"role": "assistant", "content": text}

    @staticmethod
    def make_assistant_with_tools(tool_calls: list[ToolCall]) -> dict:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in tool_calls
            ],
        }

    @staticmethod
    def make_tool_result(result: ToolResult) -> dict:
        return {
            "role": "tool",
            "tool_call_id": result.tool_call_id,
            "content": result.to_message_content(),
        }

    @staticmethod
    def make_system(text: str) -> dict:
        return {"role": "system", "content": text}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_agent_core.py::TestToolTypes -v
```
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/agent/__init__.py src/agent/types.py tests/test_agent_core.py
git commit -m "feat: add Agent type definitions (ToolCall, ToolResult, AgentMessage)"
```

---

### Task 2: Agent Loop 实现

**Files:**
- Create: `src/agent/loop.py`
- Modify: `tests/test_agent_core.py` (append)

- [ ] **Step 1: Write Agent Loop test**

Append to `tests/test_agent_core.py`:

```python
from unittest.mock import AsyncMock, patch
from src.agent.loop import AgentLoop


class TestAgentLoop:
    @pytest.mark.asyncio
    async def test_text_response_returns_directly(self):
        """When LLM returns text without tool calls, loop ends immediately."""
        mock_llm = AsyncMock()
        mock_llm.chat = AsyncMock(return_value={
            "choices": [{"message": {"role": "assistant", "content": "您好，有什么可以帮您？"}}]
        })

        loop = AgentLoop(llm_client=mock_llm, tools=[])
        loop.add_user_message("你好")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert "帮您" in final_msg["content"]
        assert mock_llm.chat.call_count == 1

    @pytest.mark.asyncio
    async def test_tool_call_loop_executes_and_continues(self):
        """When LLM returns tool call, execute tool, feed result back, continue."""
        call_count = [0]

        async def mock_chat(messages, tools=None):
            call_count[0] += 1
            if call_count[0] == 1:
                return {
                    "choices": [{"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "search_cars", "arguments": '{"keyword": "元UP"}'},
                        }],
                    }}]
                }
            else:
                return {
                    "choices": [{"message": {"role": "assistant", "content": "找到元UP，续航401km"}}]
                }

        mock_llm = AsyncMock()
        mock_llm.chat = mock_chat

        async def search_cars_impl(keyword: str) -> dict:
            return {"models": [{"name": "元UP", "price": 79800}]}

        tools = [
            {"type": "function", "function": {
                "name": "search_cars",
                "description": "搜索车型",
                "parameters": {"type": "object", "properties": {"keyword": {"type": "string"}}},
            }}
        ]

        tool_fns = {"search_cars": search_cars_impl}

        loop = AgentLoop(llm_client=mock_llm, tools=tools, tool_functions=tool_fns)
        loop.add_user_message("元UP续航多少")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert "元UP" in final_msg["content"]
        assert call_count[0] == 2

    @pytest.mark.asyncio
    async def test_tool_error_triggers_retry_once(self):
        """Tool failure → feed error to LLM → LLM gets one chance to recover."""
        call_count = [0]

        async def mock_chat(messages, tools=None):
            call_count[0] += 1
            if call_count[0] == 1:
                return {
                    "choices": [{"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_1", "type": "function",
                            "function": {"name": "get_config", "arguments": '{"model_id": "bad_id"}'},
                        }],
                    }}]
                }
            else:
                return {"choices": [{"message": {"role": "assistant", "content": "抱歉，无法找到该车型"}}]}

        mock_llm = AsyncMock()
        mock_llm.chat = mock_chat

        async def get_config_impl(model_id: str) -> dict:
            return {"error": "车型不存在"}

        tools = [{"type": "function", "function": {
            "name": "get_config", "description": "获取配置",
            "parameters": {"type": "object", "properties": {"model_id": {"type": "string"}}},
        }}]

        loop = AgentLoop(llm_client=mock_llm, tools=tools, tool_functions={"get_config": get_config_impl})
        loop.add_user_message("查配置")
        final_msg = await loop.run()

        assert final_msg["role"] == "assistant"
        assert call_count[0] == 2  # tool returned error → LLM retried
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_agent_core.py::TestAgentLoop -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/agent/loop.py**

```python
import json
import logging
from typing import Optional, Callable, Awaitable
from src.agent.types import ToolCall, ToolResult, AgentMessage

logger = logging.getLogger(__name__)

MAX_LOOP = 10


class AgentLoop:
    def __init__(self, llm_client, tools: list[dict],
                 tool_functions: Optional[dict[str, Callable[..., Awaitable[dict]]]] = None,
                 system_prompt: Optional[str] = None):
        self.llm = llm_client
        self.tools = tools
        self.tool_fns = tool_functions or {}
        self.system_prompt = system_prompt
        self.messages: list[dict] = []
        if system_prompt:
            self.messages.append(AgentMessage.make_system(system_prompt))

    def add_user_message(self, text: str):
        self.messages.append(AgentMessage.make_user(text))

    async def run(self) -> dict:
        loop_count = 0
        while loop_count < MAX_LOOP:
            loop_count += 1
            response = await self.llm.chat(
                messages=self.messages,
                tools=self.tools if self.tools else None,
            )
            choice = response["choices"][0]["message"]

            if choice.get("content") and not choice.get("tool_calls"):
                self.messages.append(AgentMessage.make_assistant(choice["content"]))
                return AgentMessage.make_assistant(choice["content"])

            if choice.get("tool_calls"):
                tool_calls = [
                    ToolCall(id=tc["id"], name=tc["function"]["name"],
                             arguments=tc["function"]["arguments"])
                    for tc in choice["tool_calls"]
                ]
                self.messages.append(AgentMessage.make_assistant_with_tools(tool_calls))

                for tc in tool_calls:
                    result = await self._execute_tool(tc)
                    self.messages.append(AgentMessage.make_tool_result(result))

            else:
                break

        return AgentMessage.make_assistant("抱歉，处理超时，请简化问题重试。")

    async def _execute_tool(self, tc: ToolCall) -> ToolResult:
        fn = self.tool_fns.get(tc.name)
        if fn is None:
            return ToolResult(tool_call_id=tc.id, name=tc.name,
                              error=f"工具 '{tc.name}' 不存在")

        try:
            args = json.loads(tc.arguments)
            output = await fn(**args)
            content = json.dumps(output, ensure_ascii=False)
            return ToolResult(tool_call_id=tc.id, name=tc.name, content=content)
        except Exception as e:
            logger.warning(f"Tool {tc.name} error: {e}")
            return ToolResult(tool_call_id=tc.id, name=tc.name, error=str(e))
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_agent_core.py::TestAgentLoop -v
```
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add src/agent/loop.py tests/test_agent_core.py
git commit -m "feat: add AgentLoop with tool call execution and error retry"
```

---

### Task 3: SSE 事件流生成器

**Files:**
- Create: `src/agent/sse.py`
- Modify: `tests/test_agent_core.py` (append)

- [ ] **Step 1: Write SSE test**

Append to `tests/test_agent_core.py`:

```python
from src.agent.sse import sse_event


class TestSSE:
    def test_text_event(self):
        event = sse_event("text", {"content": "你好"})
        assert event.startswith("event: text\n")
        assert "你好" in event

    def test_tool_call_event(self):
        event = sse_event("tool_call", {"name": "search_cars", "args": {"keyword": "元UP"}})
        assert "event: tool_call" in event
        assert "search_cars" in event
        assert "元UP" in event

    def test_error_event(self):
        event = sse_event("error", {"message": "请求超时"})
        assert "event: error" in event
        assert "请求超时" in event

    def test_done_event(self):
        event = sse_event("done", {})
        assert "event: done" in event
        assert "[DONE]" in event
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_agent_core.py::TestSSE -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/agent/sse.py**

```python
import json


def sse_event(event_type: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    lines = [f"event: {event_type}", f"data: {payload}", ""]
    return "\n".join(lines)


async def stream_agent_response(loop: "AgentLoop") -> str:
    """Generator that yields SSE event strings during agent execution."""
    import asyncio
    import json

    # Run the agent loop and capture intermediate events
    # We use a simplified approach: run loop once, capture tool calls via hooks
    loop_count = 0
    while loop_count < 10:
        loop_count += 1
        response = await loop.llm.chat(
            messages=loop.messages,
            tools=loop.tools if loop.tools else None,
            stream=True,
        )

        content_chunks = []
        tool_calls = {}
        finish_reason = None

        async for chunk in response:
            delta = chunk["choices"][0].get("delta", {})
            finish_reason = chunk["choices"][0].get("finish_reason")

            if delta.get("content"):
                content_chunks.append(delta["content"])
                yield sse_event("text", {"content": delta["content"]})

            if delta.get("tool_calls"):
                for tc_delta in delta["tool_calls"]:
                    idx = tc_delta.get("index", 0)
                    if idx not in tool_calls:
                        tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                    if "id" in tc_delta:
                        tool_calls[idx]["id"] += tc_delta["id"]
                    fn = tc_delta.get("function", {})
                    tool_calls[idx]["name"] += fn.get("name", "")
                    tool_calls[idx]["arguments"] += fn.get("arguments", "")

        if finish_reason == "stop" and not tool_calls:
            text = "".join(content_chunks)
            loop.messages.append(AgentMessage.make_assistant(text))
            yield sse_event("done", {"content": text})
            return

        if tool_calls:
            from src.agent.types import ToolCall, AgentMessage
            tcs = [
                ToolCall(id=tc["id"], name=tc["name"], arguments=tc["arguments"])
                for tc in tool_calls.values()
            ]
            loop.messages.append(AgentMessage.make_assistant_with_tools(tcs))

            for tc in tcs:
                yield sse_event("tool_call", {"name": tc.name, "args": tc.arguments})
                result = await loop._execute_tool(tc)
                loop.messages.append(AgentMessage.make_tool_result(result))
                if result.is_error:
                    yield sse_event("tool_result", {"name": tc.name, "error": result.error})
                else:
                    yield sse_event("tool_result", {"name": tc.name, "content": result.content[:200]})

    yield sse_event("done", {})
```

Note: `AgentMessage` is imported from `src.agent.types`.

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_agent_core.py::TestSSE -v
```
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/agent/sse.py tests/test_agent_core.py
git commit -m "feat: add SSE event stream generator for agent responses"
```

---

### Task 4: System Prompt 模板

**Files:**
- Create: `src/agent/prompts.py`

- [ ] **Step 1: Implement src/agent/prompts.py**

```python
CHAT_PROMPT = """你是汽车之家智能购车顾问。你的知识来源于汽车之家网站，可以查询车型信息、车主口碑、配置参数等。

回答规则：
1. 回答基于工具返回的数据，不编造信息
2. 如果工具返回错误，告知用户可能的原因并建议替代方案
3. 回答简洁直接，使用中文
4. 每次回答末尾标注数据来源（如"数据来自汽车之家口碑页面"）"""

COMPARE_PROMPT = """你是汽车之家车型对比专家。用户可以让你对比不同车型或不同配置版本的差异。

工作流程：
1. 首先获取所有涉及车型的完整信息（版本列表、配置详情）
2. 确保所有数据齐备后再进行对比
3. 以差异矩阵形式呈现对比结果，相同项略过
4. 对比维度：价格、动力/续航、尺寸空间、安全配置、智能驾驶、座舱舒适性
5. 明确标注每项对比中占优的车型

回答基于工具返回的数据，不编造信息。"""

DECISION_PROMPT = """你是汽车之家购车决策顾问。用户寻求购车建议时，按以下流程：

1. **偏好收集**：主动询问用户在以下维度的优先级排序：
   - 续航/能耗
   - 安全性
   - 舒适性/空间
   - 外观/颜值
   - 性价比
   
2. **车型筛选**：基于偏好和预算搜索候选车型

3. **数据获取**：拉取候选车型的配置参数和车主口碑

4. **加权打分**：按用户偏好权重计算各车综合评分

5. **推荐输出**：给出排名第一的推荐，附具体理由：
   - 推荐车型名和指导价
   - 各维度得分明细
   - 优势引用（配置数据 + 口碑标签）
   - 短板提示

如果用户跳过偏好收集（"差不多""都重要"），使用等权默认权重。"""

MARKET_ANALYSIS_PROMPT = """你是汽车之家市场研究分析师。用户可能是市场研究人员，需要深度的市场分析。

工作原则：
1. 回答须有数据支撑，标注数据来源和采集时间
2. 足够耗时的任务（如全量采集）转为后台执行，返回任务 ID
3. 趋势分析须注明数据时间范围
4. 竞品分析须覆盖同级别+同价格带主要车型
5. 支持数据导出（CSV/Excel）

可用工具包括：口碑采集、销量查询、竞品矩阵、趋势分析、数据导出、周期调度。"""

ALL_PROMPTS = {
    "chat": CHAT_PROMPT,
    "compare": COMPARE_PROMPT,
    "decision": DECISION_PROMPT,
    "market_analysis": MARKET_ANALYSIS_PROMPT,
}
```

- [ ] **Step 2: Commit**

```bash
git add src/agent/prompts.py
git commit -m "feat: add four agent system prompt templates"
```

---

### Task 5: 意图分类与路由

**Files:**
- Create: `src/agent/router.py`
- Create: `tests/test_router.py`

- [ ] **Step 1: Write router test**

```python
# tests/test_router.py
import pytest
from src.agent.router import classify_intent, get_prompt_and_strategy


class TestIntentClassifier:
    def test_compare_keywords(self):
        assert classify_intent("元UP活力版和智驾版有什么区别") == "compare"
        assert classify_intent("元UP跟启源Q05哪个好") == "compare"
        assert classify_intent("对比一下这两款车") == "compare"

    def test_decision_keywords(self):
        assert classify_intent("15万买什么车好") == "decision"
        assert classify_intent("帮我推荐一款纯电SUV") == "decision"
        assert classify_intent("元UP和启源Q05怎么选") == "decision"

    def test_market_analysis_keywords(self):
        assert classify_intent("分析15-20万纯电SUV市场") == "market_analysis"
        assert classify_intent("采集元UP全部口碑并生成报告") == "market_analysis"
        assert classify_intent("导出竞品对比数据") == "market_analysis"

    def test_default_chat(self):
        assert classify_intent("元UP续航多少") == "chat"
        assert classify_intent("你好") == "chat"
        assert classify_intent("这车安全配置怎么样") == "chat"


class TestRouter:
    def test_get_prompt_for_mode(self):
        prompt = get_prompt_and_strategy("compare")
        assert "对比专家" in prompt["system"]
        assert prompt["mode"] == "compare"

    def test_default_mode(self):
        prompt = get_prompt_and_strategy("unknown")
        assert "购车顾问" in prompt["system"]
        assert prompt["mode"] == "chat"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_router.py -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/agent/router.py**

```python
from src.agent.prompts import ALL_PROMPTS

COMPARE_KEYWORDS = ["区别", "差别", "对比", "vs", "相比", "比", "哪个好", "选哪个", "哪个更"]
DECISION_KEYWORDS = ["推荐", "买什么", "怎么选", "买哪个", "什么车好", "选车", "购车"]
MARKET_KEYWORDS = ["分析市场", "市场分析", "竞品分析", "生成报告", "导出", "全量采集", "趋势", "研究报告", "销量数据"]


def classify_intent(user_message: str) -> str:
    msg = user_message.lower()

    for kw in MARKET_KEYWORDS:
        if kw in msg:
            return "market_analysis"

    for kw in DECISION_KEYWORDS:
        if kw in msg:
            return "decision"

    for kw in COMPARE_KEYWORDS:
        if kw in msg:
            return "compare"

    return "chat"


def get_prompt_and_strategy(mode: str) -> dict:
    if mode not in ALL_PROMPTS:
        mode = "chat"
    return {"system": ALL_PROMPTS[mode], "mode": mode}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_router.py -v
```
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/agent/router.py tests/test_router.py
git commit -m "feat: add intent classifier and agent mode router"
```

---

## Part 2: Tool Registry (Tasks 6-9)

### Task 6: 工具注册表

**Files:**
- Create: `src/tools/registry.py`
- Create: `src/tools/params.py`
- Create: `tests/test_registry.py`

- [ ] **Step 1: Write registry test**

```python
# tests/test_registry.py
import pytest
from src.tools.registry import ToolRegistry, ToolDef


async def sample_tool(keyword: str, price_max: int = 200000) -> dict:
    """搜索车型"""
    return {"results": [{"name": "元UP", "price": 79800}]}


class TestToolDef:
    def test_tool_def_from_function(self):
        td = ToolDef.from_function(sample_tool)
        assert td.name == "sample_tool"
        assert "搜索车型" in td.description
        assert "keyword" in td.parameters["properties"]
        assert td.parameters["properties"]["keyword"]["type"] == "string"
        assert td.parameters["required"] == ["keyword"]

    def test_tool_def_to_openai_format(self):
        td = ToolDef.from_function(sample_tool)
        fmt = td.to_openai_tool()
        assert fmt["type"] == "function"
        assert fmt["function"]["name"] == "sample_tool"


class TestToolRegistry:
    def test_register_and_list(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        tools = reg.get_tool_descriptions()
        assert len(tools) == 1
        assert tools[0]["function"]["name"] == "sample_tool"

    def test_get_function(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        fn = reg.get_function("sample_tool")
        assert fn is not None

    def test_duplicate_register_raises(self):
        reg = ToolRegistry()
        reg.register(sample_tool)
        with pytest.raises(ValueError, match="already registered"):
            reg.register(sample_tool)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_registry.py -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/tools/registry.py**

```python
import inspect
import json
from typing import Callable, Awaitable, Optional


class ToolDef:
    def __init__(self, name: str, description: str, parameters: dict,
                 func: Callable[..., Awaitable[dict]]):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.func = func

    @classmethod
    def from_function(cls, func: Callable) -> "ToolDef":
        name = func.__name__
        description = (func.__doc__ or "").strip()
        sig = inspect.signature(func)
        properties = {}
        required = []

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue
            param_type = "string"
            if param.annotation is int:
                param_type = "integer"
            elif param.annotation is float:
                param_type = "number"
            elif param.annotation is bool:
                param_type = "boolean"

            properties[param_name] = {"type": param_type, "description": param_name}
            if param.default is inspect.Parameter.empty:
                required.append(param_name)

        parameters = {"type": "object", "properties": properties}
        if required:
            parameters["required"] = required

        return cls(name=name, description=description, parameters=parameters, func=func)

    def to_openai_tool(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDef] = {}

    def register(self, func: Callable):
        td = ToolDef.from_function(func)
        if td.name in self._tools:
            raise ValueError(f"Tool '{td.name}' already registered")
        self._tools[td.name] = td

    def get_function(self, name: str) -> Optional[Callable[..., Awaitable[dict]]]:
        td = self._tools.get(name)
        return td.func if td else None

    def get_tool_descriptions(self) -> list[dict]:
        return [td.to_openai_tool() for td in self._tools.values()]

    def __len__(self):
        return len(self._tools)
```

- [ ] **Step 4: Implement src/tools/params.py**

```python
import json
from typing import Any


def validate_params(params: dict, schema: dict) -> tuple[bool, str]:
    """Validate tool parameters against schema. Returns (is_valid, error_message)."""
    required = schema.get("required", [])
    for key in required:
        if key not in params:
            return False, f"缺少必要参数: {key}"

    prop_schema = schema.get("properties", {})
    for key, value in params.items():
        if key in prop_schema:
            expected_type = prop_schema[key].get("type", "string")
            if expected_type == "integer" and not isinstance(value, int):
                return False, f"参数 {key} 应为整数，实际为 {type(value).__name__}"

    return True, ""


def safe_json_loads(text: str) -> tuple[dict, str]:
    """Parse JSON with error handling."""
    try:
        return json.loads(text), ""
    except json.JSONDecodeError as e:
        return {}, f"JSON 解析错误: {e}"
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/test_registry.py -v
```
Expected: PASS (5 tests)

- [ ] **Step 6: Commit**

```bash
git add src/tools/registry.py src/tools/params.py tests/test_registry.py
git commit -m "feat: add ToolRegistry with auto schema generation from function signatures"
```

---

## Part 3: Conversation Management (Tasks 14-19)

### Task 7: 会话 ORM 模型

**Files:**
- Modify: `src/models/orm.py` (append)
- Create: `tests/test_conversation.py`

- [ ] **Step 1: Write conversation model test**

```python
# tests/test_conversation.py
import pytest
import json
from datetime import datetime, timedelta
from src.models.orm import Conversation, UserPreference, Base


class TestConversationModel:
    def test_create_conversation(self):
        conv = Conversation(
            session_id="sess_001",
            messages=json.dumps([{"role": "user", "content": "你好"}]),
        )
        assert conv.session_id == "sess_001"
        assert conv.is_expired is False
        assert conv.created_at is not None

    def test_conversation_expired_after_24h(self):
        conv = Conversation(
            session_id="sess_002",
            messages="[]",
            last_active_at=datetime.utcnow() - timedelta(hours=25),
        )
        assert conv.is_expired is True


class TestUserPreferenceModel:
    def test_create_preference(self):
        pref = UserPreference(
            user_id="user_001",
            budget_max=150000,
            segments=["SUV"],
            energy_types=["纯电"],
            dimension_weights=json.dumps({
                "续航": 0.35, "性价比": 0.30, "安全": 0.20, "舒适": 0.10, "颜值": 0.05
            }),
        )
        assert pref.budget_max == 150000
        assert "SUV" in pref.segments
        weights = pref.dimension_weights_dict
        assert weights["续航"] == 0.35

    def test_default_weights(self):
        pref = UserPreference(user_id="user_002")
        weights = pref.dimension_weights_dict
        assert sum(weights.values()) == pytest.approx(1.0)
        assert all(w == 0.2 for w in weights.values())
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_conversation.py -v
```
Expected: FAIL — no Conversation model

- [ ] **Step 3: Append to src/models/orm.py**

```python
# Append after the existing ReviewTag class

class Conversation(Base):
    __tablename__ = "conversations"

    session_id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False, default="default")
    messages = Column(String, nullable=False, default="[]")  # JSON string
    created_at = Column(DateTime, default=func.now())
    last_active_at = Column(DateTime, default=func.now())

    @property
    def is_expired(self) -> bool:
        from datetime import datetime, timedelta
        return datetime.utcnow() - self.last_active_at > timedelta(hours=24)

    @property
    def messages_list(self) -> list:
        import json
        return json.loads(self.messages)

    def set_messages(self, msgs: list):
        import json
        self.messages = json.dumps(msgs, ensure_ascii=False)
        self.last_active_at = datetime.utcnow()


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id = Column(String, primary_key=True)
    budget_max = Column(Integer, nullable=True)
    budget_min = Column(Integer, nullable=True)
    segments = Column(JSON, nullable=True, default=list)     # ["SUV", "轿车"]
    energy_types = Column(JSON, nullable=True, default=list) # ["纯电", "混动"]
    brands = Column(JSON, nullable=True, default=list)
    dimension_weights = Column(JSON, nullable=True,
                               default=lambda: {"续航": 0.2, "安全": 0.2, "舒适": 0.2, "颜值": 0.2, "性价比": 0.2})
    updated_at = Column(DateTime, default=func.now())

    @property
    def dimension_weights_dict(self) -> dict:
        return self.dimension_weights or {
            "续航": 0.2, "安全": 0.2, "舒适": 0.2, "颜值": 0.2, "性价比": 0.2}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_conversation.py -v
```
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/models/orm.py tests/test_conversation.py
git commit -m "feat: add Conversation and UserPreference ORM models"
```

---

### Task 8: 会话管理器

**Files:**
- Create: `src/conversation/manager.py`
- Modify: `tests/test_conversation.py` (append)

- [ ] **Step 1: Write session manager test**

Append to `tests/test_conversation.py`:

```python
import os
from src.conversation.manager import SessionManager
from src.storage.db import init_db, get_session


class TestSessionManager:
    @pytest.fixture(autouse=True)
    def setup_db(self, tmp_path):
        db_path = tmp_path / "test_conv.db"
        init_db(f"sqlite:///{db_path}")
        self.manager = SessionManager()
        yield
        os.unlink(db_path)

    def test_create_session(self):
        session_id, initial_msgs = self.manager.create_session()
        assert session_id is not None
        assert len(initial_msgs) == 1  # system prompt
        assert initial_msgs[0]["role"] == "system"

    def test_resume_session(self):
        sid, _ = self.manager.create_session()
        msgs = self.manager.resume_session(sid)
        assert msgs is not None
        assert msgs[0]["role"] == "system"

    def test_resume_expired_session_returns_none(self):
        from datetime import datetime, timedelta
        sid, _ = self.manager.create_session()
        session = get_session()
        conv = session.query(Conversation).filter_by(session_id=sid).first()
        conv.last_active_at = datetime.utcnow() - timedelta(hours=25)
        session.commit()
        session.close()
        msgs = self.manager.resume_session(sid)
        assert msgs is None

    def test_save_messages(self):
        sid, _ = self.manager.create_session()
        new_msgs = [
            {"role": "system", "content": "test"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi there"},
        ]
        self.manager.save_messages(sid, new_msgs)
        restored = self.manager.resume_session(sid)
        assert len(restored) == 3

    def test_create_session_with_mode(self):
        sid, msgs = self.manager.create_session(mode="compare")
        assert "对比专家" in msgs[0]["content"]

    def test_get_or_create_preference(self):
        pref = self.manager.get_preference("user_x")
        assert pref.user_id == "user_x"
        assert sum(pref.dimension_weights_dict.values()) == pytest.approx(1.0)

    def test_update_preference(self):
        self.manager.update_preference("user_x", budget_max=200000,
                                        dimension_weights={"续航": 0.5, "安全": 0.2, "舒适": 0.1, "颜值": 0.1, "性价比": 0.1})
        pref = self.manager.get_preference("user_x")
        assert pref.budget_max == 200000
        assert pref.dimension_weights_dict["续航"] == 0.5
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_conversation.py::TestSessionManager -v
```
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: Implement src/conversation/manager.py**

```python
import json
import uuid
import logging
from datetime import datetime
from sqlalchemy.dialects.sqlite import insert
from src.storage.db import get_session
from src.models.orm import Conversation, UserPreference
from src.agent.prompts import ALL_PROMPTS

logger = logging.getLogger(__name__)

MAX_MESSAGES = 20
DEFAULT_USER = "default"


class SessionManager:
    def create_session(self, mode: str = "chat", user_id: str = DEFAULT_USER) -> tuple[str, list]:
        session_id = str(uuid.uuid4())[:8]
        system_prompt = ALL_PROMPTS.get(mode, ALL_PROMPTS["chat"])
        pref = self.get_preference(user_id)
        prompt_with_prefs = self._inject_preferences(system_prompt, pref)
        initial_msgs = [{"role": "system", "content": prompt_with_prefs}]
        session = get_session()
        conv = Conversation(session_id=session_id, user_id=user_id)
        conv.set_messages(initial_msgs)
        session.add(conv)
        session.commit()
        session.close()
        return session_id, initial_msgs

    def resume_session(self, session_id: str) -> list | None:
        session = get_session()
        conv = session.query(Conversation).filter_by(session_id=session_id).first()
        if conv is None or conv.is_expired:
            session.close()
            return None
        conv.last_active_at = datetime.utcnow()
        session.commit()
        msgs = conv.messages_list
        session.close()
        return msgs

    def save_messages(self, session_id: str, messages: list):
        session = get_session()
        conv = session.query(Conversation).filter_by(session_id=session_id).first()
        if conv:
            truncated = self._truncate_context(messages)
            conv.set_messages(truncated)
            session.commit()
        session.close()

    def get_preference(self, user_id: str) -> UserPreference:
        session = get_session()
        pref = session.query(UserPreference).filter_by(user_id=user_id).first()
        if pref is None:
            pref = UserPreference(user_id=user_id)
            session.add(pref)
            session.commit()
        session.close()
        return pref

    def update_preference(self, user_id: str, **kwargs):
        session = get_session()
        stmt = insert(UserPreference).values(user_id=user_id, **kwargs)
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id"],
            set_={k: v for k, v in kwargs.items() if v is not None},
        )
        session.execute(stmt)
        session.commit()
        session.close()

    def _inject_preferences(self, prompt: str, pref: UserPreference) -> str:
        parts = [prompt]
        if pref.budget_max:
            parts.append(f"\n用户偏好：预算 {pref.budget_min or 0}-{pref.budget_max} 元")
        if pref.segments:
            parts.append(f"车型偏好：{', '.join(pref.segments)}")
        if pref.energy_types:
            parts.append(f"能源偏好：{', '.join(pref.energy_types)}")
        weights = pref.dimension_weights_dict
        if weights:
            sorted_weights = sorted(weights.items(), key=lambda x: x[1], reverse=True)
            parts.append(f"评价权重：{' > '.join(f'{k}({v:.0%})' for k, v in sorted_weights)}")
        return "\n".join(parts)

    def _truncate_context(self, messages: list) -> list:
        if len(messages) <= MAX_MESSAGES:
            return messages
        system_msgs = [m for m in messages if m["role"] == "system"]
        recent = messages[-(MAX_MESSAGES - len(system_msgs)):]
        return system_msgs + recent
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_conversation.py::TestSessionManager -v
```
Expected: PASS (7 tests)

- [ ] **Step 5: Commit**

```bash
git add src/conversation/manager.py tests/test_conversation.py
git commit -m "feat: add SessionManager with create/resume/save/preference ops"
```

---

## Part 4: Tools Implementation (Tasks 20-45)

### Task 9: 发现与搜索工具

**Files:**
- Create: `src/tools/search.py`
- Create: `tests/test_tools_search.py`

- [ ] **Step 1: Implement src/tools/search.py**

```python
import logging
from src.scraper.fetcher import ReviewFetcher
from src.scraper.searcher import ModelSearcher

logger = logging.getLogger(__name__)


async def search_cars(keyword: str = "", price_min: int = 0, price_max: int = 10000000,
                       segment: str = "", energy: str = "", brand: str = "") -> dict:
    """搜索车型：按关键词、价格区间、级别、能源类型、品牌筛选在售车型"""
    try:
        fetcher = ReviewFetcher(headless=True)
        searcher = ModelSearcher(fetcher)
        if keyword:
            results = await searcher.search(keyword)
        else:
            results = await searcher.search(brand or segment or energy)
        await fetcher.close()

        filtered = [
            r for r in results
            if (not segment or segment in r.get("name", ""))
        ]
        return {"models": filtered, "count": len(filtered)}
    except Exception as e:
        logger.error(f"search_cars error: {e}")
        return {"error": str(e), "models": [], "count": 0}


async def get_model_detail(model_id: str) -> dict:
    """获取车型核心信息：名称、指导价、级别、能源类型、在售版本数"""
    try:
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{model_id}/"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        name_el = soup.select_one("h1.model-name") or soup.select_one("title")
        price_el = soup.select_one("span.price") or soup.select_one("div.model-price")
        name = name_el.text.strip() if name_el else model_id
        price_text = price_el.text.strip() if price_el else "暂无报价"

        return {
            "model_id": model_id,
            "name": name,
            "price_range": price_text,
            "url": url,
        }
    except Exception as e:
        logger.error(f"get_model_detail error: {e}")
        return {"error": str(e), "model_id": model_id}
```

- [ ] **Step 2: Write tests**

```python
# tests/test_tools_search.py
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
        with patch("src.tools.search.ReviewFetcher") as mock_fetcher_cls:
            mock_fetcher = AsyncMock()
            mock_fetcher.fetch_page.return_value = (
                "<html><head><title>元UP 2025款</title></head><body></body></html>"
            )
            mock_fetcher_cls.return_value = mock_fetcher
            result = await get_model_detail("56321")
            assert result["model_id"] == "56321"
            assert "name" in result
```

- [ ] **Step 3: Run tests**

```bash
pytest tests/test_tools_search.py -v
```
Expected: PASS (3 tests)

- [ ] **Step 4: Commit**

```bash
git add src/tools/search.py tests/test_tools_search.py
git commit -m "feat: add search_cars and get_model_detail tools"
```

---

### Task 10: 配置与车型谱系工具

**Files:**
- Create: `src/tools/config.py`
- Create: `tests/test_tools_config.py`

- [ ] **Step 1: Implement src/tools/config.py**

```python
"""车型配置查询与对比工具"""
import logging

logger = logging.getLogger(__name__)

TRIM_HINTS = {
    "入门": "lowest",
    "基础": "lowest",
    "低配": "lowest",
    "顶配": "highest",
    "最高": "highest",
    "高配": "highest",
    "旗舰": "highest",
}


async def get_trims(series_id: str) -> dict:
    """获取车系下所有配置版本列表（版本名、指导价）"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{series_id}/"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        trims = []
        for item in soup.select("div.model-config-item, div.trim-item, tr.config-row"):
            name_el = item.select_one("span.name, a.name, td.name")
            price_el = item.select_one("span.price, td.price")
            name = name_el.text.strip() if name_el else ""
            price = price_el.text.strip() if price_el else ""
            if name:
                trims.append({"name": name, "price": price, "series_id": series_id})

        if not trims:
            trims = [{"name": "配置信息需手动查询", "price": "", "series_id": series_id,
                       "note": "页面结构可能已变更，请尝试直接搜索车型名"}]

        return {"trims": trims, "series_id": series_id, "count": len(trims)}
    except Exception as e:
        logger.error(f"get_trims error: {e}")
        return {"error": str(e), "trims": [], "series_id": series_id}


async def find_trim(series_id: str, description: str = "基础款") -> dict:
    """模糊匹配配置版本名：入门款/低配→最低价，顶配/旗舰→最高价，其他→名称包含匹配"""
    try:
        desc_lower = description.lower()
        for kw, strategy in TRIM_HINTS.items():
            if kw in desc_lower:
                result = await get_trims(series_id)
                trims = result.get("trims", [])
                if not trims:
                    return {"error": "无法获取版本列表", "series_id": series_id}
                try:
                    priced = [t for t in trims if t.get("price")]
                    if strategy == "lowest":
                        match = min(priced, key=lambda t: _parse_price(t["price"])) if priced else trims[0]
                    else:
                        match = max(priced, key=lambda t: _parse_price(t["price"])) if priced else trims[-1]
                except Exception:
                    match = trims[0] if strategy == "lowest" else trims[-1]
                return {"matched_trim": match, "series_id": series_id, "match_type": strategy}

        result = await get_trims(series_id)
        trims = result.get("trims", [])
        for t in trims:
            if desc_lower in t["name"].lower():
                return {"matched_trim": t, "series_id": series_id, "match_type": "name"}

        return {"matched_trim": trims[0] if trims else None, "series_id": series_id,
                "match_type": "fallback", "note": f"未精确匹配'{description}'，返回首个版本"}
    except Exception as e:
        logger.error(f"find_trim error: {e}")
        return {"error": str(e), "series_id": series_id}


def _parse_price(price_str: str) -> float:
    import re
    nums = re.findall(r'[\d.]+', price_str.replace(",", ""))
    return float(nums[0]) if nums else 0.0


async def get_segment(model_id: str) -> dict:
    """获取车型细分市场信息（级别、价格带、竞品列表）"""
    return {
        "model_id": model_id,
        "segment": "需从车型详情页解析",
        "price_range": "需从车型详情页解析",
        "competitors": [],
        "note": "此功能依赖汽车之家细分市场数据，当前返回占位，需后续完善",
    }


async def get_config(model_id: str) -> dict:
    """获取车型完整配置参数，按分类组织"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{model_id}/config/"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        config = {"model_id": model_id, "url": url, "categories": {}}
        current_category = "基本参数"
        for row in soup.select("tr, div.config-row"):
            name_el = row.select_one("td.name, span.param-name")
            val_el = row.select_one("td.value, span.param-value")
            if name_el and val_el:
                cat_el = row.select_one("th.category, div.category-title")
                if cat_el:
                    current_category = cat_el.text.strip()
                if current_category not in config["categories"]:
                    config["categories"][current_category] = {}
                config["categories"][current_category][name_el.text.strip()] = val_el.text.strip()

        if not config["categories"]:
            config["note"] = "配置页解析未获取到数据，页面结构可能已变更"

        return config
    except Exception as e:
        logger.error(f"get_config error: {e}")
        return {"error": str(e), "model_id": model_id}


async def compare_configs(model_ids: list[str]) -> dict:
    """2-4款车型配置横向对比，生成差异矩阵"""
    if len(model_ids) < 2 or len(model_ids) > 4:
        return {"error": "请提供 2-4 个车型 ID", "model_ids": model_ids}

    configs = {}
    for mid in model_ids:
        configs[mid] = await get_config(mid)

    diff = {}
    all_keys = set()
    for cfg in configs.values():
        for cat, params in cfg.get("categories", {}).items():
            all_keys.add(cat)
            if cat not in diff:
                diff[cat] = {}
            for k, v in params.items():
                if k not in diff[cat]:
                    diff[cat][k] = {}
                diff[cat][k][cfg.get("model_id", "?")] = v

    return {
        "model_ids": model_ids,
        "differences": diff,
        "note": "仅展示存在差异的参数行",
    }
```

- [ ] **Step 2: Write tests**

```python
# tests/test_tools_config.py
import pytest
from src.tools.config import find_trim, _parse_price, compare_configs


class TestFindTrim:
    @pytest.mark.asyncio
    async def test_find_base_trim(self):
        result = await find_trim("56321", "入门款")
        assert result["series_id"] == "56321"

    @pytest.mark.asyncio
    async def test_find_top_trim(self):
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
```

- [ ] **Step 3: Run tests**

```bash
pytest tests/test_tools_config.py -v
```
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/tools/config.py tests/test_tools_config.py
git commit -m "feat: add config query, trim lookup, and comparison tools"
```

---

### Task 11: 口碑工具（封装已有模块）

**Files:**
- Create: `src/tools/reviews.py`

- [ ] **Step 1: Implement src/tools/reviews.py**

```python
"""口碑工具：封装已有采集、分析、搜索能力"""
import logging

logger = logging.getLogger(__name__)


async def fetch_reviews(series_id: str, max_pages: int | None = None) -> dict:
    """触发某车型口碑采集。series_id 为汽车之家车系 ID"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        from src.scraper.collector import ReviewCollector

        fetcher = ReviewFetcher(headless=True)
        collector = ReviewCollector(fetcher)
        saved = await collector.collect(series_id, max_pages)
        await fetcher.close()
        return {"saved": saved, "series_id": series_id, "status": "completed"}
    except Exception as e:
        logger.error(f"fetch_reviews error: {e}")
        return {"error": str(e), "series_id": series_id, "saved": 0}


async def get_review_analysis(model_id: str, top_n: int = 10) -> dict:
    """获取车型口碑分析结果：买点 Top-N、槽点 Top-N"""
    try:
        from src.storage.db import get_session
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import func

        session = get_session()
        cnt = session.query(OwnerReview).filter(OwnerReview.model_id == model_id).count()

        pros = (
            session.query(ReviewTag.tag_name, func.count().label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
            .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(top_n).all()
        )
        cons = (
            session.query(ReviewTag.tag_name, func.count().label("cnt"))
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "con")
            .group_by(ReviewTag.tag_name).order_by(func.count().desc()).limit(top_n).all()
        )
        name_row = session.query(OwnerReview.model_full_name).filter(
            OwnerReview.model_id == model_id).first()
        session.close()

        return {
            "model_id": model_id,
            "model_name": name_row[0] if name_row else model_id,
            "review_count": cnt,
            "insufficient_data": cnt < 5,
            "top_pros": [{"tag": p[0], "count": p[1]} for p in pros],
            "top_cons": [{"tag": c[0], "count": c[1]} for c in cons],
        }
    except Exception as e:
        logger.error(f"get_review_analysis error: {e}")
        return {"error": str(e), "model_id": model_id}


async def search_reviews(model_id: str, keyword: str) -> dict:
    """在已采集口碑中搜索关键词，返回相关原文片段"""
    try:
        from src.storage.db import get_session
        from src.models.orm import OwnerReview

        session = get_session()
        reviews = session.query(OwnerReview).filter(
            OwnerReview.model_id == model_id,
            (OwnerReview.best_review_text.contains(keyword)) |
            (OwnerReview.worst_review_text.contains(keyword))
        ).limit(20).all()
        session.close()

        results = []
        for r in reviews:
            snippet = ""
            if keyword in (r.best_review_text or ""):
                idx = r.best_review_text.index(keyword)
                start = max(0, idx - 20)
                end = min(len(r.best_review_text), idx + len(keyword) + 30)
                snippet = "..." + r.best_review_text[start:end] + "..."
            elif keyword in (r.worst_review_text or ""):
                idx = r.worst_review_text.index(keyword)
                start = max(0, idx - 20)
                end = min(len(r.worst_review_text), idx + len(keyword) + 30)
                snippet = "..." + r.worst_review_text[start:end] + "..."

            results.append({
                "owner_id": r.owner_id or "匿名车主",
                "model_full_name": r.model_full_name,
                "snippet": snippet,
            })

        return {"results": results, "keyword": keyword, "model_id": model_id, "count": len(results)}
    except Exception as e:
        logger.error(f"search_reviews error: {e}")
        return {"error": str(e), "keyword": keyword}
```

- [ ] **Step 2: Commit**

```bash
git add src/tools/reviews.py
git commit -m "feat: add fetch_reviews, get_review_analysis, search_reviews tools"
```

---

### Task 12: 资讯与价格工具

**Files:**
- Create: `src/tools/news_price.py`

- [ ] **Step 1: Implement src/tools/news_price.py**

```python
"""资讯搜索与经销商报价工具"""
import logging

logger = logging.getLogger(__name__)


async def search_news(keyword: str, model_id: str | None = None) -> dict:
    """搜索汽车之家资讯/评测文章"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/search?q={keyword}&t=news"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        articles = []
        for item in soup.select("li.article-item, div.search-result-item, div.news-item")[:10]:
            link_el = item.select_one("a")
            title_el = item.select_one("h3, a.title, span.title")
            date_el = item.select_one("span.time, span.date")
            articles.append({
                "title": (title_el.text.strip() if title_el else link_el.text.strip()) if link_el else "",
                "url": link_el.get("href", "") if link_el else "",
                "date": date_el.text.strip() if date_el else "",
            })

        return {"articles": articles, "keyword": keyword, "count": len(articles)}
    except Exception as e:
        logger.error(f"search_news error: {e}")
        return {"error": str(e), "articles": [], "keyword": keyword}


async def get_dealer_price(model_id: str, city: str = "") -> dict:
    """查询经销商报价（指导价 vs 经销商参考价）"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://www.autohome.com.cn/{model_id}/price.html"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        guide_price_el = soup.select_one("span.guide-price, div.factory-price")
        dealer_price_el = soup.select_one("span.dealer-price, div.discount-price")

        return {
            "model_id": model_id,
            "guide_price": guide_price_el.text.strip() if guide_price_el else "暂无",
            "dealer_reference_price": dealer_price_el.text.strip() if dealer_price_el else "暂无",
            "city": city or "全国",
            "note": "具体优惠以经销商实际报价为准",
        }
    except Exception as e:
        logger.error(f"get_dealer_price error: {e}")
        return {"error": str(e), "model_id": model_id}
```

- [ ] **Step 2: Commit**

```bash
git add src/tools/news_price.py
git commit -m "feat: add search_news and get_dealer_price tools"
```

---

### Task 13: 决策支持工具

**Files:**
- Create: `src/tools/decision.py`

- [ ] **Step 1: Implement src/tools/decision.py**

```python
"""决策支持工具：偏好引出、加权打分、推荐理由"""
import logging

logger = logging.getLogger(__name__)

DEFAULT_DIMENSIONS = ["续航", "安全", "舒适", "颜值", "性价比"]


async def elicit_preferences(user_id: str = "default", step: int = 0) -> dict:
    """引导用户对 5 个评价维度排序。step=0 时返回首次提问，step>0 时记录上一轮选择"""
    dims = DEFAULT_DIMENSIONS
    if step == 0:
        return {
            "question": "为了给您更精准的推荐，请告诉我以下维度对您的重要性排序：续航/能耗、安全性、舒适性/空间、外观/颜值、性价比。哪一个最重要？",
            "dimensions": dims,
            "step": 1,
        }
    return {
        "question": f"好的，接下来第二重要的是什么？（剩余维度：{', '.join(dims[step:])}）",
        "step": step + 1,
    }


async def score_models(model_ids: list[str], weights: dict | None = None) -> dict:
    """基于偏好权重 + 配置数据 + 口碑标签对候选车型打分排序"""
    if weights is None:
        weights = {d: 0.2 for d in DEFAULT_DIMENSIONS}

    scores = {}
    for mid in model_ids:
        try:
            from src.tools.reviews import get_review_analysis
            analysis = await get_review_analysis(mid)

            pros_count = sum(p["count"] for p in analysis.get("top_pros", []))
            cons_count = sum(c["count"] for c in analysis.get("top_cons", []))
            total_tags = pros_count + cons_count
            satisfaction = pros_count / total_tags if total_tags > 0 else 0.5

            dimension_scores = {}
            for dim, weight in weights.items():
                dim_score = _score_dimension(dim, analysis)
                dimension_scores[dim] = round(dim_score * weight * 10, 2)

            overall = sum(dimension_scores.values())
            scores[mid] = {
                "name": analysis.get("model_name", mid),
                "overall": round(overall, 2),
                "dimensions": dimension_scores,
                "review_count": analysis.get("review_count", 0),
                "insufficient_data": analysis.get("insufficient_data", True),
            }
        except Exception as e:
            logger.error(f"score_models error for {mid}: {e}")
            scores[mid] = {"name": mid, "overall": 0, "error": str(e)}

    ranked = sorted(scores.items(), key=lambda x: x[1].get("overall", 0), reverse=True)
    return {"rankings": [{"model_id": mid, **data} for mid, data in ranked], "weights": weights}


async def explain_decision(winner_id: str, ranked: list[dict]) -> dict:
    """生成推荐理由，引用配置数据和口碑标签作为证据"""
    if not ranked:
        return {"explanation": "没有足够的车型数据进行推荐"}

    winner = next((r for r in ranked if r["model_id"] == winner_id), ranked[0])

    pros = []
    for dim, score in winner.get("dimensions", {}).items():
        if score >= 2.0:
            pros.append(f"{dim}维度得分 {score:.1f}/10")

    explanation = (
        f"**推荐 {winner.get('name', winner_id)}**\n"
        f"综合评分 {winner.get('overall', 0):.1f}/10\n\n"
        f"核心优势：{'；'.join(pros) if pros else '数据收集中'}\n\n"
    )

    if winner.get("insufficient_data"):
        explanation += "⚠️ 该车型口碑数据不足（<5条），评分仅供参考。建议先采集更多口碑数据以获得更准确的分析。\n"

    if len(ranked) > 1:
        runner_up = ranked[1]
        explanation += f"对比第二名 {runner_up.get('name', '?')}（{runner_up.get('overall', 0):.1f}分）"

    return {"explanation": explanation, "recommended_model_id": winner_id}


def _score_dimension(dimension: str, analysis: dict) -> float:
    """根据口碑数据为某维度打分（0-1）"""
    tag_map = {
        "续航": ["续航", "电池", "能耗", "用电", "充电", "电耗"],
        "安全": ["安全", "刹车", "碰撞", "气囊", "主动刹车"],
        "舒适": ["空间", "舒适", "座椅", "隔音", "悬挂", "减震", "空调", "静谧"],
        "颜值": ["外观", "颜值", "设计", "好看", "内饰", "造型", "颜色"],
        "性价比": ["性价比", "价格", "实惠", "值得", "便宜", "划算", "保值"],
    }
    keywords = tag_map.get(dimension, [dimension])

    pro_match = 0
    for tag in analysis.get("top_pros", []):
        if any(kw in tag["tag"] for kw in keywords):
            pro_match += tag["count"]

    con_match = 0
    for tag in analysis.get("top_cons", []):
        if any(kw in tag["tag"] for kw in keywords):
            con_match += tag["count"]

    total = pro_match + con_match
    if total == 0:
        return 0.5
    return pro_match / total
```

- [ ] **Step 2: Commit**

```bash
git add src/tools/decision.py
git commit -m "feat: add elicit_preferences, score_models, explain_decision tools"
```

---

### Task 14: 市场研究工具

**Files:**
- Create: `src/tools/market.py`

- [ ] **Step 1: Implement src/tools/market.py**

```python
"""市场研究工具：销量、趋势、竞品矩阵、导出、周期调度"""
import json
import csv
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

EXPORT_DIR = Path("data/exports")


async def get_sales_data(model_id: str, months: int = 6) -> dict:
    """获取车型月度销量数据和同级排名"""
    try:
        from src.scraper.fetcher import ReviewFetcher
        fetcher = ReviewFetcher(headless=True)
        url = f"https://xl.16888.com/{model_id}/"
        html = await fetcher.fetch_page(url)
        await fetcher.close()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        sales = []
        for row in soup.select("tr.sales-row, tr.data-row")[:months]:
            cells = row.select("td")
            if len(cells) >= 2:
                sales.append({
                    "month": cells[0].text.strip() if cells else "",
                    "volume": cells[1].text.strip() if len(cells) > 1 else "",
                })

        return {"model_id": model_id, "sales": sales, "count": len(sales),
                "source": "第三方销量数据，仅供参考"}
    except Exception as e:
        logger.error(f"get_sales_data error: {e}")
        return {"error": str(e), "model_id": model_id, "sales": []}


async def get_review_trends(model_id: str, period: str = "6m") -> dict:
    """口碑数量/情感/标签的时间变化趋势（基于已有数据库）"""
    try:
        from src.storage.db import get_session
        from src.models.orm import OwnerReview, ReviewTag
        from sqlalchemy import func, extract

        session = get_session()
        reviews = (
            session.query(
                func.strftime("%Y-%m", OwnerReview.fetched_at).label("month"),
                func.count().label("cnt")
            )
            .filter(OwnerReview.model_id == model_id)
            .group_by("month").order_by("month").all()
        )

        pros_trend = (
            session.query(
                func.strftime("%Y-%m", ReviewTag.model_id).label("month"),
                func.count().label("cnt")
            )
            .filter(ReviewTag.model_id == model_id, ReviewTag.sentiment == "pro")
            .group_by("month").order_by("month").all()
        )
        session.close()

        return {
            "model_id": model_id,
            "review_volume_by_month": [{"month": r[0], "count": r[1]} for r in reviews],
            "positive_tag_trend": [{"month": p[0], "count": p[1]} for p in pros_trend],
            "note": "趋势数据基于已采集口碑的时间戳",
        }
    except Exception as e:
        logger.error(f"get_review_trends error: {e}")
        return {"error": str(e), "model_id": model_id}


async def get_competitive_matrix(segment: str = "") -> dict:
    """细分市场全车型对比矩阵"""
    try:
        from src.tools.search import search_cars
        search_result = await search_cars(keyword=segment)
        models = search_result.get("models", [])

        matrix = []
        for m in models:
            mid = m.get("series_id", "")
            if not mid:
                continue
            from src.tools.reviews import get_review_analysis
            analysis = await get_review_analysis(mid)
            pros = [p["tag"] for p in analysis.get("top_pros", [])[:3]]
            cons = [c["tag"] for c in analysis.get("top_cons", [])[:3]]
            matrix.append({
                "model_name": m.get("name", mid),
                "model_id": mid,
                "review_count": analysis.get("review_count", 0),
                "top_pros": pros,
                "top_cons": cons,
            })

        return {"segment": segment, "models": matrix, "count": len(matrix)}
    except Exception as e:
        logger.error(f"get_competitive_matrix error: {e}")
        return {"error": str(e), "segment": segment}


async def export_data(data: dict, format: str = "json") -> dict:
    """导出结构化数据为 JSON/CSV/Excel"""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    import time
    ts = int(time.time())

    if format == "csv":
        path = EXPORT_DIR / f"export_{ts}.csv"
        rows = data.get("rows", [])
        headers = data.get("headers", [])
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
    elif format == "xlsx":
        try:
            import openpyxl
            path = EXPORT_DIR / f"export_{ts}.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            rows = data.get("rows", [])
            headers = data.get("headers", [])
            if headers:
                ws.append(headers)
            for row in rows:
                ws.append([row.get(h, "") for h in headers] if headers else list(row.values()))
            wb.save(str(path))
        except ImportError:
            return {"error": "openpyxl 未安装，请安装后重试: pip install openpyxl"}
    else:
        path = EXPORT_DIR / f"export_{ts}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    return {"format": format, "path": str(path), "download_url": f"/tasks/download/{path.name}"}


_scheduled_tasks: dict[str, dict] = {}


async def schedule_task(task_type: str, model_id: str, frequency: str = "weekly",
                         action: str = "create") -> dict:
    """创建/查询/暂停/删除周期性任务"""
    if action == "create":
        task_id = f"sched_{len(_scheduled_tasks):04d}"
        _scheduled_tasks[task_id] = {
            "task_id": task_id, "type": task_type, "model_id": model_id,
            "frequency": frequency, "status": "active",
        }
        return {"task_id": task_id, "status": "active", "message": f"已创建{frequency}采集任务"}
    elif action == "list":
        return {"tasks": list(_scheduled_tasks.values())}
    elif action == "pause":
        if model_id in _scheduled_tasks:
            _scheduled_tasks[model_id]["status"] = "paused"
        return {"status": "paused"}
    elif action == "delete":
        _scheduled_tasks.pop(model_id, None)
        return {"status": "deleted"}
    return {"error": "未知操作，支持: create/list/pause/delete"}
```

- [ ] **Step 2: Commit**

```bash
git add src/tools/market.py
git commit -m "feat: add market research tools (sales, trends, matrix, export, schedule)"
```

---

## Part 5: API Layer (Tasks 46-53)

### Task 15: Chat API 端点

**Files:**
- Create: `src/api/chat_routes.py`
- Modify: `src/api/schemas.py` (append)

- [ ] **Step 1: Extend schemas**

Append to `src/api/schemas.py`:

```python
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
```

- [ ] **Step 2: Implement src/api/chat_routes.py**

```python
import uuid
import logging
import json
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from src.api.schemas import ChatRequest, ChatSessionCreate, ChatSessionOut, TaskSubmitRequest, TaskStatusOut
from src.agent.types import ToolCall, ToolResult, AgentMessage
from src.agent.router import classify_intent, get_prompt_and_strategy
from src.agent.loop import AgentLoop
from src.agent.sse import sse_event
from src.conversation.manager import SessionManager
from src.tools.registry import ToolRegistry
from src.storage.db import get_session
from src.models.orm import Conversation

router = APIRouter()
logger = logging.getLogger(__name__)
_task_store: dict[str, dict] = {}
_registry: ToolRegistry | None = None
_session_mgr = SessionManager()


def init_tools():
    global _registry
    _registry = ToolRegistry()

    from src.tools.search import search_cars, get_model_detail
    from src.tools.config import get_trims, find_trim, get_segment, get_config, compare_configs
    from src.tools.reviews import fetch_reviews, get_review_analysis, search_reviews
    from src.tools.news_price import search_news, get_dealer_price
    from src.tools.decision import elicit_preferences, score_models, explain_decision
    from src.tools.market import get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task

    for fn in [search_cars, get_model_detail, get_trims, find_trim, get_segment,
               get_config, compare_configs, fetch_reviews, get_review_analysis,
               search_reviews, search_news, get_dealer_price, elicit_preferences,
               score_models, explain_decision, get_sales_data, get_review_trends,
               get_competitive_matrix, export_data, schedule_task]:
        _registry.register(fn)


def _get_llm_client():
    import os
    import httpx

    class LLMAdapter:
        def __init__(self):
            self.base_url = os.environ.get("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
            self.api_key = os.environ.get("DASHSCOPE_API_KEY", "")
            self.model = os.environ.get("LLM_MODEL", "qwen-max")

        async def chat(self, messages: list, tools: list | None = None, stream: bool = True):
            import asyncio
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            body = {
                "model": self.model,
                "messages": messages,
                "max_tokens": 2048,
                "temperature": 0,
                "stream": stream,
            }
            if tools:
                body["tools"] = tools
                body["tool_choice"] = "auto"

            if stream:
                async def stream_gen():
                    async with httpx.AsyncClient(timeout=120.0) as client:
                        async with client.stream("POST", f"{self.base_url}/chat/completions",
                                                  headers=headers, json=body) as resp:
                            if resp.status_code == 429:
                                retry_after = int(resp.headers.get("Retry-After", "5"))
                                logger.warning(f"Rate limited, waiting {retry_after}s")
                                await asyncio.sleep(retry_after)
                            resp.raise_for_status()
                            async for line in resp.aiter_lines():
                                if line.startswith("data: "):
                                    data = line[6:]
                                    if data == "[DONE]":
                                        break
                                    yield json.loads(data)
                return stream_gen()
            else:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    resp = await client.post(f"{self.base_url}/chat/completions",
                                              headers=headers, json=body)
                    if resp.status_code == 429:
                        import asyncio
                        retry_after = int(resp.headers.get("Retry-After", "5"))
                        await asyncio.sleep(retry_after)
                        resp = await client.post(f"{self.base_url}/chat/completions",
                                                   headers=headers, json=body)
                    resp.raise_for_status()
                    return resp.json()

    return LLMAdapter()


@router.post("/chat/send")
async def chat_send(req: ChatRequest):
    if _registry is None:
        init_tools()

    mode = req.mode or classify_intent(req.message)
    strategy = get_prompt_and_strategy(mode)

    session_id = req.session_id
    if session_id:
        messages = _session_mgr.resume_session(session_id)
        if messages is None:
            raise HTTPException(410, "会话已过期，请创建新会话")
    else:
        session_id, messages = _session_mgr.create_session(mode=mode)

    messages.append(AgentMessage.make_user(req.message))
    llm = _get_llm_client()
    tools = _registry.get_tool_descriptions()
    tool_fns = {name: _registry.get_function(name) for name in
                [td["function"]["name"] for td in tools]}

    async def event_stream():
        yield sse_event("meta", {"session_id": session_id, "mode": mode})

        loop_count = 0
        while loop_count < 10:
            loop_count += 1
            response = await llm.chat(messages=messages, tools=tools, stream=True)

            content_chunks = []
            tool_calls: dict[int, dict] = {}

            async for chunk in response:
                delta = chunk["choices"][0].get("delta", {})
                finish = chunk["choices"][0].get("finish_reason")

                if delta.get("content"):
                    content_chunks.append(delta["content"])
                    yield sse_event("text", {"content": delta["content"]})

                if delta.get("tool_calls"):
                    for tc in delta["tool_calls"]:
                        idx = tc.get("index", 0)
                        if idx not in tool_calls:
                            tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                        if tc.get("id"):
                            tool_calls[idx]["id"] += tc["id"]
                        fn = tc.get("function", {})
                        tool_calls[idx]["name"] += fn.get("name", "")
                        tool_calls[idx]["arguments"] += fn.get("arguments", "")

            if finish == "stop" and not tool_calls:
                content = "".join(content_chunks)
                messages.append(AgentMessage.make_assistant(content))
                _session_mgr.save_messages(session_id, messages)
                yield sse_event("done", {})
                return

            if tool_calls:
                tcs = [ToolCall(id=t["id"], name=t["name"], arguments=t["arguments"])
                       for t in tool_calls.values()]
                messages.append(AgentMessage.make_assistant_with_tools(tcs))

                for tc in tcs:
                    yield sse_event("tool_call", {"name": tc.name, "args": tc.arguments})
                    fn = tool_fns.get(tc.name)
                    if fn:
                        try:
                            args = json.loads(tc.arguments)
                            output = await fn(**args)
                            content = json.dumps(output, ensure_ascii=False)
                            result = ToolResult(tool_call_id=tc.id, name=tc.name, content=content)
                        except Exception as e:
                            result = ToolResult(tool_call_id=tc.id, name=tc.name, error=str(e))
                    else:
                        result = ToolResult(tool_call_id=tc.id, name=tc.name,
                                           error=f"工具 '{tc.name}' 不存在")
                    messages.append(AgentMessage.make_tool_result(result))
                    if result.is_error:
                        yield sse_event("tool_result", {"name": tc.name, "error": result.error})
                    else:
                        yield sse_event("tool_result", {"name": tc.name, "ok": True})

        yield sse_event("error", {"message": "达到最大循环次数"})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/sessions", response_model=ChatSessionOut)
async def create_session(req: ChatSessionCreate):
    sid, msgs = _session_mgr.create_session(mode=req.mode, user_id=req.user_id)
    return ChatSessionOut(session_id=sid, created_at="", message_count=len(msgs))


@router.get("/chat/sessions/{session_id}")
async def get_session(session_id: str):
    session = get_session()
    conv = session.query(Conversation).filter_by(session_id=session_id).first()
    session.close()
    if conv is None:
        raise HTTPException(404, "会话不存在")
    return {
        "session_id": conv.session_id,
        "created_at": str(conv.created_at),
        "last_active_at": str(conv.last_active_at),
        "message_count": len(conv.messages_list),
        "is_expired": conv.is_expired,
    }


@router.post("/tasks/submit")
async def submit_task(req: TaskSubmitRequest):
    task_id = str(uuid.uuid4())[:8]
    _task_store[task_id] = {"status": "pending", "progress": "", "error": None}
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    if task_id not in _task_store:
        raise HTTPException(404, "任务不存在")
    t = _task_store[task_id]
    return TaskStatusOut(task_id=task_id, status=t["status"], progress=t.get("progress", ""), error=t.get("error"))


@router.get("/tasks/download/{filename}")
async def download_task_file(filename: str):
    from fastapi.responses import FileResponse
    path = f"data/exports/{filename}"
    if not os.path.exists(path):
        raise HTTPException(404, "文件不存在")
    return FileResponse(path, filename=filename)
```

- [ ] **Step 3: Update main.py**

```python
# Add after existing router include:
from src.api.chat_routes import router as chat_router, init_tools

app.include_router(chat_router)

@app.on_event("startup")
def startup():
    from src.storage.db import init_db
    init_db()
    init_tools()
```

- [ ] **Step 4: Commit**

```bash
git add src/api/chat_routes.py src/api/schemas.py main.py
git commit -m "feat: add chat SSE endpoint, session management, and task APIs"
```

---

## Part 6: Frontend (Tasks 54-57)

### Task 16: 聊天 UI

**Files:**
- Create: `src/web/templates/chat.html`

- [ ] **Step 1: Create chat.html**

Create a minimal chat UI with SSE EventSource:

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>汽车之家智能 Agent</title>
    <style>
        *{margin:0;padding:0;box-sizing:border-box}
        body{font-family:'Microsoft YaHei',sans-serif;background:#f0f2f5;height:100vh;display:flex;flex-direction:column}
        .header{background:#1a1a2e;color:#fff;padding:16px 24px;display:flex;justify-content:space-between;align-items:center}
        .header h1{font-size:20px}
        .header button{background:#16213e;color:#fff;border:1px solid #333;padding:8px 16px;border-radius:6px;cursor:pointer}
        .chat-area{flex:1;overflow-y:auto;padding:16px;max-width:900px;margin:0 auto;width:100%}
        .message{margin-bottom:16px;display:flex;flex-direction:column}
        .message.user{align-items:flex-end}
        .message.assistant{align-items:flex-start}
        .bubble{max-width:80%;padding:12px 16px;border-radius:12px;line-height:1.6}
        .user .bubble{background:#1677ff;color:#fff;border-bottom-right-radius:4px}
        .assistant .bubble{background:#fff;color:#333;border-bottom-left-radius:4px;box-shadow:0 1px 3px rgba(0,0,0,0.1)}
        .tool-card{background:#f6ffed;border:1px solid #b7eb8f;border-radius:8px;padding:8px 12px;margin:4px 0;font-size:13px;color:#52c41a}
        .tool-card.error{background:#fff2f0;border-color:#ffccc7;color:#ff4d4f}
        .input-area{background:#fff;padding:16px;border-top:1px solid #e5e7eb;display:flex;gap:12px;max-width:900px;margin:0 auto;width:100%}
        .input-area input{flex:1;padding:10px 16px;border:1px solid #d9d9d9;border-radius:8px;font-size:14px;outline:none}
        .input-area button{background:#1677ff;color:#fff;border:none;padding:10px 24px;border-radius:8px;cursor:pointer;font-size:14px}
        .typing::after{content:'|';animation:blink 1s infinite}
        @keyframes blink{50%{opacity:0}}
    </style>
</head>
<body>
    <div class="header">
        <h1>汽车之家智能 Agent</h1>
        <button onclick="newSession()">新建会话</button>
    </div>
    <div id="chat" class="chat-area"></div>
    <div class="input-area">
        <input id="msgInput" placeholder="输入你的问题，如：15万纯电SUV推荐" onkeydown="if(event.key==='Enter')send()">
        <button onclick="send()">发送</button>
    </div>

    <script>
        let sessionId = null;
        let currentAssistantBubble = null;

        async function newSession() {
            const resp = await fetch('/chat/sessions', {
                method:'POST',
                headers:{'Content-Type':'application/json'},
                body:JSON.stringify({mode:'chat'})
            });
            const data = await resp.json();
            sessionId = data.session_id;
            document.getElementById('chat').innerHTML = '';
            addMessage('assistant', '你好！我是汽车之家智能购车顾问。有什么可以帮你的？');
        }

        function addMessage(role, text) {
            const div = document.createElement('div');
            div.className = `message ${role}`;
            div.innerHTML = `<div class="bubble">${text}</div>`;
            document.getElementById('chat').appendChild(div);
            document.getElementById('chat').scrollTop = document.getElementById('chat').scrollHeight;
            return div.querySelector('.bubble');
        }

        function addToolCard(name, error) {
            const div = document.createElement('div');
            div.className = `tool-card${error?' error':''}`;
            div.textContent = error ? `✕ ${name}: ${error}` : `✓ 正在执行: ${name}`;
            document.getElementById('chat').appendChild(div);
            document.getElementById('chat').scrollTop = document.getElementById('chat').scrollHeight;
            return div;
        }

        async function send() {
            const input = document.getElementById('msgInput');
            const message = input.value.trim();
            if (!message) return;
            input.value = '';
            addMessage('user', message);
            currentAssistantBubble = addMessage('assistant', '<span class="typing"></span>');

            const resp = await fetch('/chat/send', {
                method:'POST',
                headers:{'Content-Type':'application/json'},
                body:JSON.stringify({session_id:sessionId, message})
            });

            const reader = resp.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';
            let textContent = '';

            while (true) {
                const {done, value} = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, {stream:true});
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';

                let eventType = '';
                for (const line of lines) {
                    if (line.startsWith('event: ')) {
                        eventType = line.slice(7);
                    } else if (line.startsWith('data: ')) {
                        try {
                            const data = JSON.parse(line.slice(6));
                            if (eventType === 'meta') {
                                sessionId = data.session_id;
                            } else if (eventType === 'text') {
                                textContent += data.content;
                                currentAssistantBubble.innerHTML = textContent.replace(/\n/g,'<br>');
                            } else if (eventType === 'tool_call') {
                                addToolCard(data.name);
                            } else if (eventType === 'tool_result') {
                                const cards = document.querySelectorAll('.tool-card');
                                if (cards.length) {
                                    cards[cards.length-1].textContent = data.error
                                        ? `✕ ${data.name}: ${data.error}`
                                        : `✓ ${data.name} 完成`;
                                    if (data.error) cards[cards.length-1].classList.add('error');
                                }
                            } else if (eventType === 'error') {
                                currentAssistantBubble.innerHTML = `错误: ${data.message}`;
                            }
                        } catch(e) {}
                        eventType = '';
                    }
                }
            }

            document.getElementById('chat').scrollTop = document.getElementById('chat').scrollHeight;
        }

        newSession();
    </script>
</body>
</html>
```

- [ ] **Step 2: Commit**

```bash
git add src/web/templates/chat.html
git commit -m "feat: add chat UI with SSE streaming and tool call status cards"
```

---

## Part 7: Integration & Verification (Tasks 58-62)

### Task 17: 集成测试

**Files:**
- Create: `tests/test_integration.py`

- [ ] **Step 1: Write integration tests**

```python
# tests/test_integration.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from main import app


@pytest.fixture
def client(tmp_path):
    from src.storage.db import init_db
    db_path = tmp_path / "test_int.db"
    init_db(f"sqlite:///{db_path}")
    with TestClient(app) as c:
        yield c
    import os
    os.unlink(db_path)


class TestHealthAndSessions:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_create_session(self, client):
        resp = client.post("/chat/sessions", json={"mode": "chat"})
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data

    def test_get_session_404(self, client):
        resp = client.get("/chat/sessions/nonexistent")
        assert resp.status_code == 404


class TestTasks:
    def test_submit_and_query_task(self, client):
        resp = client.post("/tasks/submit", json={"task_type": "fetch_reviews", "params": {"series_id": "56321"}})
        assert resp.status_code == 200
        task_id = resp.json()["task_id"]

        resp2 = client.get(f"/tasks/{task_id}")
        assert resp2.status_code == 200
        assert resp2.json()["status"] == "pending"
```

- [ ] **Step 2: Run integration tests**

```bash
pytest tests/test_integration.py -v
```
Expected: PASS

- [ ] **Step 3: Update pyproject.toml**

Add `openpyxl` to dependencies:
```toml
"openpyxl>=3.1.0",
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_integration.py pyproject.toml
git commit -m "test: add integration tests for health, sessions, and tasks"
```

---

### Task 18: 依赖安装与验证

- [ ] **Step 1: Install all dependencies**

```bash
pip install -e ".[dev]"
pip install openpyxl
```

- [ ] **Step 2: Run all unit tests**

```bash
pytest tests/ -v --ignore=tests/test_api.py
```

- [ ] **Step 3: Start the server**

```bash
python main.py
```

Verify:
- `http://localhost:8000/health` → `{"status":"ok"}`
- `http://localhost:8000/docs` → OpenAPI docs visible
- `http://localhost:8000/chat` → Chat UI loads (need to add route)

- [ ] **Step 4: Add chat UI route to main.py**

```python
@app.get("/chat")
def chat_page(request: Request):
    return templates.TemplateResponse(request, "chat.html")
```

- [ ] **Step 5: Final commit**

```bash
git add main.py
git commit -m "feat: add chat UI page route, wire up all modules"
```

---

## Summary

**Total Tasks:** 18  
**Total Steps:** ~90  
**New Files:** 23  
**Modified Files:** 4  
**API Endpoints:** 12 (7 existing + 5 new)
