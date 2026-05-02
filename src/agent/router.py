from src.agent.prompts import ALL_PROMPTS

COMPARE_KEYWORDS = ["区别", "差别", "对比", "vs", "相比", "比", "哪个好", "选哪个", "哪个更"]
DECISION_KEYWORDS = ["推荐", "买什么", "怎么选", "买哪个", "什么车好", "选车", "购车"]
MARKET_KEYWORDS = ["分析市场", "市场分析", "市场", "竞品分析", "生成报告", "导出", "全量采集", "趋势", "研究报告", "销量数据", "采集", "行情"]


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
