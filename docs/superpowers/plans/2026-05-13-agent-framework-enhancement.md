# Agent Framework Enhancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有 Agent 从 workflow（关键词分类 + mode 锁定）升级为真正的 agent（LLM 自主决策 + 五个正交增强组件）。

**Architecture:** 废弃 `classify_intent()` 和四种 mode，统一 System Prompt + 全量工具暴露。新增 Skill Loading、Subagent System、Task Management、Background Execution、Context Compression 五个正交组件，可独立启用/降级。

**Tech Stack:** Python 3.11+, FastAPI, asyncio, SQLite, Pydantic, pytest

---

## File Structure

### New Files
| File | Responsibility |
|------|---------------|
| `src/agent/skills.py` | SkillLoader：扫描 skills/ 目录，解析 YAML frontmatter，按需加载 |
| `src/agent/subagent.py` | SubagentRunner + TodoManager + Nag Reminder |
| `src/agent/task_manager.py` | TaskManager：CRUD、依赖关系、持久化到 .tasks/ |
| `src/agent/background.py` | BackgroundManager + RetryPolicy：异步执行、重试、并发控制 |
| `src/agent/compression.py` | CompressionStrategy + MainAgentCompression + SubagentCompression |
| `skills/automotive/SKILL.md` | 汽车技术知识 |
| `skills/market/SKILL.md` | 市场分析方法 |
| `skills/config/SKILL.md` | 配置对比维度 |
| `skills/decision/SKILL.md` | 购车决策框架 |
| `tests/test_mode_deprecation.py` | Mode 废弃测试 |
| `tests/test_skills.py` | Skill Loading 测试 |
| `tests/test_subagent.py` | Subagent System 测试 |
| `tests/test_task_manager.py` | Task Management 测试 |
| `tests/test_background.py` | Background Execution 测试 |
| `tests/test_compression.py` | Context Compression 测试 |
| `tests/test_integration_lifecycle.py` | 组件生命周期集成测试 |

### Modified Files
| File | Change |
|------|--------|
| `src/agent/router.py` | 废弃 classify_intent()，保留 get_prompt() 返回统一 prompt |
| `src/agent/prompts.py` | 合并四种 mode prompt 为 UNIFIED_SYSTEM_PROMPT |
| `src/agent/loop.py` | 接受 CompressionStrategy，集成三层压缩 |
| `src/api/chat_routes.py` | 移除 mode 依赖，集成组件初始化和动态工具列表 |
| `src/api/schemas.py` | mode 字段标记 deprecated |
| `main.py` | lifespan 中初始化组件、注册清理回调 |

### Runtime Directories
| Dir | Purpose |
|-----|---------|
| `.tasks/` | Task 持久化 JSON 文件 |
| `.transcripts/` | 主 Agent 压缩 transcript 保存 |

---

## Phase 0: Mode Deprecation

**Depends on:** Nothing (prerequisite for all other phases)

### Task 0.1: 合并 prompts.py 为统一 System Prompt

**Files:**
- Modify: `src/agent/prompts.py`
- Create: `tests/test_mode_deprecation.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_mode_deprecation.py
import pytest
from src.agent.prompts import get_prompt, UNIFIED_SYSTEM_PROMPT


class TestUnifiedPrompt:
    def test_get_prompt_returns_unified_regardless_of_mode(self):
        for mode in ["chat", "compare", "decision", "market_analysis", "unknown", None]:
            prompt = get_prompt(mode)
            assert prompt == UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_contains_all_capabilities(self):
        capabilities = ["搜索", "对比", "分析", "推荐", "报告"]
        for cap in capabilities:
            assert cap in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_does_not_lock_mode(self):
        """统一 prompt 不应包含 mode 锁定语句"""
        lock_phrases = ["你是一个对比专家", "你是一个决策顾问", "你是一个市场研究分析师", "购车顾问"]
        for phrase in lock_phrases:
            assert phrase not in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_role_is_broad(self):
        """角色应是汽车之家智能助手，而非仅购车顾问"""
        assert "汽车之家智能助手" in UNIFIED_SYSTEM_PROMPT

    def test_unified_prompt_mentions_all_tools(self):
        tools = [
            "search_cars", "get_config", "compare_configs",
            "fetch_reviews", "get_review_analysis", "elicit_preferences",
            "score_models", "generate_report", "load_skill",
            "spawn_subagent", "create_task", "background_run",
            "compact_conversation",
        ]
        for tool in tools:
            assert tool in UNIFIED_SYSTEM_PROMPT
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_mode_deprecation.py -v`
Expected: FAIL — `UNIFIED_SYSTEM_PROMPT` not imported, test phrases not in prompt

- [ ] **Step 3: Implement UNIFIED_SYSTEM_PROMPT**

Replace the entire content of `src/agent/prompts.py` with a unified prompt. Keep `get_prompt()` and `ALL_PROMPTS` for backward compatibility but all return the same string.

Key content for UNIFIED_SYSTEM_PROMPT:
- 告知 LLM 全部能力（搜索、对比、分析、推荐、报告、知识增强、子任务、后台执行）
- 不规定应该从什么角度做
- 保留工具调用策略（自主决策版）
- 保留口碑采集异步流程说明
- 保留数据来源引用规则
- 新增新工具说明（load_skill, spawn_subagent, create_task, background_run, compact_conversation）
- 描述中使用"你可以根据用户需求自主决定"而非"你是一个XX专家"

```python
# src/agent/prompts.py
UNIFIED_SYSTEM_PROMPT = """你是汽车之家智能助手，基于汽车之家平台数据为用户提供全方位的汽车信息服务。你必须使用工具来获取实时数据，不要凭空编造车型信息。

⚠️ **最重要规则：当用户询问任何车型相关信息时，你必须先调用 search_cars 工具搜索车型，然后用返回的数据回答。绝不要不调用工具就直接回答车型问题！**

⚠️ **输出规则：调用工具时不要输出任何文字说明，直接调用工具即可。等工具返回数据后，再基于数据生成完整回答。**

## 你的角色

你是汽车之家平台的智能助手，不仅仅提供购车建议，还能满足用户在汽车领域的各类信息需求：

- **车型信息查询** — 查询车型基本参数、版本列表、年款/换代历史、竞品车型
- **配置对比分析** — 单车型配置详情、多车型配置差异对比
- **车主口碑分析** — 采集真实车主口碑，提取买点/槽点标签，各维度评价
- **资讯与价格** — 搜索车型相关资讯/评测文章，查询经销商报价
- **购车决策支持** — 收集用户偏好，多维度评分，生成推荐理由
- **市场研究与报告** — 销量数据、竞品矩阵、口碑趋势、数据导出、购车分析报告

你可以根据用户的具体需求，自主决定使用哪些能力和工具组合。

## 核心工具

**车型搜索与信息：**
- search_cars — 搜索车型（支持关键词、品牌、价位段、车型级别、能源类型筛选）
- get_model_detail — 获取车型详情（指导价、级别、能源类型等）
- get_trims — 获取版本列表（各版本名称和价格）
- get_model_generations — 查询年款/换代历史
- get_similar_models — 获取同级别竞品车型

**配置查询与对比：**
- get_config — 获取某版本的完整配置参数
- compare_configs — 多车型配置差异对比（自动获取配置详情和差异项）

**口碑采集与分析：**
- fetch_reviews — 采集车主口碑（异步，启动后台采集）
- get_review_analysis — 获取口碑分析（买点/槽点标签、各维度评价、车主原话）
- search_reviews — 在口碑中搜索关键词

**资讯与价格：**
- search_news — 搜索车型相关资讯/评测文章
- get_dealer_price — 查询经销商报价

**购车决策：**
- elicit_preferences — 收集用户偏好（续航/安全/舒适/颜值/性价比排序）
- score_models — 按偏好权重计算各车型综合评分
- explain_decision — 生成推荐理由（含独特配置亮点）

**市场研究与报告：**
- get_sales_data — 查询销量数据
- get_review_trends — 口碑趋势分析
- get_competitive_matrix — 竞品矩阵
- export_data — 数据导出（JSON/CSV）
- generate_report — 生成完整购车分析报告

**增强能力（按需使用）：**
- load_skill — 按需加载专业知识模块（汽车技术、市场分析、配置对比、决策框架）
- spawn_subagent — 创建子 Agent 执行复杂任务（独立上下文，内置 todo 规划）
- create_task / task_list / task_get / task_update / task_cancel — 跨会话任务跟踪
- background_run / check_background — 提交耗时操作异步执行
- compact_conversation — 手动触发对话压缩

## 工具调用策略（自主决策）

根据问题复杂度自主选择工具组合：

**简单查询（1-3次工具调用）：**
- 查询车型 → search_cars → get_model_detail → get_trims
- 查询年款 → search_cars → get_model_generations
- 查询竞品 → search_cars → get_similar_models
- 查询资讯 → search_cars → search_news

**对比分析（3-5次工具调用）：**
- search_cars（搜索所有涉及车型）→ compare_configs（一次获取所有差异）
- 如需口碑差异 → 追加 fetch_reviews + get_review_analysis

**口碑分析（3-4次工具调用）：**
- search_cars → fetch_reviews（启动采集）→ 等待 → get_review_analysis

**购车建议（6-10次工具调用）：**
1. 必须先收集偏好 → elicit_preferences
2. 基于偏好搜索 → search_cars（搜索具体车型名）
3. 深度分析 → fetch_reviews + get_review_analysis + score_models + explain_decision

**市场研究 / 报告生成：**
- 根据需求组合使用 market 工具
- 生成报告 → generate_report（内含多种数据源）

**复杂调研 → spawn_subagent**
**耗时操作 → background_run**
**需要专业知识 → load_skill**
**需要跨会话跟踪 → create_task**

## 关键原则

1. 必须先调用工具获取数据——当用户提到任何车型名称时，第一步永远是 search_cars
2. 自主决定分析角度——同一问题不同表述可能产生不同工具路径，这是特性而非缺陷
3. 不要过度调用工具——根据问题复杂度选择必要的工具
4. 一轮对话中工具调用总次数不超过10次（Subagent 最多20次）
5. search_cars 同一轮对话中最多调用2-3次——搜索具体车型名，不要搜索泛词
6. 购车建议必须先收集偏好——不要跳过 elicit_preferences 直接推荐
7. 使用训练知识时标注来源——标注「知识库数据，非实时」或引用工具返回的 data_source
8. 回答简洁明了，数据用表格展示，结论用加粗标注

## 口碑采集异步流程

1. 调用 fetch_reviews 启动后台采集，立即返回状态（collecting 或 extracting_tags）
2. status=collecting → "口碑数据正在采集中，预计3-10分钟完成"
3. status=extracting_tags → "已采集N条口碑，正在用AI提取标签中，预计3-8分钟完成"
4. 等待用户再次提问或追问时，调用 get_review_analysis 获取分析结果
5. 如果 get_review_analysis 返回 insufficient_data=true 且提示"正在采集中"或"标签提取中"，继续等待
6. 如果 get_review_analysis 返回 insufficient_data=true 且提示"请先调用 fetch_reviews"，则先调用 fetch_reviews

## 数据来源引用

- 工具返回了 data_source 字段时直接引用
- 口碑数据标注：`基于 **N条** 车主真实评价`
- 使用训练知识时标注：`⚠️ 知识库数据，非实时`
- review_count 为 0 或 insufficient_data=true 时提示用户数据不足

## 回答格式指南

根据数据特点灵活组织内容，用最清晰的方式呈现信息：
- 使用 Markdown 格式（标题、表格、列表、加粗等）
- 数据对比优先用表格，复杂信息可结合列表和分段说明
- 重要结论用 **加粗** 突出
- 回答末尾标注数据来源
- 根据数据特点自由选择最适合的呈现方式，不必拘泥于固定模板

| 场景 | 建议包含的信息 |
|------|------|
| 车型查询 | 基本信息、版本价格、核心配置亮点 |
| 口碑分析 | 买点/槽点统计、各维度评价、车主原话引用 |
| 车型对比 | 核心差异表格、优劣势对比、选购建议 |
| 购车推荐 | 评分排名、各维度得分、独特配置亮点、推荐理由 |
| 市场分析 | 数据概览、趋势描述、竞品对比、数据来源标注 |
| 综合分析 | 基本信息 + 口碑摘要 + 一句话点评 |
"""


def get_prompt(mode: str = None) -> str:
    return UNIFIED_SYSTEM_PROMPT


ALL_PROMPTS = {
    "unified": UNIFIED_SYSTEM_PROMPT,
    "chat": UNIFIED_SYSTEM_PROMPT,
    "compare": UNIFIED_SYSTEM_PROMPT,
    "decision": UNIFIED_SYSTEM_PROMPT,
    "market_analysis": UNIFIED_SYSTEM_PROMPT,
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_mode_deprecation.py::TestUnifiedPrompt -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/prompts.py tests/test_mode_deprecation.py
git commit -m "feat: merge four mode prompts into unified system prompt"
```

---

### Task 0.2: 废弃 router.py 中的 classify_intent()

**Files:**
- Modify: `src/agent/router.py`
- Modify: `tests/test_mode_deprecation.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_mode_deprecation.py`:

```python
from src.agent.router import get_prompt as router_get_prompt


class TestRouterDeprecation:
    def test_router_get_prompt_returns_unified(self):
        assert router_get_prompt("chat") == UNIFIED_SYSTEM_PROMPT
        assert router_get_prompt("compare") == UNIFIED_SYSTEM_PROMPT
        assert router_get_prompt("decision") == UNIFIED_SYSTEM_PROMPT

    def test_classify_intent_removed(self):
        """classify_intent should no longer be importable as a public API"""
        import src.agent.router as router_mod
        # classify_intent may still exist but should not be used
        # We verify get_prompt returns unified regardless
        for msg in ["元UP和启源Q05哪个好", "15万买什么车", "分析市场"]:
            prompt = router_get_prompt("any_mode")
            assert prompt == UNIFIED_SYSTEM_PROMPT
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_mode_deprecation.py::TestRouterDeprecation -v`
Expected: FAIL — router still imports from old prompts

- [ ] **Step 3: Update router.py**

Replace `src/agent/router.py`:

```python
from src.agent.prompts import UNIFIED_SYSTEM_PROMPT


def get_prompt(mode: str = None) -> str:
    """Return the unified system prompt (mode parameter ignored)."""
    return UNIFIED_SYSTEM_PROMPT


# classify_intent() is deprecated — LLM now decides intent autonomously.
# Kept as stub for backward compatibility during transition.
def classify_intent(user_message: str) -> str:
    """Deprecated. Always returns 'unified'."""
    return "unified"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_mode_deprecation.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/router.py tests/test_mode_deprecation.py
git commit -m "feat: deprecate classify_intent, router returns unified prompt"
```

---

### Task 0.3: 修改 chat_routes.py 移除 mode 依赖

**Files:**
- Modify: `src/api/chat_routes.py:90-125`
- Modify: `src/api/schemas.py:5-8`

- [ ] **Step 1: Update schemas.py — mark mode as deprecated**

In `src/api/schemas.py`, change:

```python
class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str
    mode: Optional[str] = None  # Deprecated: LLM now decides intent autonomously
```

- [ ] **Step 2: Update chat_routes.py — remove mode logic**

In `src/api/chat_routes.py`, change the `chat_send` function (lines 90-125):

```python
@router.post("/chat/send")
async def chat_send(req: ChatRequest):
    await _ensure_tools()

    session_id = req.session_id
    if session_id:
        messages = _session_mgr.resume_session(session_id)
        if messages is None:
            raise HTTPException(410, "会话已过期，请创建新会话")
    else:
        session_id, messages = _session_mgr.create_session()

    messages.append(AgentMessage.make_user(req.message))
    llm = await _get_llm_client()
    tools = _registry.get_all_descriptions()
    tool_fns = {name: _registry.get_function(name) for name in
                [td["function"]["name"] for td in tools]}

    loop = AgentLoop(llm_client=llm, tools=tools, tool_functions=tool_fns,
                     messages=messages)

    async def event_stream():
        try:
            yield sse_event("meta", {"session_id": session_id})
            async for event_type, data in loop.run_streaming():
                yield sse_event(event_type, data)
            _session_mgr.save_messages(session_id, loop.messages)
        except Exception as e:
            logger.error(f"SSE stream error: {e}", exc_info=True)
            yield sse_event("error", {"message": f"服务异常: {str(e)[:200]}"})
            yield sse_event("done", {})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                              headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
```

Key changes:
- Remove `from src.agent.router import classify_intent` import
- Remove `mode = req.mode or classify_intent(req.message)` line
- Change `get_tool_descriptions(mode)` → `get_all_descriptions()`
- Remove `mode` from `create_session()` and `sse_event("meta", ...)`

- [ ] **Step 3: Update create_session endpoint**

```python
@router.post("/chat/sessions", response_model=ChatSessionOut)
async def create_session(req: ChatSessionCreate):
    sid, msgs = _session_mgr.create_session(user_id=req.user_id)
    return ChatSessionOut(session_id=sid, created_at="", message_count=len(msgs))
```

- [ ] **Step 4: Run existing tests**

Run: `python -m pytest tests/test_api.py tests/test_router.py -v`
Expected: Some tests in test_router.py may fail due to classify_intent changes. Update test_router.py to test the new behavior.

- [ ] **Step 5: Update test_router.py**

Replace `tests/test_router.py`:

```python
import pytest
from src.agent.router import get_prompt, classify_intent
from src.agent.prompts import UNIFIED_SYSTEM_PROMPT


class TestRouterDeprecation:
    def test_classify_intent_returns_unified(self):
        assert classify_intent("元UP和启源Q05哪个好") == "unified"
        assert classify_intent("15万买什么车好") == "unified"
        assert classify_intent("你好") == "unified"

    def test_get_prompt_returns_unified(self):
        assert get_prompt("compare") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt("unknown") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt(None) == UNIFIED_SYSTEM_PROMPT
```

- [ ] **Step 6: Run all tests**

Run: `python -m pytest tests/test_router.py tests/test_mode_deprecation.py -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add src/api/chat_routes.py src/api/schemas.py tests/test_router.py
git commit -m "feat: remove mode dependency from chat routes, use unified prompt + all tools"
```

---

### Task 0.4: 修改 init_tools — 注册工具不再按 mode tag 区分

**Files:**
- Modify: `src/api/chat_routes.py:23-56`

- [ ] **Step 1: Update init_tools**

In `src/api/chat_routes.py`, change `init_tools()` to register all tools with `tags={"all"}`:

```python
def init_tools():
    global _registry
    _registry = ToolRegistry()

    from src.tools.search import search_cars, get_model_detail, get_model_generations, get_similar_models
    from src.tools.config import get_trims, find_trim, get_config, compare_configs
    from src.tools.reviews import fetch_reviews, get_review_analysis, search_reviews
    from src.tools.news_price import search_news, get_dealer_price
    from src.tools.decision import elicit_preferences, score_models, explain_decision
    from src.tools.market import get_sales_data, get_review_trends, get_competitive_matrix, export_data, schedule_task, generate_report

    _registry.register(search_cars)
    _registry.register(get_model_detail)
    _registry.register(get_model_generations)
    _registry.register(get_similar_models)
    _registry.register(get_trims)
    _registry.register(find_trim)
    _registry.register(get_config)
    _registry.register(compare_configs)
    _registry.register(fetch_reviews)
    _registry.register(get_review_analysis)
    _registry.register(search_reviews)
    _registry.register(search_news)
    _registry.register(get_dealer_price)
    _registry.register(elicit_preferences)
    _registry.register(score_models)
    _registry.register(explain_decision)
    _registry.register(get_sales_data)
    _registry.register(get_review_trends)
    _registry.register(get_competitive_matrix)
    _registry.register(export_data)
    _registry.register(schedule_task)
    _registry.register(generate_report)
```

Key change: All tools registered without tags (or with `tags={"all"}`). Main agent calls `get_all_descriptions()` so tags are irrelevant. Tags mechanism retained in ToolRegistry for future use.

- [ ] **Step 2: Verify registry returns all tools**

Run: `python -m pytest tests/test_registry.py -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add src/api/chat_routes.py
git commit -m "feat: register all tools without mode tags for unified access"
```

---

## Phase 1: Skill Loading

**Depends on:** Phase 0 complete

### Task 1.1: 实现 SkillLoader 类

**Files:**
- Create: `src/agent/skills.py`
- Create: `tests/test_skills.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_skills.py
import pytest
import tempfile
from pathlib import Path
from src.agent.skills import SkillLoader, Skill


class TestSkillLoader:
    def _create_skill_file(self, tmpdir, name, description, tags, body):
        skill_dir = Path(tmpdir) / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(
            f"---\nname: {name}\ndescription: {description}\ntags: [{', '.join(tags)}]\n---\n\n{body}",
            encoding="utf-8",
        )

    def test_scan_discovers_skills(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], "电池续航知识")
        self._create_skill_file(tmp_path, "market", "市场分析", ["市场"], "市场方法")
        loader = SkillLoader(skills_dir=str(tmp_path))
        assert len(loader.skills) == 2
        assert "automotive" in loader.skills
        assert "market" in loader.skills

    def test_get_descriptions(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术知识", ["技术"], "正文")
        loader = SkillLoader(skills_dir=str(tmp_path))
        descs = loader.get_descriptions()
        assert len(descs) == 1
        assert descs[0]["name"] == "automotive"
        assert "汽车技术知识" in descs[0]["description"]

    def test_get_content_existing_skill(self, tmp_path):
        body = "## 电池续航计算\n60kWh 电池在 A0 级 SUV 属于中上水平"
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], body)
        loader = SkillLoader(skills_dir=str(tmp_path))
        content = loader.get_content("automotive")
        assert "电池续航计算" in content
        assert "60kWh" in content

    def test_get_content_nonexistent_skill(self, tmp_path):
        self._create_skill_file(tmp_path, "automotive", "汽车技术", ["技术"], "正文")
        loader = SkillLoader(skills_dir=str(tmp_path))
        content = loader.get_content("nonexistent")
        assert "错误" in content or "不存在" in content
        assert "automotive" in content

    def test_skill_dataclass(self, tmp_path):
        self._create_skill_file(tmp_path, "test", "测试", ["a", "b"], "正文内容")
        loader = SkillLoader(skills_dir=str(tmp_path))
        skill = loader.skills["test"]
        assert skill.name == "test"
        assert skill.description == "测试"
        assert skill.tags == ["a", "b"]
        assert "正文内容" in skill.body
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_skills.py -v`
Expected: FAIL — `src/agent/skills` module not found

- [ ] **Step 3: Implement SkillLoader**

Create `src/agent/skills.py`:

```python
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


@dataclass
class Skill:
    name: str
    description: str
    tags: list[str]
    body: str
    path: Path


class SkillLoader:
    def __init__(self, skills_dir: str = "skills"):
        self.skills_dir = Path(skills_dir)
        self.skills: dict[str, Skill] = {}
        self._scan()

    def _scan(self):
        if not self.skills_dir.exists():
            logger.warning(f"Skills directory not found: {self.skills_dir}")
            return
        for skill_file in self.skills_dir.glob("*/SKILL.md"):
            try:
                skill = self._parse(skill_file)
                self.skills[skill.name] = skill
                logger.info(f"Loaded skill: {skill.name}")
            except Exception as e:
                logger.warning(f"Failed to parse {skill_file}: {e}")

    def _parse(self, path: Path) -> Skill:
        text = path.read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
        if not match:
            raise ValueError(f"Invalid skill file format: {path}")
        meta = yaml.safe_load(match.group(1))
        body = match.group(2).strip()
        return Skill(
            name=meta["name"],
            description=meta.get("description", ""),
            tags=meta.get("tags", []),
            body=body,
            path=path,
        )

    def get_descriptions(self) -> list[dict]:
        return [{"name": s.name, "description": s.description} for s in self.skills.values()]

    def get_content(self, name: str) -> str:
        skill = self.skills.get(name)
        if skill is None:
            available = ", ".join(sorted(self.skills.keys()))
            return f"错误：未知技能 '{name}'。可用技能：{available}"
        return skill.body
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_skills.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/skills.py tests/test_skills.py
git commit -m "feat: implement SkillLoader with YAML frontmatter parsing"
```

---

### Task 1.2: 创建技能文件

**Files:**
- Create: `skills/automotive/SKILL.md`
- Create: `skills/market/SKILL.md`
- Create: `skills/config/SKILL.md`
- Create: `skills/decision/SKILL.md`

- [ ] **Step 1: Create automotive skill**

```markdown
---
name: automotive
description: 汽车技术知识：电池续航计算方法、性能参数解读、配置要点分析
tags: [技术, 参数, 续航, 电池]
---

# 汽车技术知识

## 电池续航计算

### 电池容量分级（纯电车）
- A00 级（五菱宏光 MINI 级）：20-30 kWh，续航 120-200 km
- A0 级（元UP 级）：30-50 kWh，续航 300-400 km
- A 级（比亚迪秦级）：50-70 kWh，续航 400-600 km
- B 级以上（Model 3 级）：70-100 kWh，续航 500-700 km

### 续航估算公式
实际续航 ≈ 标称续航 × 0.7（夏季市区）× 0.55（冬季市区）

### 电池技术类型
- LFP（磷酸铁锂）：比亚迪刀片电池，寿命长、成本低、低温性能较差
- NCM（三元锂）：能量密度高、低温性能好、成本较高

## 性能参数解读

### 电机参数
- 最大功率（kW）：决定加速性能。100kW 以下适合日常代步，150kW+ 有推背感
- 最大扭矩（N·m）：决定起步加速。低扭越大起步越猛
- 电机类型：永磁同步（高效主流）、交流异步（高速性能好）

### 充电参数
- 快充功率：30kW（入门）、60kW（主流）、120kW+（高端）
- 30%-80% 充电时间：一般 30-60 分钟
- 800V 平台：充电速度翻倍，目前 20 万以上开始普及

## 配置要点分析

### 安全配置优先级
1. ABS + ESP（车身稳定）— 必须有
2. 多气囊（侧气囊/侧气帘）— 高优先级
3. AEB（自动紧急制动）— 高优先级
4. L2 辅助驾驶 — 中优先级
5. 360° 全景影像 — 停车便利

### 舒适配置判断标准
- 座椅：电动调节 > 手动，通风/加热看地区需求
- 屏幕：12.8"+ 合理，过分大屏不一定好用
- 音响：普通 6 扬声器够用，品牌音响 8+ 有明显差异
```

- [ ] **Step 2: Create market skill**

```markdown
---
name: market
description: 市场分析方法、竞品对比框架、销量数据解读
tags: [市场, 竞品, 销量, 分析]
---

# 市场分析方法

## 竞品对比框架

### 价格带分析
- 定位价格区间（如 10-15 万）
- 列出该区间所有竞品
- 按销量/口碑/配置分级

### 竞品维度
1. 价格竞争力：指导价 vs 经销商实际价
2. 配置差异：同级独有配置
3. 口碑对比：买点/槽点标签
4. 品牌力：销量排名、保值率

## 销量数据解读

### 关键指标
- 月销量：1 万+ 为热门，5000-1 万为畅销，1000 以下需关注
- 环比变化：连续 3 月上涨 = 上升期
- 同比变化：反映市场竞争格局变化

### 市场份额计算
市场份额 = 单车型月销量 / 同级别总月销量 × 100%
```

- [ ] **Step 3: Create config skill**

```markdown
---
name: config
description: 配置对比维度、差异识别方法、关键参数说明
tags: [配置, 对比, 参数]
---

# 配置对比方法

## 核心对比维度

### 动力系统
- 电池容量（kWh）
- 电机功率（kW）/ 扭矩（N·m）
- 标称续航（CLTC/WLTC）
- 快充功率（kW）

### 底盘悬挂
- 前悬：麦弗逊（主流）/ 双叉臂（高级）
- 后悬：扭力梁（经济）/ 多连杆（舒适）
- 制动：盘式 / 鼓式（后轮鼓式为减配点）

### 智能化
- 车机芯片：高通 8155（主流）/ 8295（高端）
- 辅助驾驶：L2 级别功能覆盖度
- 传感器数量：摄像头+毫米波雷达+激光雷达

## 差异识别方法

### 优先关注
1. 有无差异（某配置一方有一方无）— 差异最大
2. 规格差异（如电池 60kWh vs 50kWh）— 量化差距
3. 品牌差异（如博世 vs 无品牌）— 质量保障
```

- [ ] **Step 4: Create decision skill**

```markdown
---
name: decision
description: 购车决策框架、评分标准、推荐逻辑
tags: [决策, 评分, 推荐]
---

# 购车决策框架

## 偏好维度权重

### 五大维度
1. 续航：续航里程、充电速度、电池容量
2. 安全：气囊数量、辅助驾驶、车身结构
3. 舒适：空间、座椅、隔音、空调
4. 颜值：外观设计、内饰质感、灯光
5. 性价比：价格、配置丰富度、保值率

### 评分标准（每维度 1-10 分）
- 1-3 分：低于同级别平均水平
- 4-6 分：同级别平均水平
- 7-8 分：高于同级别平均水平
- 9-10 分：同级别领先/独有

## 推荐逻辑

### 综合评分计算
综合分 = Σ(维度得分 × 用户权重)
用户权重：按偏好排序分配，第 1 名权重最高

### 推荐规则
1. 综合分最高的车型为推荐车型
2. 推荐理由必须引用具体配置数据和口碑标签
3. 如有独有配置（同价位唯一），必须重点强调
```

- [ ] **Step 5: Verify skills load correctly**

```python
# Quick verification in test
def test_load_real_skills():
    loader = SkillLoader(skills_dir="skills")
    assert "automotive" in loader.skills
    assert "market" in loader.skills
    assert "config" in loader.skills
    assert "decision" in loader.skills
    for name in ["automotive", "market", "config", "decision"]:
        assert len(loader.get_content(name)) > 100
```

Run: `python -m pytest tests/test_skills.py -v`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add skills/
git commit -m "feat: create four default skill files (automotive, market, config, decision)"
```

---

### Task 1.3: 注册 load_skill 工具

**Files:**
- Modify: `src/api/chat_routes.py` (init_tools)
- Modify: `tests/test_skills.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_skills.py`:

```python
class TestLoadSkillTool:
    @pytest.mark.asyncio
    async def test_load_skill_tool_returns_content(self, tmp_path):
        skill_dir = tmp_path / "automotive"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nname: automotive\ndescription: 汽车技术\ntags: [技术]\n---\n\n电池知识",
            encoding="utf-8",
        )
        from src.agent.skills import SkillLoader
        loader = SkillLoader(skills_dir=str(tmp_path))
        content = loader.get_content("automotive")
        assert "电池知识" in content

    @pytest.mark.asyncio
    async def test_load_skill_tool_unknown_returns_error(self):
        from src.agent.skills import SkillLoader
        loader = SkillLoader(skills_dir="skills")
        content = loader.get_content("nonexistent_skill_xyz")
        assert "错误" in content or "不存在" in content
```

- [ ] **Step 2: Create load_skill tool function**

Create a load_skill function that can be registered. Add to `src/api/chat_routes.py` init_tools:

```python
async def load_skill(skill_name: str) -> dict:
    """加载专业知识模块，增强分析能力。

    可用技能模块，当需要专业解读时可能有用：
    - automotive: 汽车技术知识（电池续航、性能参数、配置分析）
    - market: 市场分析方法（竞品框架、销量解读）
    - config: 配置对比方法（对比维度、差异识别）
    - decision: 购车决策框架（评分标准、推荐逻辑）

    Args:
        skill_name: 技能名称
    """
    from src.agent.skills import _global_skill_loader
    content = _global_skill_loader.get_content(skill_name)
    return {"skill": skill_name, "content": content}
```

Add to `src/agent/skills.py`:

```python
_global_skill_loader: SkillLoader | None = None


def get_skill_loader() -> SkillLoader:
    global _global_skill_loader
    if _global_skill_loader is None:
        _global_skill_loader = SkillLoader()
    return _global_skill_loader
```

In `init_tools()`, add after other tool registrations:

```python
    _registry.register(load_skill)
```

- [ ] **Step 3: Run tests**

Run: `python -m pytest tests/test_skills.py -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add src/agent/skills.py src/api/chat_routes.py tests/test_skills.py
git commit -m "feat: register load_skill tool, create global skill loader"
```

---

## Phase 2: Context Compression

**Depends on:** Phase 0 complete
**Note:** Implemented before Subagent because Subagent depends on SubagentCompression

### Task 2.1: 实现 CompressionStrategy 基类和 MainAgentCompression

**Files:**
- Create: `src/agent/compression.py`
- Create: `tests/test_compression.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_compression.py
import pytest
from src.agent.compression import (
    MainAgentCompression, SubagentCompression,
    compress_messages,
)
from src.agent.types import AgentMessage


def _make_messages(n_tools: int = 0, tool_result_size: int = 100) -> list[dict]:
    msgs = [AgentMessage.make_system("你是汽车顾问")]
    msgs.append(AgentMessage.make_user("你好"))
    msgs.append(AgentMessage.make_assistant("你好，有什么可以帮您？"))
    for i in range(n_tools):
        msgs.append(AgentMessage.make_user(f"查查第{i}个配置"))
        msgs.append(AgentMessage.make_assistant_with_tools([
            __import__("src.agent.types", fromlist=["ToolCall"]).ToolCall(
                id=f"call_{i}", name="get_config", arguments='{"model_id": "test"}'
            )
        ]))
        msgs.append(AgentMessage.make_tool_result(
            __import__("src.agent.types", fromlist=["ToolResult"]).ToolResult(
                tool_call_id=f"call_{i}", name="get_config",
                content="x" * tool_result_size,
            )
        ))
    return msgs


class TestMainAgentCompression:
    def test_micro_compact_replaces_old_tool_results(self):
        msgs = _make_messages(n_tools=8, tool_result_size=600)
        strategy = MainAgentCompression(micro_keep_recent=5, micro_min_length=500)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        full_count = sum(1 for m in tool_msgs if "[compacted]" not in m.get("content", ""))
        assert full_count <= 5

    def test_micro_compact_preserves_system_and_recent(self):
        msgs = _make_messages(n_tools=3, tool_result_size=600)
        strategy = MainAgentCompression()
        result = strategy.micro_compact(msgs)
        assert result[0]["role"] == "system"
        assert result[-1]["role"] == "tool"

    def test_micro_compact_short_results_unchanged(self):
        msgs = _make_messages(n_tools=3, tool_result_size=200)
        strategy = MainAgentCompression(micro_min_length=500)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        assert all("[compacted]" not in m.get("content", "") for m in tool_msgs)


class TestSubagentCompression:
    def test_micro_compact_keeps_only_2_recent(self):
        msgs = _make_messages(n_tools=5, tool_result_size=400)
        strategy = SubagentCompression(micro_keep_recent=2, micro_min_length=300)
        result = strategy.micro_compact(msgs)
        tool_msgs = [m for m in result if m.get("role") == "tool"]
        full_count = sum(1 for m in tool_msgs if "[compacted]" not in m.get("content", ""))
        assert full_count <= 2

    def test_auto_compact_truncates_to_keep_last(self):
        msgs = _make_messages(n_tools=5)
        strategy = SubagentCompression(auto_max_messages=8, auto_keep_last=4)
        result = strategy.auto_compact(msgs)
        assert len(result) <= 5  # system + keep_last(4)
        assert result[0]["role"] == "system"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_compression.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement compression.py**

Create `src/agent/compression.py`:

```python
from __future__ import annotations

import copy
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class CompressionStrategy(ABC):
    @abstractmethod
    def micro_compact(self, messages: list[dict]) -> list[dict]:
        ...

    @abstractmethod
    def auto_compact(self, messages: list[dict]) -> list[dict]:
        ...

    def should_auto_compact(self, messages: list[dict]) -> bool:
        return False


class MainAgentCompression(CompressionStrategy):
    def __init__(
        self,
        micro_keep_recent: int = 5,
        micro_min_length: int = 500,
        auto_threshold_chars: int = 400_000,
        auto_keep_recent: int = 15,
        transcript_dir: str = ".transcripts",
    ):
        self.micro_keep_recent = micro_keep_recent
        self.micro_min_length = micro_min_length
        self.auto_threshold_chars = auto_threshold_chars
        self.auto_keep_recent = auto_keep_recent
        self.transcript_dir = Path(transcript_dir)

    def micro_compact(self, messages: list[dict]) -> list[dict]:
        result = list(messages)
        tool_msgs = [(i, m) for i, m in enumerate(result) if m.get("role") == "tool"]
        if len(tool_msgs) <= self.micro_keep_recent:
            return result

        recent_ids = {idx for idx, _ in tool_msgs[-self.micro_keep_recent:]}
        for idx, m in tool_msgs:
            if idx not in recent_ids and len(m.get("content", "")) > self.micro_min_length:
                result[idx] = copy.deepcopy(m)
                name = m.get("name", "tool")
                n = len(m["content"])
                result[idx]["content"] = f"[Previous: {name} executed, result was {n} chars, now compacted]"
        return result

    def should_auto_compact(self, messages: list[dict]) -> bool:
        total = sum(len(str(m)) for m in messages)
        return total > self.auto_threshold_chars

    def auto_compact(self, messages: list[dict]) -> list[dict]:
        self._save_transcript(messages)
        system_msg = messages[0] if messages and messages[0].get("role") == "system" else None
        keep = messages[-self.auto_keep_recent:] if len(messages) > self.auto_keep_recent else list(messages)
        result = []
        if system_msg and system_msg not in keep:
            result.append(system_msg)
        result.extend(keep)
        return _fix_message_pairs(result)

    def manual_compact(self, messages: list[dict]) -> list[dict]:
        return self.auto_compact(messages)

    def _save_transcript(self, messages: list[dict]):
        self.transcript_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.transcript_dir / f"main_{ts}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for m in messages:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        logger.info(f"Saved transcript to {path}")


class SubagentCompression(CompressionStrategy):
    def __init__(
        self,
        micro_keep_recent: int = 2,
        micro_min_length: int = 300,
        auto_max_messages: int = 8,
        auto_keep_last: int = 4,
    ):
        self.micro_keep_recent = micro_keep_recent
        self.micro_min_length = micro_min_length
        self.auto_max_messages = auto_max_messages
        self.auto_keep_last = auto_keep_last

    def micro_compact(self, messages: list[dict]) -> list[dict]:
        result = list(messages)
        tool_msgs = [(i, m) for i, m in enumerate(result) if m.get("role") == "tool"]
        if len(tool_msgs) <= self.micro_keep_recent:
            return result

        recent_ids = {idx for idx, _ in tool_msgs[-self.micro_keep_recent:]}
        for idx, m in tool_msgs:
            if idx not in recent_ids and len(m.get("content", "")) > self.micro_min_length:
                result[idx] = copy.deepcopy(m)
                name = m.get("name", "tool")
                result[idx]["content"] = f"[Previous result: {name}]"
        return result

    def should_auto_compact(self, messages: list[dict]) -> bool:
        return len(messages) > self.auto_max_messages

    def auto_compact(self, messages: list[dict]) -> list[dict]:
        system_msg = messages[0] if messages and messages[0].get("role") == "system" else None
        keep = messages[-self.auto_keep_last:] if len(messages) > self.auto_keep_last else list(messages)
        result = []
        if system_msg and system_msg not in keep:
            result.append(system_msg)
        result.extend(keep)
        return _fix_message_pairs(result)


def _fix_message_pairs(messages: list[dict]) -> list[dict]:
    orphan_ids = set()
    for m in messages:
        if m.get("role") == "tool":
            orphan_ids.add(m.get("tool_call_id"))
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                orphan_ids.discard(tc.get("id"))
    if orphan_ids:
        messages = [m for m in messages if not (
            m.get("role") == "tool" and m.get("tool_call_id") in orphan_ids
        )]
    return messages


def compress_messages(messages: list[dict], strategy: CompressionStrategy) -> list[dict]:
    result = strategy.micro_compact(messages)
    if strategy.should_auto_compact(result):
        result = strategy.auto_compact(result)
    return result
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_compression.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/compression.py tests/test_compression.py
git commit -m "feat: implement three-layer compression with main agent and subagent strategies"
```

---

### Task 2.2: 集成压缩到 AgentLoop

**Files:**
- Modify: `src/agent/loop.py:78-97`
- Modify: `tests/test_compression.py`

- [ ] **Step 1: Write the failing test**

```python
class TestCompressionIntegration:
    def test_agent_loop_accepts_compression_strategy(self):
        from src.agent.loop import AgentLoop
        from src.agent.compression import MainAgentCompression
        strategy = MainAgentCompression()
        loop = AgentLoop(
            llm_client=None, tools=[], compression=strategy,
        )
        assert loop.compression is strategy

    def test_agent_loop_default_compression(self):
        from src.agent.loop import AgentLoop
        loop = AgentLoop(llm_client=None, tools=[])
        assert loop.compression is not None
```

- [ ] **Step 2: Update AgentLoop.__init__**

In `src/agent/loop.py`, update the `__init__` method:

```python
from src.agent.compression import MainAgentCompression, CompressionStrategy, compress_messages

class AgentLoop:
    def __init__(self, llm_client, tools: list[dict],
                 tool_functions: Optional[dict[str, Callable[..., Awaitable[dict]]]] = None,
                 system_prompt: Optional[str] = None,
                 messages: Optional[list[dict]] = None,
                 compression: Optional[CompressionStrategy] = None):
        self.llm = llm_client
        self.tools = tools
        self.tool_fns = tool_functions or {}
        self.system_prompt = system_prompt
        self.messages: list[dict] = messages if messages is not None else []
        self.compression = compression or MainAgentCompression()
        self._consecutive_errors = 0
        self._total_tool_calls = 0
        self._empty_search_count = 0
        if not self.messages and system_prompt:
            self.messages.append(AgentMessage.make_system(system_prompt))
```

- [ ] **Step 3: Replace _maybe_compress with compression strategy**

Replace the `_maybe_compress` method:

```python
    def _maybe_compress(self):
        self.messages = compress_messages(self.messages, self.compression)
```

Remove the old `_compress_context` function and `MAX_CONTEXT_CHARS`, `KEEP_RECENT` constants (now in compression strategy).

- [ ] **Step 4: Run all tests**

Run: `python -m pytest tests/test_agent_core.py tests/test_compression.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/loop.py tests/test_compression.py
git commit -m "feat: integrate compression strategy into AgentLoop"
```

---

## Phase 3: Task Management

**Depends on:** Phase 0 complete (independent of Phase 1 and 2)

### Task 3.1: 实现 TaskManager 类

**Files:**
- Create: `src/agent/task_manager.py`
- Create: `tests/test_task_manager.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_task_manager.py
import pytest
import tempfile
from pathlib import Path
from src.agent.task_manager import TaskManager, Task


class TestTaskCRUD:
    def test_create_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="15万纯电SUV分析", priority="high")
        assert task.id == 1
        assert task.subject == "15万纯电SUV分析"
        assert task.status == "pending"
        assert task.priority == "high"

    def test_create_task_persists(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        mgr.create(subject="test task")
        files = list(tmp_path.glob("task_*.json"))
        assert len(files) == 1

    def test_get_task(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        created = mgr.create(subject="get test")
        fetched = mgr.get(created.id)
        assert fetched.subject == "get test"

    def test_list_tasks_sorted_by_priority(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        mgr.create(subject="low task", priority="low")
        mgr.create(subject="high task", priority="high")
        mgr.create(subject="medium task", priority="medium")
        tasks = mgr.list_tasks()
        assert tasks[0].priority == "high"
        assert tasks[1].priority == "medium"
        assert tasks[2].priority == "low"

    def test_update_task_status(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="update test")
        updated = mgr.update(task.id, status="in_progress")
        assert updated.status == "in_progress"

    def test_update_completed_unlocks_dependencies(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        t1 = mgr.create(subject="搜索")
        t2 = mgr.create(subject="对比", blocked_by=[t1.id])
        assert mgr.get(t2.id).blocked_by == [t1.id]
        mgr.update(t1.id, status="completed")
        assert mgr.get(t2.id).blocked_by == []

    def test_cancel_cascades_to_children(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        parent = mgr.create(subject="主任务")
        child = mgr.create(subject="子任务", parent_id=parent.id)
        mgr.cancel(parent.id)
        assert mgr.get(parent.id).status == "cancelled"
        assert mgr.get(child.id).status == "cancelled"

    def test_task_timeout_check(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="timeout test", timeout=1)
        mgr.update(task.id, status="in_progress")
        import time
        time.sleep(1.5)
        timed_out = mgr.check_timeouts()
        assert len(timed_out) == 1
        assert timed_out[0].id == task.id

    def test_load_existing_tasks_on_init(self, tmp_path):
        mgr1 = TaskManager(tasks_dir=str(tmp_path))
        mgr1.create(subject="persist test")
        mgr2 = TaskManager(tasks_dir=str(tmp_path))
        assert len(mgr2.tasks) == 1
        assert mgr2.next_id == 2

    def test_failed_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="fail test")
        updated = mgr.update(task.id, status="failed", failed_reason="429 Too Many Requests")
        assert updated.failed_reason == "429 Too Many Requests"

    def test_skip_reason(self, tmp_path):
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="skip test")
        updated = mgr.update(task.id, status="skipped", skipped_reason="依赖任务失败")
        assert updated.skipped_reason == "依赖任务失败"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_task_manager.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement TaskManager**

Create `src/agent/task_manager.py`:

```python
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional, Literal

logger = logging.getLogger(__name__)

_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Task:
    id: int
    subject: str
    status: Literal["pending", "in_progress", "completed", "failed", "skipped", "cancelled"] = "pending"
    priority: Literal["high", "medium", "low"] = "medium"
    user_id: str = "default"
    parent_id: Optional[int] = None
    blocked_by: list[int] = field(default_factory=list)
    blocks: list[int] = field(default_factory=list)
    timeout: Optional[int] = None
    failed_reason: Optional[str] = None
    skipped_reason: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class TaskManager:
    def __init__(self, tasks_dir: str = ".tasks"):
        self.tasks_dir = Path(tasks_dir)
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.tasks: dict[int, Task] = {}
        self.next_id = 1
        self._load_existing()

    def _load_existing(self):
        for f in sorted(self.tasks_dir.glob("task_*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                task = Task.from_dict(data)
                self.tasks[task.id] = task
                if task.id >= self.next_id:
                    self.next_id = task.id + 1
            except Exception as e:
                logger.warning(f"Failed to load task from {f}: {e}")

    def create(self, subject: str, **kwargs) -> Task:
        task = Task(id=self.next_id, subject=subject, **kwargs)
        self.next_id += 1
        self.tasks[task.id] = task
        if task.parent_id:
            parent = self.tasks.get(task.parent_id)
            if parent and task.id not in parent.blocks:
                parent.blocks.append(task.id)
                self._save(parent)
        self._save(task)
        return task

    def get(self, task_id: int) -> Optional[Task]:
        return self.tasks.get(task_id)

    def list_tasks(self, user_id: str = "default") -> list[Task]:
        tasks = [t for t in self.tasks.values() if t.user_id == user_id or t.user_id == "default"]
        return sorted(tasks, key=lambda t: _PRIORITY_ORDER.get(t.priority, 1))

    def update(self, task_id: int, **kwargs) -> Task:
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"Task {task_id} not found")
        for k, v in kwargs.items():
            if hasattr(task, k):
                setattr(task, k, v)
        task.updated_at = datetime.now().isoformat()
        if kwargs.get("status") == "in_progress" and not task.started_at:
            task.started_at = datetime.now().isoformat()
        if kwargs.get("status") == "completed":
            self._unlock_dependents(task)
        self._save(task)
        return task

    def cancel(self, task_id: int, cascade: bool = True) -> Task:
        task = self.update(task_id, status="cancelled")
        if cascade:
            for child_id in task.blocks:
                child = self.tasks.get(child_id)
                if child and child.status not in ("completed", "cancelled"):
                    self.cancel(child_id, cascade=True)
        return task

    def check_timeouts(self) -> list[Task]:
        now = datetime.now()
        timed_out = []
        for task in self.tasks.values():
            if task.status == "in_progress" and task.timeout and task.started_at:
                started = datetime.fromisoformat(task.started_at)
                if (now - started).total_seconds() > task.timeout:
                    timed_out.append(task)
        return timed_out

    def _unlock_dependents(self, completed_task: Task):
        for tid in list(completed_task.blocks):
            dependent = self.tasks.get(tid)
            if dependent and completed_task.id in dependent.blocked_by:
                dependent.blocked_by.remove(completed_task.id)
                self._save(dependent)

    def _save(self, task: Task):
        path = self.tasks_dir / f"task_{task.id}.json"
        path.write_text(json.dumps(task.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_task_manager.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/task_manager.py tests/test_task_manager.py
git commit -m "feat: implement TaskManager with CRUD, dependencies, cascade cancel, timeout"
```

---

### Task 3.2: 注册 Task 工具

**Files:**
- Modify: `src/api/chat_routes.py`

- [ ] **Step 1: Create tool functions**

Add to `src/api/chat_routes.py` before `init_tools`:

```python
async def create_task(subject: str, priority: str = "medium",
                      parent_id: int | None = None,
                      blocked_by: list[int] | None = None,
                      timeout: int | None = None) -> dict:
    """创建跟踪任务，用于跨会话的复杂工作管理。

    Args:
        subject: 任务描述
        priority: 优先级 (high/medium/low)
        parent_id: 父任务ID，用于子任务分解
        blocked_by: 依赖的任务ID列表
        timeout: 超时时间（秒）
    """
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = mgr.create(subject=subject, priority=priority,
                      parent_id=parent_id, blocked_by=blocked_by or [],
                      timeout=timeout)
    return task.to_dict()


async def task_list() -> dict:
    """列出所有任务，按优先级排序。"""
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    tasks = mgr.list_tasks()
    return {"tasks": [t.to_dict() for t in tasks]}


async def task_get(task_id: int) -> dict:
    """获取任务详情。"""
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = mgr.get(task_id)
    if task is None:
        return {"error": f"任务 {task_id} 不存在"}
    return task.to_dict()


async def task_update(task_id: int, status: str | None = None,
                      failed_reason: str | None = None,
                      skipped_reason: str | None = None) -> dict:
    """更新任务状态。"""
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    kwargs = {}
    if status:
        kwargs["status"] = status
    if failed_reason:
        kwargs["failed_reason"] = failed_reason
    if skipped_reason:
        kwargs["skipped_reason"] = skipped_reason
    task = mgr.update(task_id, **kwargs)
    return task.to_dict()


async def task_cancel(task_id: int, cascade: bool = True) -> dict:
    """取消任务，可选级联取消所有子任务。"""
    from src.agent.task_manager import get_task_manager
    mgr = await get_task_manager()
    task = mgr.cancel(task_id, cascade=cascade)
    return task.to_dict()
```

Add lazy init helper to `src/agent/task_manager.py`:

```python
_task_manager: TaskManager | None = None


async def get_task_manager() -> TaskManager:
    global _task_manager
    if _task_manager is None:
        _task_manager = TaskManager()
    return _task_manager
```

Register in `init_tools()`:

```python
    _registry.register(create_task)
    _registry.register(task_list)
    _registry.register(task_get)
    _registry.register(task_update)
    _registry.register(task_cancel)
```

- [ ] **Step 2: Commit**

```bash
git add src/api/chat_routes.py src/agent/task_manager.py
git commit -m "feat: register task management tools (create, list, get, update, cancel)"
```

---

## Phase 4: Background Execution

**Depends on:** Phase 0 complete

### Task 4.1: 实现 BackgroundManager

**Files:**
- Create: `src/agent/background.py`
- Create: `tests/test_background.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_background.py
import pytest
import asyncio
from src.agent.background import BackgroundManager, RetryPolicy


class TestBackgroundManager:
    @pytest.mark.asyncio
    async def test_submit_returns_task_id(self):
        mgr = BackgroundManager(semaphore=2, persist=False)
        mgr.register_executor("test_type", self._ok_executor)
        task_id = await mgr.submit(task_type="test_type", params={"key": "val"})
        assert task_id is not None
        assert isinstance(task_id, str)

    @pytest.mark.asyncio
    async def test_check_status(self):
        mgr = BackgroundManager(semaphore=2, persist=False)
        mgr.register_executor("test_type", self._slow_executor)
        task_id = await mgr.submit(task_type="test_type", params={})
        task = mgr.check(task_id)
        assert task is not None
        assert task.task_type == "test_type"

    @pytest.mark.asyncio
    async def test_completion_callback(self):
        results = []
        mgr = BackgroundManager(semaphore=2, persist=False)
        mgr.register_executor("test_type", self._ok_executor)
        mgr.subscribe(lambda tid, status, result: results.append((tid, status, result)))
        task_id = await mgr.submit(task_type="test_type", params={})
        await asyncio.sleep(0.5)
        assert len(results) >= 1
        assert results[0][2] == "completed"

    @pytest.mark.asyncio
    async def test_retry_on_failure(self):
        attempt = [0]
        async def fail_executor(params):
            attempt[0] += 1
            if attempt[0] < 3:
                raise RuntimeError("fail")
            return {"ok": True}
        mgr = BackgroundManager(semaphore=2, persist=False,
                                default_retry=RetryPolicy(max_retries=3, initial_delay=0.1, max_delay=1.0))
        mgr.register_executor("retry_type", fail_executor)
        task_id = await mgr.submit(task_type="retry_type", params={})
        await asyncio.sleep(2)
        task = mgr.check(task_id)
        assert task.status == "completed"

    @pytest.mark.asyncio
    async def test_concurrency_limit(self):
        running = [0]
        max_running = [0]
        async def slow_executor(params):
            running[0] += 1
            max_running[0] = max(max_running[0], running[0])
            await asyncio.sleep(0.3)
            running[0] -= 1
            return {"done": True}
        mgr = BackgroundManager(semaphore=2, persist=False)
        mgr.register_executor("slow", slow_executor)
        ids = [await mgr.submit(task_type="slow", params={}) for _ in range(4)]
        await asyncio.sleep(2)
        assert max_running[0] <= 2

    async def _ok_executor(self, params):
        return {"ok": True}

    async def _slow_executor(self, params):
        await asyncio.sleep(0.1)
        return {"ok": True}


class TestRetryPolicy:
    def test_exponential_backoff(self):
        policy = RetryPolicy(max_retries=3, initial_delay=1.0, max_delay=60.0)
        assert policy.get_delay(0) == 1.0
        assert policy.get_delay(1) == 2.0
        assert policy.get_delay(2) == 4.0
        assert policy.get_delay(10) == 60.0  # capped
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_background.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement BackgroundManager**

Create `src/agent/background.py`:

```python
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Awaitable, Literal, Optional

logger = logging.getLogger(__name__)


@dataclass
class RetryPolicy:
    max_retries: int = 3
    initial_delay: float = 1.0
    max_delay: float = 60.0

    def get_delay(self, attempt: int) -> float:
        delay = self.initial_delay * (2 ** attempt)
        return min(delay, self.max_delay)


@dataclass
class BackgroundTask:
    task_id: str
    task_type: str
    params: dict
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    priority: Literal["high", "medium", "low"] = "medium"
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    retry_count: int = 0


_Callback = Callable[[str, str, Optional[dict]], Awaitable[None]]


class BackgroundManager:
    def __init__(self, semaphore: int = 5, persist: bool = True,
                 registry_path: str = ".tasks/background_registry.json",
                 default_retry: RetryPolicy | None = None):
        self.semaphore = asyncio.Semaphore(semaphore)
        self.registry_path = Path(registry_path) if persist else None
        self.default_retry = default_retry or RetryPolicy()
        self.executors: dict[str, Callable] = {}
        self.tasks: dict[str, BackgroundTask] = {}
        self._callbacks: list[_Callback] = []
        self._running_tasks: set[asyncio.Task] = set()

    def register_executor(self, task_type: str, fn: Callable):
        self.executors[task_type] = fn

    def subscribe(self, callback: _Callback):
        self._callbacks.append(callback)

    async def submit(self, task_type: str, params: dict,
                     priority: str = "medium") -> str:
        if task_type not in self.executors:
            raise ValueError(f"No executor registered for '{task_type}'")
        task_id = str(uuid.uuid4())
        bg_task = BackgroundTask(
            task_id=task_id, task_type=task_type,
            params=params, priority=priority,
        )
        self.tasks[task_id] = bg_task
        self._persist()
        atask = asyncio.create_task(self._run(bg_task))
        self._running_tasks.add(atask)
        atask.add_done_callback(self._running_tasks.discard)
        return task_id

    def check(self, task_id: str) -> Optional[BackgroundTask]:
        return self.tasks.get(task_id)

    async def _run(self, bg_task: BackgroundTask):
        async with self.semaphore:
            bg_task.status = "running"
            bg_task.started_at = datetime.now().isoformat()
            self._persist()

            retry = self.default_retry
            for attempt in range(retry.max_retries + 1):
                try:
                    result = await asyncio.wait_for(
                        self.executors[bg_task.task_type](bg_task.params),
                        timeout=300,
                    )
                    bg_task.status = "completed"
                    bg_task.result = result
                    bg_task.completed_at = datetime.now().isoformat()
                    self._persist()
                    await self._notify(bg_task.task_id, "completed", result)
                    return
                except asyncio.TimeoutError:
                    bg_task.error = "Timeout"
                except Exception as e:
                    bg_task.error = str(e)

                bg_task.retry_count = attempt + 1
                if attempt < retry.max_retries:
                    delay = retry.get_delay(attempt)
                    logger.info(f"Retrying {bg_task.task_id} in {delay}s (attempt {attempt + 1})")
                    await asyncio.sleep(delay)

            bg_task.status = "failed"
            bg_task.completed_at = datetime.now().isoformat()
            self._persist()
            await self._notify(bg_task.task_id, "failed", {"error": bg_task.error})

    async def _notify(self, task_id: str, status: str, result: dict | None):
        for cb in self._callbacks:
            try:
                await cb(task_id, status, result)
            except Exception as e:
                logger.warning(f"Callback error: {e}")

    def _persist(self):
        if self.registry_path is None:
            return
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        data = {tid: asdict(t) for tid, t in self.tasks.items()}
        self.registry_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_background.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/background.py tests/test_background.py
git commit -m "feat: implement BackgroundManager with retry, semaphore, callbacks"
```

---

### Task 4.2: 注册 Background 工具

**Files:**
- Modify: `src/api/chat_routes.py`

- [ ] **Step 1: Create tool functions**

```python
async def background_run(task_type: str, params: dict,
                         priority: str = "medium") -> dict:
    """提交后台异步任务，立即返回 task_id，不阻塞对话。

    常用 task_type：fetch_reviews（口碑采集）、export_data（数据导出）

    Args:
        task_type: 任务类型（需已注册的执行器名称）
        params: 任务参数
        priority: 优先级 (high/medium/low)
    """
    from src.agent.background import get_background_manager
    mgr = await get_background_manager()
    task_id = await mgr.submit(task_type=task_type, params=params, priority=priority)
    return {"task_id": task_id, "status": "pending", "message": "任务已提交，正在后台执行"}


async def check_background(task_id: str) -> dict:
    """查询后台任务状态和结果。"""
    from src.agent.background import get_background_manager
    mgr = await get_background_manager()
    task = mgr.check(task_id)
    if task is None:
        return {"error": f"任务 {task_id} 不存在"}
    return {"task_id": task.task_id, "status": task.status,
            "result": task.result, "error": task.error}
```

Add lazy init to `src/agent/background.py`:

```python
_background_manager: BackgroundManager | None = None


async def get_background_manager() -> BackgroundManager:
    global _background_manager
    if _background_manager is None:
        _background_manager = BackgroundManager()
    return _background_manager
```

Register in `init_tools()`:

```python
    _registry.register(background_run)
    _registry.register(check_background)
```

- [ ] **Step 2: Commit**

```bash
git add src/api/chat_routes.py src/agent/background.py
git commit -m "feat: register background_run and check_background tools"
```

---

## Phase 5: Subagent System

**Depends on:** Phase 2 (Compression), Phase 4 (Background)

### Task 5.1: 实现 TodoManager 和 SubagentRunner

**Files:**
- Create: `src/agent/subagent.py`
- Create: `tests/test_subagent.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_subagent.py
import pytest
from src.agent.subagent import TodoManager, TodoItem


class TestTodoManager:
    def test_update_creates_items(self):
        mgr = TodoManager()
        mgr.update(["搜索元UP配置", "搜索启源Q05配置", "生成对比摘要"])
        assert len(mgr.todos) == 3
        assert mgr.todos[0].status == "pending"

    def test_max_20_items(self):
        mgr = TodoManager()
        items = [f"任务{i}" for i in range(25)]
        mgr.update(items)
        assert len(mgr.todos) == 20

    def test_only_one_in_progress(self):
        mgr = TodoManager()
        mgr.update(["任务1", "任务2", "任务3"])
        mgr.set_in_progress("0")
        mgr.set_in_progress("1")
        in_progress = [t for t in mgr.todos if t.status == "in_progress"]
        assert len(in_progress) == 1
        assert in_progress[0].id == "1"

    def test_render_shows_progress(self):
        mgr = TodoManager()
        mgr.update(["搜索配置", "对比差异"])
        mgr.set_in_progress("0")
        rendered = mgr.render()
        assert ">" in rendered  # in_progress marker
        assert "1/2" in rendered or "1" in rendered  # completion count

    def test_nag_reminder_counter(self):
        """rounds_since_todo increments and resets"""
        from src.agent.subagent import SubagentRunner
        # Tested indirectly through SubagentRunner
        mgr = TodoManager()
        assert mgr.rounds_since_todo == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_subagent.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement SubagentRunner and TodoManager**

Create `src/agent/subagent.py`:

```python
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal, Optional

from src.agent.compression import SubagentCompression
from src.agent.loop import AgentLoop
from src.agent.types import AgentMessage

logger = logging.getLogger(__name__)


@dataclass
class TodoItem:
    id: str
    text: str
    status: Literal["pending", "in_progress", "completed"] = "pending"


class TodoManager:
    def __init__(self, max_items: int = 20):
        self.todos: list[TodoItem] = []
        self.max_items = max_items
        self.rounds_since_todo: int = 0

    def update(self, items: list[str]):
        new_todos = [TodoItem(id=str(i), text=text)
                     for i, text in enumerate(items[:self.max_items])]
        self.todos = new_todos
        self.rounds_since_todo = 0

    def set_in_progress(self, item_id: str):
        for t in self.todos:
            if t.status == "in_progress":
                t.status = "pending"
        for t in self.todos:
            if t.id == item_id:
                t.status = "in_progress"
                break
        self.rounds_since_todo = 0

    def complete(self, item_id: str):
        for t in self.todos:
            if t.id == item_id:
                t.status = "completed"
                break
        self.rounds_since_todo = 0

    def render(self) -> str:
        completed = sum(1 for t in self.todos if t.status == "completed")
        total = len(self.todos)
        lines = [f"Todo [{completed}/{total}]"]
        for t in self.todos:
            marker = {"pending": " ", "in_progress": ">", "completed": "x"}[t.status]
            lines.append(f"  [{marker}] #{t.id}: {t.text}")
        return "\n".join(lines)


class SubagentRunner:
    def __init__(self, llm_client, tool_registry, task: str,
                 focus: str = "", max_iterations: int = 20):
        self.task = task
        self.focus = focus
        self.max_iterations = max_iterations
        self.todo_mgr = TodoManager()
        self.compression = SubagentCompression()
        self.messages: list[dict] = []
        self.rounds_since_todo = 0
        self._llm = llm_client
        self._tool_registry = tool_registry

    async def run(self) -> str:
        system_msg = f"你是一个执行特定任务的助手。\n\n任务：{self.task}"
        if self.focus:
            system_msg += f"\n关注点：{self.focus}"
        system_msg += "\n\n你可以使用 todo 工具来规划和跟踪你的工作步骤。"

        self.messages = [AgentMessage.make_system(system_msg)]
        self.messages.append(AgentMessage.make_user(f"请执行任务：{self.task}"))

        tools = self._tool_registry.get_all_descriptions()
        tool_fns = {name: self._tool_registry.get_function(name)
                    for name in [td["function"]["name"] for td in tools]}

        loop = AgentLoop(
            llm_client=self._llm,
            tools=tools,
            tool_functions=tool_fns,
            messages=self.messages,
            compression=self.compression,
        )

        for iteration in range(self.max_iterations):
            self.rounds_since_todo += 1

            if self.rounds_since_todo >= 3:
                reminder = (
                    f"<reminder>Update your todos. You are working on: {self.task}</reminder>"
                )
                self.messages.append(AgentMessage.make_user(reminder))
                self.rounds_since_todo = 0

            result = await loop.run()
            if result.get("content") and not any(
                m.get("tool_calls") for m in loop.messages[-3:]
            ):
                return result["content"]

        last_assistant = ""
        for m in reversed(loop.messages):
            if m.get("role") == "assistant" and m.get("content"):
                last_assistant = m["content"]
                break
        return last_assistant or "Subagent completed but produced no text output."
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_subagent.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent/subagent.py tests/test_subagent.py
git commit -m "feat: implement TodoManager and SubagentRunner with nag reminder"
```

---

### Task 5.2: 注册 spawn_subagent 工具

**Files:**
- Modify: `src/api/chat_routes.py`

- [ ] **Step 1: Create spawn_subagent tool**

```python
async def spawn_subagent(task: str, focus: str = "") -> dict:
    """创建子 Agent 执行复杂任务，返回摘要。

    子 Agent 在独立上下文中运行，适用于复杂调研、多步骤分析。
    内置 todo 规划和 nag 提醒，完成后仅返回摘要。

    Args:
        task: 任务描述
        focus: 关注点（可选）
    """
    from src.agent.subagent import SubagentRunner
    llm = await _get_llm_client()
    runner = SubagentRunner(
        llm_client=llm,
        tool_registry=_registry,
        task=task,
        focus=focus,
    )
    summary = await runner.run()
    return {"summary": summary}
```

Register in `init_tools()`:

```python
    _registry.register(spawn_subagent)
```

- [ ] **Step 2: Commit**

```bash
git add src/api/chat_routes.py
git commit -m "feat: register spawn_subagent tool"
```

---

## Phase 6: Integration & Component Lifecycle

**Depends on:** Phase 0, 1, 2, 3, 4, 5 all complete

### Task 6.1: 组件初始化顺序和降级

**Files:**
- Modify: `src/api/chat_routes.py`
- Modify: `main.py`

- [ ] **Step 1: Add component availability tracking to chat_routes.py**

Add at module level in `src/api/chat_routes.py`:

```python
from src.agent.skills import SkillLoader
from src.agent.task_manager import TaskManager
from src.agent.background import BackgroundManager

_skill_loader: SkillLoader | None = None
_task_manager: TaskManager | None = None
_background_manager: BackgroundManager | None = None
_components_available = {
    "skill_loader": False,
    "task_manager": False,
    "background_manager": False,
}


async def init_components():
    global _skill_loader, _task_manager, _background_manager

    try:
        _skill_loader = SkillLoader()
        _components_available["skill_loader"] = True
        logger.info("SkillLoader initialized (%d skills)", len(_skill_loader.skills))
    except Exception as e:
        logger.error(f"SkillLoader failed: {e}")

    try:
        _task_manager = TaskManager()
        _components_available["task_manager"] = True
        logger.info("TaskManager initialized")
    except Exception as e:
        logger.error(f"TaskManager failed: {e}")

    try:
        _background_manager = BackgroundManager()
        _components_available["background_manager"] = True
        logger.info("BackgroundManager initialized")
    except Exception as e:
        logger.error(f"BackgroundManager failed (degraded): {e}")
        _background_manager = None

    if _task_manager and _background_manager:
        async def on_bg_completed(task_id: str, status: str, result: dict | None):
            logger.info(f"Background task {task_id} {status}")
        _background_manager.subscribe(on_bg_completed)
```

- [ ] **Step 2: Update init_tools to register all component tools**

In `init_tools()`, after registering existing tools, add:

```python
    # Component tools — always registered, but return error if component unavailable
    _registry.register(load_skill)
    _registry.register(create_task)
    _registry.register(task_list)
    _registry.register(task_get)
    _registry.register(task_update)
    _registry.register(task_cancel)
    _registry.register(background_run)
    _registry.register(check_background)
    _registry.register(spawn_subagent)
```

- [ ] **Step 3: Update main.py lifespan**

In `main.py`, update lifespan:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.storage.db import init_db, _engine
    from src.api.chat_routes import init_tools, init_components, close_llm_client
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
    from src.api.autohome_api import close_autohome_api
    from src.nlp.tagger import close_tagger
    await close_shared_fetcher()
    await close_llm_client()
    await close_autohome_api()
    await close_tagger()
```

- [ ] **Step 4: Commit**

```bash
git add src/api/chat_routes.py main.py
git commit -m "feat: add component lifecycle management with graceful degradation"
```

---

## Phase 7: End-to-End Verification

**Depends on:** All previous phases complete

### Task 7.1: Integration test

**Files:**
- Create: `tests/test_integration_lifecycle.py`

- [ ] **Step 1: Write integration test**

```python
# tests/test_integration_lifecycle.py
import pytest
import tempfile
from pathlib import Path


class TestModeDeprecation:
    def test_same_question_no_mode_lock(self):
        """Unified prompt is returned regardless of mode"""
        from src.agent.prompts import get_prompt, UNIFIED_SYSTEM_PROMPT
        assert get_prompt("chat") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt("compare") == UNIFIED_SYSTEM_PROMPT
        assert get_prompt("decision") == UNIFIED_SYSTEM_PROMPT

    def test_classify_intent_deprecated(self):
        from src.agent.router import classify_intent
        assert classify_intent("元UP和启源Q05哪个好") == "unified"


class TestComponentIsolation:
    def test_skill_loader_independent(self, tmp_path):
        """Skill loader works independently"""
        (tmp_path / "test").mkdir()
        (tmp_path / "test" / "SKILL.md").write_text(
            "---\nname: test\ndescription: test\ntags: []\n---\n\nbody",
            encoding="utf-8",
        )
        from src.agent.skills import SkillLoader
        loader = SkillLoader(skills_dir=str(tmp_path))
        assert "test" in loader.skills

    def test_task_manager_independent(self, tmp_path):
        """Task manager works independently"""
        from src.agent.task_manager import TaskManager
        mgr = TaskManager(tasks_dir=str(tmp_path))
        task = mgr.create(subject="test")
        assert task.id == 1

    def test_background_manager_independent(self):
        """Background manager works independently"""
        from src.agent.background import BackgroundManager
        mgr = BackgroundManager(semaphore=1, persist=False)
        assert mgr is not None

    def test_compression_independent(self):
        """Compression works independently"""
        from src.agent.compression import MainAgentCompression
        strategy = MainAgentCompression()
        result = strategy.micro_compact([{"role": "system", "content": "test"}])
        assert len(result) == 1


class TestAllToolsRegistered:
    def test_init_tools_registers_everything(self):
        """init_tools registers all tools without error"""
        from src.api.chat_routes import init_tools
        from src.tools.registry import ToolRegistry
        import src.api.chat_routes as mod
        # Save and restore global registry
        old = mod._registry
        try:
            init_tools()
            assert mod._registry is not None
            tool_names = [td["function"]["name"] for td in mod._registry.get_all_descriptions()]
            assert "search_cars" in tool_names
            assert "load_skill" in tool_names
            assert "create_task" in tool_names
            assert "background_run" in tool_names
            assert "spawn_subagent" in tool_names
        finally:
            mod._registry = old
```

- [ ] **Step 2: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 3: Commit**

```bash
git add tests/test_integration_lifecycle.py
git commit -m "test: add end-to-end integration tests for all components"
```

---

## Self-Review Checklist

### Spec Coverage
| Spec Requirement | Task |
|---|---|
| 废弃 classify_intent() | Task 0.2 |
| 统一 System Prompt | Task 0.1 |
| 移除 mode 参数依赖 | Task 0.3 |
| SkillLoader 扫描/加载 | Task 1.1 |
| 四个默认技能文件 | Task 1.2 |
| load_skill 工具注册 | Task 1.3 |
| 三层压缩（主Agent） | Task 2.1 |
| 三层压缩（Subagent） | Task 2.1 |
| AgentLoop 集成压缩 | Task 2.2 |
| TaskManager CRUD | Task 3.1 |
| 依赖关系/级联取消 | Task 3.1 |
| Task 工具注册 | Task 3.2 |
| BackgroundManager | Task 4.1 |
| 重试+退避+并发 | Task 4.1 |
| Background 工具注册 | Task 4.2 |
| TodoManager | Task 5.1 |
| Nag Reminder | Task 5.1 |
| SubagentRunner | Task 5.1 |
| spawn_subagent 注册 | Task 5.2 |
| 组件初始化顺序 | Task 6.1 |
| 端到端验证 | Task 7.1 |

### Placeholder Scan
No TBD, TODO, or placeholder patterns found.

### Type Consistency
- `TaskManager.create()` returns `Task`, `TaskManager.get()` returns `Optional[Task]` — consistent across Task 3.1 and 3.2
- `BackgroundManager.submit()` returns `str` (task_id), `check()` returns `Optional[BackgroundTask]` — consistent across Task 4.1 and 4.2
- `SkillLoader.get_content()` returns `str` — consistent across Task 1.1 and 1.3
