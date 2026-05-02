"""车型配置查询与对比工具"""
import asyncio
import logging
from src.scraper.fetcher import get_shared_fetcher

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
        fetcher = get_shared_fetcher()
        url = f"https://www.autohome.com.cn/{series_id}/"
        html = await fetcher.fetch_page(url)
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
        "status": "unavailable",
        "segment": None,
        "price_range": None,
        "competitors": [],
        "note": "细分市场数据暂不可用，此功能依赖汽车之家细分市场页面解析，尚未实现。当前返回占位数据，请勿基于此数据做决策。",
    }


async def get_config(model_id: str) -> dict:
    """获取车型完整配置参数，按分类组织"""
    try:
        fetcher = get_shared_fetcher()
        url = f"https://www.autohome.com.cn/{model_id}/config/"
        html = await fetcher.fetch_page(url)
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

    results = await asyncio.gather(*[get_config(mid) for mid in model_ids])
    configs = {}
    errors = []
    for mid, cfg in zip(model_ids, results):
        if "error" in cfg:
            errors.append(mid)
        else:
            configs[mid] = cfg

    diff = {}
    for cfg in configs.values():
        mid = cfg.get("model_id", "?")
        for cat, params in cfg.get("categories", {}).items():
            if cat not in diff:
                diff[cat] = {}
            for k, v in params.items():
                if k not in diff[cat]:
                    diff[cat][k] = {}
                diff[cat][k][mid] = v

    # Filter to only params where values differ across models
    filtered_diff = {}
    for cat, params in diff.items():
        for k, vals in params.items():
            unique_vals = set(str(v) for v in vals.values())
            if len(unique_vals) > 1:
                if cat not in filtered_diff:
                    filtered_diff[cat] = {}
                filtered_diff[cat][k] = vals

    result = {
        "model_ids": model_ids,
        "differences": filtered_diff,
        "note": "仅展示存在差异的参数行",
    }
    if errors:
        result["errors"] = {mid: "获取配置失败" for mid in errors}
    return result
