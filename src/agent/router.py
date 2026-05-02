from src.agent.prompts import ALL_PROMPTS

# Ordered longest-first to minimize short-keyword false positives.
# Note: classify_intent is a fallback; the LLM determines actual intent via req.mode.
COMPARE_KEYWORDS = sorted(
    ["区别", "差别", "对比", "相比", "哪个好", "选哪个", "哪个更",
     "有什么不同", "哪个性价比高", "比较一下", "帮我对比"], key=len, reverse=True)
DECISION_KEYWORDS = sorted(
    ["推荐", "买什么", "怎么选", "买哪个", "什么车好", "选车",
     "购车建议", "帮我选", "值得买吗", "购车", "帮我推荐"], key=len, reverse=True)
MARKET_KEYWORDS = sorted(
    ["分析市场", "市场分析", "竞品分析", "生成报告", "全量采集",
     "研究报告", "销量数据", "趋势分析", "市场行情", "采集口碑",
     "市场", "导出", "趋势", "行情", "采集"], key=len, reverse=True)


def classify_intent(user_message: str) -> str:
    msg = user_message.lower()

    # Compare and decision first: explicit intent keywords take priority
    for kw in COMPARE_KEYWORDS:
        if kw in msg:
            return "compare"

    for kw in DECISION_KEYWORDS:
        if kw in msg:
            return "decision"

    # Market: check after compare/decision, with chat-context guard to prevent
    # simple questions like "口碑怎么样" from matching short market keywords
    chat_context = ["口碑怎么样", "怎么样", "好不好", "值得买吗", "性价比高吗", "安全吗"]
    if not any(c in msg for c in chat_context):
        for kw in MARKET_KEYWORDS:
            if kw in msg:
                return "market_analysis"

    return "chat"


def get_prompt_and_strategy(mode: str) -> dict:
    if mode not in ALL_PROMPTS:
        mode = "chat"
    return {"system": ALL_PROMPTS[mode], "mode": mode}
