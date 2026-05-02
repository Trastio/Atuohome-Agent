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
