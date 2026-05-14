"""汽车之家内部 API 客户端

直接调用汽车之家站内的 JSON 接口和页面嵌入数据，替代 HTML 爬虫方案。
核心数据源：
- 品牌字母索引页: /grade/carhtml/{letter}.html — 包含品牌+车系完整列表
- 车系配置页嵌入 JSON: /config/series/{id}.html — 包含 param/config/specList 变量
- 车型配置接口: /ashx/car/GetConfigNew.ashx — 结构化 JSON
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

_BASE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://www.autohome.com.cn/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

_BRAND_CACHE: dict[str, list[dict]] = {}
_BRAND_CACHE_TIME: float = 0.0
_BRAND_CACHE_TTL = 3600 * 6

_SERIES_INDEX: dict[str, dict] = {}
_SERIES_INDEX_TIME: float = 0.0
_SERIES_INDEX_TTL = 3600 * 6

_series_detail_cache: dict[str, dict] = {}
_series_detail_cache_time: float = 0.0
_series_detail_cache_ttl = 3600 * 2


class AutohomeAPI:
    """汽车之家内部 API 异步客户端"""

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=_BASE_HEADERS,
                timeout=httpx.Timeout(30.0, connect=10.0),
                follow_redirects=True,
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def _get_text(self, url: str, retries: int = 2) -> str:
        client = await self._get_client()
        for attempt in range(retries):
            try:
                resp = await client.get(url)
                if resp.status_code == 200:
                    return resp.text
                logger.warning(f"GET {url} 返回 {resp.status_code}, 尝试 {attempt + 1}/{retries}")
            except httpx.HTTPError as e:
                logger.warning(f"GET {url} 失败: {e}, 尝试 {attempt + 1}/{retries}")
            if attempt < retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        return ""

    async def _get_json(self, url: str, params: dict | None = None,
                        retries: int = 2) -> dict | None:
        client = await self._get_client()
        for attempt in range(retries):
            try:
                resp = await client.get(url, params=params)
                if resp.status_code == 200:
                    try:
                        return resp.json()
                    except json.JSONDecodeError:
                        return {"_raw_text": resp.text}
                logger.warning(f"API {url} 返回 {resp.status_code}, 尝试 {attempt + 1}/{retries}")
            except httpx.HTTPError as e:
                logger.warning(f"API {url} 请求失败: {e}, 尝试 {attempt + 1}/{retries}")
            if attempt < retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))
        return None

    # ---- 品牌与车系列表 ----

    async def get_brand_list(self, use_cache: bool = True) -> list[dict]:
        """获取所有品牌列表（从字母索引页解析）

        返回: [{"id": "1", "name": "大众", "letter": "D"}, ...]
        """
        global _BRAND_CACHE, _BRAND_CACHE_TIME
        if use_cache and _BRAND_CACHE and (time.time() - _BRAND_CACHE_TIME) < _BRAND_CACHE_TTL:
            all_brands = []
            for brands in _BRAND_CACHE.values():
                all_brands.extend(brands)
            return all_brands

        all_brands = []
        semaphore = asyncio.Semaphore(6)

        async def _fetch_brands(letter: str) -> list[dict]:
            async with semaphore:
                try:
                    return await self._fetch_brands_by_letter(letter)
                except Exception as e:
                    logger.warning(f"获取品牌字母 {letter} 失败: {e}")
                    return []

        tasks = [_fetch_brands(letter) for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
        results = await asyncio.gather(*tasks)

        for letter, brands in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", results):
            if brands:
                _BRAND_CACHE[letter] = brands
                all_brands.extend(brands)

        _BRAND_CACHE_TIME = time.time()
        return all_brands

    async def _fetch_brands_by_letter(self, letter: str) -> list[dict]:
        """从字母索引页解析品牌列表

        页面结构: <dl id="1"><dt><div><a href="//car.autohome.com.cn/price/brand-1.html">大众</a></div></dt>...</dl>
        """
        url = f"https://www.autohome.com.cn/grade/carhtml/{letter}.html"
        html = await self._get_text(url)
        if not html:
            return []

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        brands = []
        for dl in soup.select("dl"):
            dt = dl.select_one("dt")
            if not dt:
                continue
            name_el = dt.select_one("div a")
            if not name_el:
                name_el = dt.select_one("a")
            if not name_el:
                continue
            name = name_el.text.strip()
            if not name:
                continue
            href = name_el.get("href", "")
            brand_id_match = re.search(r'brand-(\d+)', href)
            dl_id = dl.get("id", "")
            brand_id = brand_id_match.group(1) if brand_id_match else dl_id
            if not brand_id:
                continue
            brands.append({
                "id": brand_id,
                "name": name,
                "letter": letter,
            })
        return brands

    async def build_series_index(self, use_cache: bool = True) -> dict[str, dict]:
        """构建车系索引：从品牌页提取所有车系的 ID、名称、品牌、指导价

        返回: {"8429": {"series_id": "8429", "name": "与众08", "brand_name": "大众", ...}, ...}
        并发抓取26个字母页面，大幅缩短构建时间
        """
        global _SERIES_INDEX, _SERIES_INDEX_TIME
        if use_cache and _SERIES_INDEX and (time.time() - _SERIES_INDEX_TIME) < _SERIES_INDEX_TTL:
            return _SERIES_INDEX

        index = {}
        semaphore = asyncio.Semaphore(6)

        async def _fetch_with_semaphore(letter: str) -> list[dict]:
            async with semaphore:
                try:
                    return await self._fetch_series_by_letter(letter)
                except Exception as e:
                    logger.warning(f"构建车系索引字母 {letter} 失败: {e}")
                    return []

        tasks = [_fetch_with_semaphore(letter) for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
        results = await asyncio.gather(*tasks)

        for series_list in results:
            for s in series_list:
                index[s["series_id"]] = s

        _SERIES_INDEX = index
        _SERIES_INDEX_TIME = time.time()
        logger.info(f"车系索引构建完成，共 {len(index)} 个车系")
        return index

    async def _fetch_series_by_letter(self, letter: str) -> list[dict]:
        """从品牌字母页提取所有车系

        页面结构: <li id="s8429"><h4><a href='//www.autohome.com.cn/8429/'>与众08</a></h4>指导价：暂无</li>
        """
        url = f"https://www.autohome.com.cn/grade/carhtml/{letter}.html"
        html = await self._get_text(url)
        if not html:
            return []

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        results = []

        current_brand = ""
        current_brand_id = ""
        for dl in soup.select("dl"):
            dt = dl.select_one("dt")
            if dt:
                name_el = dt.select_one("div a") or dt.select_one("a")
                current_brand = name_el.text.strip() if name_el else ""
                href = name_el.get("href", "") if name_el else ""
                brand_id_match = re.search(r'brand-(\d+)', href)
                current_brand_id = brand_id_match.group(1) if brand_id_match else dl.get("id", "")

            for li in dl.select("li[id^='s']"):
                li_id = li.get("id", "")
                series_id = li_id[1:] if li_id.startswith("s") else ""
                if not series_id:
                    continue
                h4 = li.select_one("h4 a")
                name = h4.text.strip() if h4 else ""
                if not name:
                    continue

                price = ""
                price_match = re.search(r'指导价[：:]\s*([\d.\-]+万?|暂无)', li.get_text())
                if price_match:
                    price = price_match.group(1).strip()
                    if price == "暂无":
                        price = ""

                level = ""
                level_el = li.select_one("a[href*='level_']")
                if level_el:
                    level = level_el.text.strip()
                if not level:
                    level_match = re.search(r'(\w+SUV|\w+MPV|微型车|小型车|紧凑型车|中型车|中大型车|大型车|跑车|皮卡|微卡|轻客|微面)', li.get_text())
                    if level_match:
                        level = level_match.group(1)

                results.append({
                    "series_id": series_id,
                    "name": name,
                    "brand_name": current_brand,
                    "brand_id": current_brand_id,
                    "price_range": price,
                    "level": level,
                    "letter": letter,
                })

        return results

    # ---- 搜索 ----

    async def search_series(self, keyword: str, limit: int = 20,
                            price_min: float = 0, price_max: float = 0,
                            level: str = "", energy: str = "") -> list[dict]:
        """按关键词搜索车系，支持价格区间和级别过滤

        策略: 构建车系索引 → 本地模糊匹配（快速、准确、无需额外请求）
        """
        keyword = keyword.strip()
        if not keyword and not price_min and not price_max and not level and not energy:
            return []

        index = await self.build_series_index()
        results = []
        seen = set()

        def _normalize(s: str) -> str:
            return re.sub(r'\s+', '', s).lower()

        keyword_norm = _normalize(keyword) if keyword else ""

        exact_matches = []
        contains_matches = []
        fuzzy_matches = []
        brand_matches = []
        price_level_matches = []

        for sid, s in index.items():
            name = s["name"]
            brand = s.get("brand_name", "")
            price_range = s.get("price_range", "")
            s_level = s.get("level", "")

            in_price = True
            if price_min > 0 or price_max > 0:
                in_price = self._check_price_range(price_range, price_min, price_max)

            in_level = True
            if level:
                level_lower = level.lower()
                s_level_lower = s_level.lower()
                name_lower = name.lower()
                level_map = {
                    "suv": ["suv"],
                    "轿车": ["轿车", "三厢", "两厢"],
                    "mpv": ["mpv"],
                    "跑车": ["跑车"],
                    "皮卡": ["皮卡"],
                    "微面": ["微面"],
                    "微卡": ["微卡"],
                    "轻客": ["轻客"],
                }
                matched_levels = level_map.get(level_lower, [level_lower])
                in_level = any(lv in s_level_lower or lv in name_lower for lv in matched_levels)

            in_energy = True
            if energy:
                energy_lower = energy.lower()
                name_lower = name.lower()
                energy_map = {
                    "纯电": ["纯电", "纯电动"],
                    "纯电动": ["纯电", "纯电动"],
                    "插电混动": ["插电混动", "插混"],
                    "插混": ["插电混动", "插混"],
                    "增程": ["增程"],
                    "混动": ["混动", "插混", "增程"],
                    "燃油": ["燃油", "汽油", "柴油"],
                }
                matched_energies = energy_map.get(energy_lower, [energy_lower])
                in_energy = any(en in name_lower for en in matched_energies)

            if keyword:
                name_norm = _normalize(name)
                brand_name_norm = _normalize(brand + name)
                if keyword == name or keyword == brand + name:
                    exact_matches.append(s)
                elif keyword in name:
                    contains_matches.append(s)
                elif keyword_norm in name_norm or keyword_norm in brand_name_norm:
                    fuzzy_matches.append(s)
                elif keyword in brand:
                    brand_matches.append(s)
            else:
                if in_price and in_level and in_energy:
                    price_level_matches.append(s)

        candidates = exact_matches + contains_matches + fuzzy_matches + brand_matches if keyword else price_level_matches

        if keyword and (price_min > 0 or price_max > 0 or level or energy):
            filtered = []
            for s in candidates:
                price_range = s.get("price_range", "")
                s_level = s.get("level", "")
                name = s.get("name", "")

                in_price = True
                if price_min > 0 or price_max > 0:
                    in_price = self._check_price_range(price_range, price_min, price_max)

                in_level = True
                if level:
                    level_lower = level.lower()
                    level_map = {
                        "suv": ["suv"],
                        "轿车": ["轿车", "三厢", "两厢"],
                        "mpv": ["mpv"],
                    }
                    matched_levels = level_map.get(level_lower, [level_lower])
                    in_level = any(lv in s_level.lower() or lv in name.lower() for lv in matched_levels)

                in_energy = True
                if energy:
                    energy_lower = energy.lower()
                    energy_map = {
                        "纯电": ["纯电", "纯电动"],
                        "纯电动": ["纯电", "纯电动"],
                        "插电混动": ["插电混动", "插混"],
                        "增程": ["增程"],
                        "混动": ["混动", "插混", "增程"],
                    }
                    matched_energies = energy_map.get(energy_lower, [energy_lower])
                    in_energy = any(en in name.lower() for en in matched_energies)

                if in_price and in_level and in_energy:
                    filtered.append(s)

            if filtered:
                candidates = filtered

        for s in candidates:
            if s["series_id"] not in seen:
                seen.add(s["series_id"])
                results.append({
                    "series_id": s["series_id"],
                    "name": s["name"],
                    "brand_name": s.get("brand_name", ""),
                    "price_range": s.get("price_range", ""),
                    "level": s.get("level", ""),
                    "source": "autohome_api",
                })
            if len(results) >= limit:
                break

        return results

    @staticmethod
    def _check_price_range(price_range: str, price_min: float = 0, price_max: float = 0) -> bool:
        """检查价格区间是否与目标范围有交集"""
        if not price_range:
            return True
        import re
        nums = re.findall(r'[\d.]+', price_range)
        if not nums:
            return True
        low = float(nums[0])
        high = float(nums[-1]) if len(nums) > 1 else low
        if price_min > 0 and high < price_min:
            return False
        if price_max > 0 and low > price_max:
            return False
        return True

    # ---- 车型详情与配置 ----

    @staticmethod
    def _clean_anti_scraping(text: str) -> str:
        """清理汽车之家反爬 HTML 标签，如 <span class='hs_kw43_configpp'></span>"""
        if not isinstance(text, str):
            return text
        cleaned = re.sub(r"<span\s+class='hs_kw\d+_\w+'></span>", "", text)
        cleaned = re.sub(r"&nbsp;", " ", cleaned)
        cleaned = cleaned.strip()
        return cleaned

    @staticmethod
    def _extract_var_json(html: str, var_name: str) -> dict | None:
        """从 HTML 中提取 var xxx = {...}; 格式的嵌入 JSON

        使用括号平衡法确保正确匹配完整 JSON 对象
        """
        pattern = rf'var\s+{var_name}\s*=\s*\{{'
        match = re.search(pattern, html)
        if not match:
            return None
        start = match.end() - 1
        depth = 0
        in_string = False
        escape = False
        string_char = ""
        for i in range(start, len(html)):
            c = html[i]
            if escape:
                escape = False
                continue
            if c == '\\':
                escape = True
                continue
            if in_string:
                if c == string_char:
                    in_string = False
                continue
            if c in ('"', "'"):
                in_string = True
                string_char = c
                continue
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    json_str = html[start:i + 1]
                    try:
                        return json.loads(json_str)
                    except json.JSONDecodeError:
                        return None
        return None

    async def get_series_info(self, series_id: str) -> dict:
        """获取车系详细信息（从配置页嵌入的 JSON 提取）

        配置页 HTML 中嵌入了 var config（含 paramtypeitems + configtypeitems）
        以及 var option / var saleSpecs 等变量
        """
        global _series_detail_cache, _series_detail_cache_time
        if (time.time() - _series_detail_cache_time) < _series_detail_cache_ttl and series_id in _series_detail_cache:
            return _series_detail_cache[series_id]

        url = f"https://car.autohome.com.cn/config/series/{series_id}.html"
        html = await self._get_text(url)
        if not html:
            return {"error": "无法获取车系信息", "series_id": series_id}

        info = {"series_id": series_id, "url": url}

        config_data = self._extract_var_json(html, "config")
        if config_data:
            info["config_data"] = config_data

        option_data = self._extract_var_json(html, "option")
        if option_data:
            info["option_data"] = option_data

        for var_name in ["saleSpecs", "specIDs"]:
            data = self._extract_var_json(html, var_name)
            if data:
                info[var_name] = data

        name_match = re.search(r'<title>(.*?)</title>', html)
        if name_match:
            title = name_match.group(1)
            parts = title.split("|")
            if len(parts) >= 2:
                info["name"] = parts[1].strip()
            else:
                clean_title = re.sub(r'[_|]汽车之家.*$', '', title).strip()
                if clean_title:
                    info["name"] = clean_title

        if not info.get("name"):
            option_result = (option_data or {}).get("result", {})
            speclist = option_result.get("speclist", [])
            if speclist:
                first_spec = speclist[0]
                info["name"] = self._clean_anti_scraping(first_spec.get("specname", first_spec.get("name", "")))

        if not info.get("name"):
            config_result = (config_data or {}).get("result", {})
            param_items = config_result.get("paramtypeitems", [])
            if param_items:
                first_item = param_items[0].get("paramitems", [])
                if first_item:
                    name_raw = first_item[0].get("name", "")
                    info["name"] = self._clean_anti_scraping(name_raw)

        if not info.get("name"):
            info["name"] = f"series_{series_id}"

        if "level" not in info:
            from bs4 import BeautifulSoup as _BS
            soup = _BS(html, "html.parser")
            breadcrumb = soup.select_one(".breadnav, .breadcrumb, .path")
            if breadcrumb:
                bc_text = breadcrumb.get_text()
                level_match = re.search(
                    r'(微型车|小型车|紧凑型车|中型车|中大型车|大型车|'
                    r'小型SUV|紧凑型SUV|中型SUV|中大型SUV|大型SUV|'
                    r'小型MPV|紧凑型MPV|中型MPV|中大型MPV|大型MPV|'
                    r'跑车|皮卡|微卡|轻客|微面)',
                    bc_text)
                if level_match:
                    info["level"] = level_match.group(1)
            if "level" not in info:
                level_match = re.search(
                    r'(微型车|小型车|紧凑型车|中型车|中大型车|大型车|'
                    r'小型SUV|紧凑型SUV|中型SUV|中大型SUV|大型SUV|'
                    r'\w+MPV|跑车|皮卡|微卡|轻客|微面)',
                    html)
                if level_match:
                    info["level"] = level_match.group(1)

        _series_detail_cache[series_id] = info
        _series_detail_cache_time = time.time()
        return info

    async def get_series_specs(self, series_id: str) -> list[dict]:
        """获取车系下所有在售车型（版本）列表

        从 var config 的 paramtypeitems 提取：
        - 第一个 paramitem（车型）的 valueitems 包含各版本名称
        - 第二个 paramitem（厂商指导价）的 valueitems 包含各版本价格
        """
        info = await self.get_series_info(series_id)
        specs = []
        seen_ids = set()

        config_data = info.get("config_data", {})
        config_result = config_data.get("result", {})
        param_type_items = config_result.get("paramtypeitems", [])

        name_map = {}
        price_map = {}
        if param_type_items:
            first_type = param_type_items[0]
            param_items = first_type.get("paramitems", [])
            if len(param_items) >= 1:
                for vi in param_items[0].get("valueitems", []):
                    spec_id = str(vi.get("specid", ""))
                    name = self._clean_anti_scraping(vi.get("value", ""))
                    if spec_id:
                        name_map[spec_id] = name
            if len(param_items) >= 2:
                for vi in param_items[1].get("valueitems", []):
                    spec_id = str(vi.get("specid", ""))
                    price = self._clean_anti_scraping(vi.get("value", ""))
                    if spec_id:
                        price_map[spec_id] = price

        for spec_id, name in name_map.items():
            if spec_id not in seen_ids:
                seen_ids.add(spec_id)
                specs.append({
                    "spec_id": spec_id,
                    "name": name,
                    "price": price_map.get(spec_id, ""),
                    "series_id": series_id,
                })

        option_data = info.get("option_data", {})
        option_result = option_data.get("result", {})
        for item in option_result.get("speclist", []):
            spec_id = str(item.get("specid", ""))
            if spec_id and spec_id not in seen_ids:
                seen_ids.add(spec_id)
                specs.append({
                    "spec_id": spec_id,
                    "name": name_map.get(spec_id, f"spec_{spec_id}"),
                    "price": price_map.get(spec_id, ""),
                    "series_id": series_id,
                })

        return specs

    async def get_config_by_specid(self, spec_id: str, config_type: str = "base") -> dict:
        """获取车型配置参数（结构化 JSON）

        接口: /ashx/car/GetConfigNew.ashx?type={base|config}&specid={spec_id}
        """
        url = "https://www.autohome.com.cn/ashx/car/GetConfigNew.ashx"
        data = await self._get_json(url, params={"type": config_type, "specid": spec_id})
        if not data:
            return {"error": f"无法获取{config_type}配置", "spec_id": spec_id}
        return {"spec_id": spec_id, "config_type": config_type, "data": data}

    # ---- 便捷方法 ----

    async def get_model_detail(self, series_id: str) -> dict:
        """获取车系核心信息摘要（名称、指导价区间、级别、能源类型等）"""
        info = await self.get_series_info(series_id)
        if "error" in info and "config_data" not in info:
            return info

        detail = {
            "model_id": series_id,
            "name": info.get("name", ""),
            "url": info.get("url", f"https://www.autohome.com.cn/{series_id}/"),
        }

        config_data = info.get("config_data", {})
        config_result = config_data.get("result", {})

        name_map = {}
        price_map = {}
        param_type_items = config_result.get("paramtypeitems", [])
        if param_type_items:
            first_type = param_type_items[0]
            param_items = first_type.get("paramitems", [])
            if len(param_items) >= 1:
                for vi in param_items[0].get("valueitems", []):
                    spec_id = str(vi.get("specid", ""))
                    name = self._clean_anti_scraping(vi.get("value", ""))
                    if spec_id:
                        name_map[spec_id] = name
            if len(param_items) >= 2:
                for vi in param_items[1].get("valueitems", []):
                    spec_id = str(vi.get("specid", ""))
                    price = self._clean_anti_scraping(vi.get("value", ""))
                    if spec_id:
                        price_map[spec_id] = price

        if price_map:
            prices = sorted(float(p) for p in price_map.values() if p and p.replace(".", "").isdigit())
            if prices:
                if len(prices) == 1:
                    detail["price_range"] = f"{prices[0]}万"
                else:
                    detail["price_range"] = f"{prices[0]}-{prices[-1]}万"

        for type_item in param_type_items:
            for param in type_item.get("paramitems", []):
                name_raw = param.get("name", "")
                name = self._clean_anti_scraping(name_raw)
                values = param.get("valueitems", [])
                if not values:
                    continue
                val = self._clean_anti_scraping(values[0].get("value", ""))
                if not val:
                    continue
                if "级别" in name_raw or "级别" in name:
                    detail["level"] = val
                elif "能源" in name_raw or "能源" in name:
                    detail["energy_type"] = val
                elif "厂商" in name_raw or "厂商" in name:
                    if "price_range" not in detail:
                        detail["manufacturer"] = val
                elif "长" in name_raw and "宽" in name_raw and "高" in name_raw:
                    detail["dimensions"] = val
                elif "轴距" in name_raw or "轴距" in name:
                    detail["wheelbase"] = val
                elif "发动机" in name_raw and ("型" in name_raw or "号" in name_raw):
                    detail["engine"] = val
                elif "最大马力" in name_raw or "最大马力" in name:
                    detail["max_power"] = val
                elif "变速箱" in name_raw or "变速箱" in name:
                    detail["transmission"] = val

        specs = await self.get_series_specs(series_id)
        detail["trim_count"] = len(specs)
        if specs:
            detail["trims"] = specs[:10]

        if "level" not in detail:
            if info.get("level"):
                detail["level"] = info["level"]

        return detail

    async def get_full_config(self, series_id: str) -> dict:
        """获取车系完整配置参数（基础参数 + 配置参数）

        从 var config 的 paramtypeitems 提取基础参数
        从 var option 的 configtypeitems 提取配置参数
        """
        info = await self.get_series_info(series_id)
        if "error" in info and "config_data" not in info:
            return info

        result = {
            "series_id": series_id,
            "url": f"https://car.autohome.com.cn/config/series/{series_id}.html",
            "categories": {},
        }

        config_data = info.get("config_data", {})
        config_result = config_data.get("result", {})

        for type_item in config_result.get("paramtypeitems", []):
            cat_name = self._clean_anti_scraping(type_item.get("name", "基础参数"))
            params = {}
            for param in type_item.get("paramitems", []):
                p_name = self._clean_anti_scraping(param.get("name", ""))
                values = param.get("valueitems", [])
                if p_name and values:
                    if len(values) == 1:
                        params[p_name] = self._clean_anti_scraping(values[0].get("value", ""))
                    else:
                        spec_values = {}
                        for i, v in enumerate(values):
                            spec_id = str(v.get("specid", f"spec_{i}"))
                            spec_values[spec_id] = self._clean_anti_scraping(v.get("value", ""))
                        params[p_name] = spec_values
            if params:
                result["categories"][cat_name] = params

        option_data = info.get("option_data", {})
        option_result = option_data.get("result", {})
        for type_item in option_result.get("configtypeitems", []):
            cat_name = self._clean_anti_scraping(type_item.get("name", "配置参数"))
            params = {}
            for config_item in type_item.get("configitems", []):
                c_name = self._clean_anti_scraping(config_item.get("name", ""))
                values = config_item.get("valueitems", [])
                if c_name and values:
                    if len(values) == 1:
                        params[c_name] = self._clean_anti_scraping(values[0].get("value", ""))
                    else:
                        spec_values = {}
                        for i, v in enumerate(values):
                            spec_id = str(v.get("specid", f"spec_{i}"))
                            spec_values[spec_id] = self._clean_anti_scraping(v.get("value", ""))
                        params[c_name] = spec_values
            if params:
                result["categories"][cat_name] = params

        if not result["categories"]:
            specs = await self.get_series_specs(series_id)
            if specs:
                spec_id = specs[0]["spec_id"]
                base = await self.get_config_by_specid(spec_id, "base")
                config = await self.get_config_by_specid(spec_id, "config")
                if "data" in base:
                    result["categories"]["基础参数"] = base["data"]
                if "data" in config:
                    result["categories"]["配置参数"] = config["data"]

        return result


    async def get_model_generations(self, series_id: str) -> dict:
        """获取车系年款/换代信息，按年份分组展示各年款的版本列表"""
        info = await self.get_series_info(series_id)
        if "error" in info and "config_data" not in info:
            return info

        specs = await self.get_series_specs(series_id)
        if not specs:
            return {"series_id": series_id, "generations": [], "count": 0}

        year_groups: dict[str, list[dict]] = {}
        for s in specs:
            name = s.get("name", "")
            year = "其他年款"
            year_match = re.search(r'(\d{4})款', name)
            if year_match:
                year = f"{year_match.group(1)}款"
            year_groups.setdefault(year, []).append({
                "spec_id": s.get("spec_id", ""),
                "name": name,
                "price": s.get("price", ""),
            })

        generations = []
        for year in sorted(year_groups.keys(), reverse=True):
            items = year_groups[year]
            prices = [s["price"] for s in items if s.get("price") and "万" in s["price"]]
            price_range = ""
            if prices:
                nums = []
                for p in prices:
                    found = re.findall(r'[\d.]+', p)
                    nums.extend(float(n) for n in found)
                if nums:
                    price_range = f"{min(nums)}-{max(nums)}万" if min(nums) != max(nums) else f"{min(nums)}万"
            generations.append({
                "year": year,
                "trim_count": len(items),
                "price_range": price_range,
                "trims": items,
            })

        model_name = info.get("name", series_id)
        return {
            "series_id": series_id,
            "model_name": model_name,
            "generations": generations,
            "total_trims": len(specs),
            "latest_year": generations[0]["year"] if generations else "",
            "data_source": f"汽车之家实时数据（{len(specs)}个版本，{len(generations)}个年款）",
        }

    async def get_similar_models(self, series_id: str, limit: int = 8) -> dict:
        """获取同级别竞品车型，基于价格区间和级别匹配"""
        detail = await self.get_model_detail(series_id)
        if "error" in detail and "name" not in detail:
            return {"error": f"无法获取车型信息: {detail.get('error', '')}", "series_id": series_id}

        target_level = detail.get("level", "")
        target_energy = detail.get("energy_type", "")
        target_name = detail.get("name", "")
        price_str = detail.get("price_range", "")
        target_min_price = 0.0
        target_max_price = 999.0
        if price_str and price_str != "暂无":
            nums = re.findall(r'[\d.]+', price_str)
            if len(nums) >= 2:
                target_min_price = float(nums[0]) * 0.6
                target_max_price = float(nums[1]) * 1.4
            elif len(nums) == 1:
                target_min_price = float(nums[0]) * 0.6
                target_max_price = float(nums[0]) * 1.4

        index = await self.build_series_index()
        candidates = []
        for sid, s in index.items():
            if sid == series_id:
                continue
            score = 0
            s_price = s.get("price_range", "")
            s_level = s.get("level", "")
            s_min = 0.0
            s_max = 0.0
            if s_price:
                nums = re.findall(r'[\d.]+', s_price)
                if len(nums) >= 2:
                    s_min, s_max = float(nums[0]), float(nums[1])
                elif len(nums) == 1:
                    s_min = s_max = float(nums[0])
            if s_min > 0 and s_max > 0:
                if s_min >= target_min_price and s_max <= target_max_price:
                    score += 3
                elif s_min <= target_max_price and s_max >= target_min_price:
                    score += 1
            if target_level and s_level and target_level == s_level:
                score += 2
            if target_energy and s.get("energy_type", "") and target_energy == s.get("energy_type", ""):
                score += 1
            if score > 0:
                candidates.append((sid, s, score))

        candidates.sort(key=lambda x: x[2], reverse=True)

        top_candidates = candidates[:limit * 2]
        if target_level and len(top_candidates) > limit:
            verified = []
            sem = asyncio.Semaphore(6)

            async def _verify_one(sid, s, score):
                async with sem:
                    try:
                        d = await self.get_model_detail(sid)
                        if isinstance(d, dict):
                            s_level = d.get("level", "")
                            if s_level == target_level:
                                score += 5
                            elif target_level and s_level and (
                                ("SUV" in target_level and "SUV" in s_level) or
                                ("轿车" in target_level and "轿车" in s_level) or
                                ("MPV" in target_level and "MPV" in s_level)
                            ):
                                score += 3
                    except Exception:
                        pass
                return (sid, s, score)

            verified = await asyncio.gather(*[_verify_one(sid, s, score) for sid, s, score in top_candidates])
            verified = list(verified)
            verified.sort(key=lambda x: x[2], reverse=True)
            top_candidates = verified

        results = []
        seen = set()
        for sid, s, score in top_candidates:
            if sid in seen or len(results) >= limit:
                break
            seen.add(sid)
            results.append({
                "series_id": sid,
                "name": s.get("name", ""),
                "brand_name": s.get("brand_name", ""),
                "price_range": s.get("price_range", ""),
                "relevance": score,
            })

        return {
            "series_id": series_id,
            "model_name": target_name,
            "level": target_level,
            "energy_type": target_energy,
            "price_range": price_str,
            "similar_models": results,
            "count": len(results),
            "data_source": f"汽车之家车系索引（基于价格区间匹配，{len(results)}款竞品）",
        }

    async def search_news(self, series_id: str, keyword: str = "", page: int = 1,
                          page_size: int = 10) -> dict:
        """搜索车型相关资讯文章，使用汽车之家资讯接口"""
        model_name = ""
        info = await self.get_series_info(series_id)
        if "name" in info:
            model_name = info["name"]

        search_kw = keyword.strip() if keyword.strip() else model_name
        if not search_kw:
            return {"articles": [], "count": 0, "series_id": series_id}

        try:
            url = f"https://www.autohome.com.cn/ashx/AjaxGetNewsList.ashx"
            params = {
                "type": "1",
                "keyword": search_kw,
                "page": str(page),
                "pagesize": str(page_size),
            }
            data = await self._get_json(url, params=params)
            if data and isinstance(data, dict):
                items = data.get("result", data.get("list", []))
                if isinstance(items, list):
                    articles = []
                    for item in items[:page_size]:
                        articles.append({
                            "title": item.get("title", ""),
                            "url": item.get("url", item.get("href", "")),
                            "date": item.get("pubdate", item.get("date", "")),
                            "summary": item.get("summary", item.get("description", ""))[:200],
                        })
                    if articles:
                        return {"articles": articles, "count": len(articles),
                                "series_id": series_id, "source": "autohome_news_api"}
        except Exception as e:
            logger.debug(f"资讯API失败: {e}")

        try:
            from src.search.engine import get_search_engine
            engine = get_search_engine()
            results = await engine.search(f"{search_kw} 汽车 资讯", num_results=page_size)
            articles = []
            for r in results:
                if r.title and len(r.title) > 4:
                    articles.append({
                        "title": r.title,
                        "url": r.url,
                        "date": "",
                        "summary": r.description[:200] if r.description else "",
                    })
            if articles:
                return {"articles": articles[:page_size], "count": len(articles[:page_size]),
                        "series_id": series_id, "source": "search_engine"}
        except Exception as e:
            logger.debug(f"搜索引擎降级失败: {e}")

        return {"articles": [], "count": 0, "series_id": series_id,
                "note": "资讯搜索暂不可用"}


_api_instance: AutohomeAPI | None = None
_api_lock = asyncio.Lock()


async def get_autohome_api() -> AutohomeAPI:
    global _api_instance
    async with _api_lock:
        if _api_instance is None:
            _api_instance = AutohomeAPI()
        return _api_instance


async def close_autohome_api():
    global _api_instance
    if _api_instance:
        await _api_instance.close()
        _api_instance = None
