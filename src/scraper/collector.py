import asyncio
import json
import random
import re
import logging
from src.scraper.fetcher import ReviewFetcher
from src.scraper.parser import ReviewParser
from src.scraper.searcher import ModelSearcher
from src.storage.db import session_scope
from src.models.orm import OwnerReview, ReviewTag
from sqlalchemy.dialects.sqlite import insert

logger = logging.getLogger(__name__)

KAOUBEI_API = "https://koubeiipv6.app.autohome.com.cn/pc/series/list"

TAG_KEYWORDS = {
    "pro": {
        "空间大": ["空间大", "空间宽敞", "空间充裕", "空间够用", "空间足", "后排空间", "乘坐空间大"],
        "外观好看": ["外观好看", "颜值高", "外观漂亮", "外观大气", "造型好看", "外观时尚", "外观满意"],
        "动力强": ["动力强", "动力足", "动力充沛", "加速快", "提速快", "动力够用", "动力满意"],
        "续航长": ["续航长", "续航够", "续航满意", "续航扎实", "续航足", "续航表现好"],
        "舒适性好": ["舒适", "座椅舒服", "座椅舒适", "悬挂软", "减震好", "隔音好", "静谧性好", "乘坐舒适"],
        "性价比高": ["性价比高", "性价比不错", "价格实惠", "值得买", "划算", "物有所值"],
        "操控好": ["操控好", "操控灵活", "方向盘轻", "转向精准", "好开", "驾驶感受好"],
        "配置丰富": ["配置丰富", "配置高", "功能多", "辅助驾驶", "L2", "自适应巡航", "自动泊车"],
        "油耗低": ["油耗低", "省油", "油耗满意", "油耗不错", "能耗低", "电耗低"],
        "内饰好": ["内饰好看", "内饰精致", "内饰满意", "用料好", "做工精细", "质感好"],
    },
    "con": {
        "空间小": ["空间小", "空间不够", "后排拥挤", "后备箱小", "乘坐空间小"],
        "外观不好看": ["外观不好看", "颜值低", "外观一般", "造型普通"],
        "动力弱": ["动力弱", "动力不足", "起步慢", "加速慢", "提速慢", "动力差"],
        "续航短": ["续航短", "续航不够", "续航虚", "续航打折", "掉电快"],
        "舒适性差": ["悬挂硬", "减震差", "隔音差", "噪音大", "胎噪大", "风噪大", "异响", "颠簸"],
        "性价比低": ["性价比低", "价格贵", "价格高", "不值", "减配"],
        "操控差": ["操控差", "方向盘重", "转向模糊", "不好开"],
        "内饰差": ["内饰差", "内饰一般", "用料差", "塑料感强", "做工粗糙"],
        "油耗高": ["油耗高", "费油", "油耗大", "能耗高", "电耗高"],
    },
}


def extract_tags(text: str, sentiment_hint: str = "") -> list[dict]:
    """基于关键词匹配从口碑文本中提取标签

    sentiment_hint: "pro" 或 "con"，指定只提取对应情感的标签。
    为空时提取所有标签（向后兼容）。
    """
    if not text or not text.strip():
        return []
    tags = []
    search_map = {}
    if sentiment_hint:
        search_map = {sentiment_hint: TAG_KEYWORDS.get(sentiment_hint, {})}
    else:
        search_map = TAG_KEYWORDS
    for sentiment, tag_map in search_map.items():
        for tag_name, keywords in tag_map.items():
            for kw in keywords:
                if kw in text:
                    tags.append({
                        "tag_name": tag_name,
                        "sentiment": sentiment,
                        "source_text": kw,
                        "confidence": 0.8,
                    })
                    break
    return tags


class ReviewCollector:
    def __init__(self, fetcher: ReviewFetcher):
        self.fetcher = fetcher
        self.parser = ReviewParser()
        self.searcher = ModelSearcher(fetcher)
        self._series_name_cache: dict[str, str] = {}

    async def _get_series_display_name(self, series_id: str) -> str:
        """从车系索引中获取车系名称（如'银河E5'），带缓存"""
        if series_id in self._series_name_cache:
            return self._series_name_cache[series_id]
        try:
            from src.api.autohome_api import get_autohome_api
            api = await get_autohome_api()
            index = await api.build_series_index()
            info = index.get(series_id)
            name = info.get("name", "") if info else ""
            self._series_name_cache[series_id] = name
            return name
        except Exception as e:
            logger.warning(f"获取车系名称失败: {e}")
            return ""

    async def resolve_target(self, input_str: str) -> dict:
        url_match = re.search(r'k\.autohome\.com\.cn/(\d+)/', input_str)
        if url_match:
            return {"series_id": url_match.group(1), "method": "url"}
        results = await self.searcher.search(input_str)
        if results:
            return {"series_id": results[0]["series_id"], "method": "search", "results": results}
        raise ValueError(f"未找到匹配车型: {input_str}")

    async def _fetch_koubei_api(self, series_id: str, page_index: int = 1,
                                page_size: int = 10, yearid: int = 0) -> dict | None:
        url = (f"{KAOUBEI_API}?pm=3&seriesId={series_id}&pageIndex={page_index}"
               f"&pageSize={page_size}&yearid={yearid}&ge=0&seriesSummaryKey=0&order=0")
        html = await self.fetcher.fetch_page(url)
        if not html:
            return None

        match = re.search(r'<pre>(.*?)</pre>', html, re.DOTALL)
        json_str = match.group(1) if match else html

        try:
            data = json.loads(json_str)
            return data.get("result", {})
        except (json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"口碑API解析失败: {e}")
            return None

    def _parse_api_review(self, item: dict, series_display_name: str = "") -> dict:
        best_text = ""
        worst_text = ""
        for c in item.get("contents", []):
            name = c.get("structuredname", "")
            content = c.get("content", "")
            if "满意" in name and "不满意" not in name:
                best_text = content
            elif "不满意" in name:
                worst_text = content

        dimensions = {}
        for s in item.get("scoreList", []):
            name = s.get("name", "")
            value = s.get("value", "")
            try:
                dimensions[name] = int(value)
            except (ValueError, TypeError):
                pass

        koubei_id = item.get("Koubeiid") or item.get("showId", "")
        review_id = f"k_{koubei_id}" if koubei_id else f"k_api_{item.get('userid', 0)}_{item.get('posttime', '')}"

        series_name = item.get("seriesname", "")
        spec_name = item.get("specname", "")
        if series_name and series_name.lower() != "none":
            model_full_name = f"{series_name} {spec_name}".strip()
        elif series_display_name:
            model_full_name = f"{series_display_name} {spec_name}".strip()
        else:
            model_full_name = spec_name

        purchase_date = item.get("boughtDate") or item.get("posttime", "")

        return {
            "review_id": review_id,
            "owner_id": item.get("username", ""),
            "model_full_name": model_full_name,
            "purchase_date": purchase_date,
            "best_review_text": best_text,
            "worst_review_text": worst_text,
            "score": item.get("averageScore"),
            "dimensions": dimensions,
            "source": "api",
            "_raw_item": item,
        }

    async def collect(self, series_id: str, max_pages: int | None = None,
                      use_llm: bool = True) -> int:
        if max_pages is not None and not isinstance(max_pages, int):
            max_pages = int(max_pages)
        result = await self._fetch_koubei_api(series_id, page_index=1, page_size=20)
        if result and result.get("list"):
            return await self._collect_via_api(series_id, result, max_pages, use_llm=use_llm)

        logger.info("API不可用，降级到HTML解析")
        return await self._collect_via_html(series_id, max_pages, use_llm=use_llm)

    async def _collect_via_api(self, series_id: str, first_result: dict,
                               max_pages: int | None = None, use_llm: bool = True) -> int:
        if max_pages is not None and not isinstance(max_pages, int):
            max_pages = int(max_pages)
        page_count = first_result.get("pagecount", 1)
        row_count = first_result.get("rowcount", 0)
        logger.info(f"口碑API: 共{row_count}条, {page_count}页")

        series_display_name = await self._get_series_display_name(series_id)

        all_reviews = []
        reviews = [self._parse_api_review(item, series_display_name) for item in first_result.get("list", [])]
        saved = self._save_reviews(reviews, series_id)
        all_reviews.extend(reviews)
        logger.info(f"第1/{page_count}页: {len(reviews)}条, 已保存{saved}条")

        actual_pages = min(page_count, max_pages) if max_pages else page_count
        if actual_pages * 20 < row_count:
            actual_pages = (row_count + 19) // 20
            logger.info(f"API返回页数不足，按总量修正: {actual_pages}页")
        empty_page_count = 0
        MAX_EMPTY_PAGES = 3

        for page in range(2, actual_pages + 1):
            await asyncio.sleep(random.uniform(0.3, 0.8))
            result = await self._fetch_koubei_api(series_id, page_index=page, page_size=20)
            if not result or not result.get("list"):
                empty_page_count += 1
                logger.warning(f"第{page}页无数据（连续空页{empty_page_count}/{MAX_EMPTY_PAGES}）")
                if empty_page_count >= MAX_EMPTY_PAGES:
                    logger.warning(f"连续{MAX_EMPTY_PAGES}页无数据，停止采集")
                    break
                continue

            empty_page_count = 0
            page_reviews = [self._parse_api_review(item, series_display_name) for item in result["list"]]
            page_saved = self._save_reviews(page_reviews, series_id)
            all_reviews.extend(page_reviews)
            saved += page_saved
            logger.info(f"第{page}/{actual_pages}页: {len(page_reviews)}条, 累计{saved}条")

        if len(all_reviews) < row_count:
            logger.warning(f"采集不完整: 期望{row_count}条, 实际{len(all_reviews)}条，按年款补采")
            await self._collect_by_years(series_id, all_reviews, row_count, series_display_name)

        if use_llm:
            await self._llm_extract_all_tags(all_reviews, series_id)

        return saved

    async def _collect_by_years(self, series_id: str, all_reviews: list,
                                 row_count: int, series_display_name: str):
        """按年款(yearid)分别采集，突破200页上限"""
        syear_ids = set()
        for r in all_reviews:
            raw = r.get("_raw_item", {})
            syid = raw.get("syearId")
            if syid:
                syear_ids.add(syid)

        if not syear_ids:
            logger.warning("未找到syearId，无法按年款补采")
            return

        logger.info(f"发现 {len(syear_ids)} 个年款: {sorted(syear_ids)}")

        for syid in sorted(syear_ids):
            result = await self._fetch_koubei_api(
                series_id, page_index=1, page_size=10, yearid=syid
            )
            if not result or not result.get("list"):
                continue

            yr_rowcount = result.get("rowcount", 0)
            yr_pagecount = result.get("pagecount", 0)
            existing_ids = {r["review_id"] for r in all_reviews}

            page_reviews = [self._parse_api_review(item, series_display_name) for item in result["list"]]
            new_reviews = [r for r in page_reviews if r["review_id"] not in existing_ids]
            if new_reviews:
                self._save_reviews(new_reviews, series_id)
                all_reviews.extend(new_reviews)
                existing_ids.update(r["review_id"] for r in new_reviews)

            for page in range(2, yr_pagecount + 1):
                await asyncio.sleep(random.uniform(0.3, 0.8))
                result = await self._fetch_koubei_api(
                    series_id, page_index=page, page_size=10, yearid=syid
                )
                if not result or not result.get("list"):
                    break
                page_reviews = [self._parse_api_review(item, series_display_name) for item in result["list"]]
                new_reviews = [r for r in page_reviews if r["review_id"] not in existing_ids]
                if new_reviews:
                    self._save_reviews(new_reviews, series_id)
                    all_reviews.extend(new_reviews)
                    existing_ids.update(r["review_id"] for r in new_reviews)

            logger.info(f"年款{syear_ids if False else syid}: {yr_rowcount}条, 补采完成, 总计{len(all_reviews)}条")

        if len(all_reviews) >= row_count:
            logger.info(f"补采完成: 总计{len(all_reviews)}条 >= 期望{row_count}条")
        else:
            logger.warning(f"补采后仍不完整: {len(all_reviews)}/{row_count}条")

    async def _collect_via_html(self, series_id: str, max_pages: int | None = None,
                                use_llm: bool = True) -> int:
        if max_pages is not None and not isinstance(max_pages, int):
            max_pages = int(max_pages)
        first_url = self.fetcher.build_url(series_id, page=1)
        html = await self.fetcher.fetch_page(first_url)
        reviews = self.parser.parse_review_list(html)
        total_pages = self.parser.parse_total_pages(html) or 1
        saved = self._save_reviews(reviews, series_id)
        all_reviews = list(reviews)

        actual_pages = min(total_pages, max_pages) if max_pages else total_pages
        for page in range(2, actual_pages + 1):
            await asyncio.sleep(self.fetcher.random_delay())
            url = self.fetcher.build_url(series_id, page=page)
            html = await self.fetcher.fetch_page(url)
            page_reviews = self.parser.parse_review_list(html)
            saved += self._save_reviews(page_reviews, series_id)
            all_reviews.extend(page_reviews)
            logger.info(f"Page {page}/{actual_pages}: {len(page_reviews)} reviews, total: {saved}")

        if use_llm:
            await self._llm_extract_all_tags(all_reviews, series_id)

        return saved

    def _save_reviews(self, reviews: list[dict], model_id: str) -> int:
        from datetime import date as date_type
        with session_scope() as session:
            count = 0
            for r in reviews:
                purchase_date = r.get("purchase_date")
                if isinstance(purchase_date, str) and purchase_date:
                    try:
                        from datetime import datetime
                        for fmt in ("%Y-%m-%d", "%Y-%m", "%Y.%m.%d", "%Y.%m"):
                            try:
                                purchase_date = datetime.strptime(
                                    purchase_date.replace(".", "-"), fmt
                                ).date()
                                break
                            except ValueError:
                                continue
                        else:
                            purchase_date = None
                    except (ValueError, TypeError):
                        purchase_date = None
                elif not isinstance(purchase_date, date_type):
                    purchase_date = None

                stmt = insert(OwnerReview).values(
                    review_id=r["review_id"],
                    owner_id=r["owner_id"],
                    model_full_name=r["model_full_name"],
                    model_id=model_id,
                    purchase_date=purchase_date,
                    best_review_text=r["best_review_text"],
                    worst_review_text=r["worst_review_text"],
                    raw_json=r,
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["review_id"],
                    set_=dict(best_review_text=r["best_review_text"],
                              worst_review_text=r["worst_review_text"],
                              model_full_name=r["model_full_name"])
                )
                session.execute(stmt)

                best_text = r.get("best_review_text", "")
                worst_text = r.get("worst_review_text", "")

                r["_has_text"] = bool((best_text or "").strip() or (worst_text or "").strip())

                if r["_has_text"]:
                    existing_tags = session.query(ReviewTag).filter(
                        ReviewTag.review_id == r["review_id"]
                    ).count()
                    if existing_tags == 0:
                        pro_tags = extract_tags(best_text, sentiment_hint="pro")
                        con_tags = extract_tags(worst_text, sentiment_hint="con")
                        all_tags = pro_tags + con_tags
                        for tag in all_tags:
                            session.add(ReviewTag(
                                review_id=r["review_id"],
                                owner_id=r.get("owner_id", ""),
                                model_full_name=r.get("model_full_name", ""),
                                model_id=model_id,
                                tag_name=tag["tag_name"],
                                sentiment=tag["sentiment"],
                                source_text=tag.get("source_text", ""),
                                confidence=tag.get("confidence", 0.8),
                            ))
                        r["_keyword_tagged"] = len(all_tags)

                count += 1
        return count

    async def _llm_extract_all_tags(self, reviews: list[dict], model_id: str,
                                     progress_callback=None) -> int:
        """对有文本且无标签的口碑使用 LLM 增量提取标签"""
        text_reviews = [r for r in reviews if r.get("_has_text")]
        if not text_reviews:
            return 0

        with session_scope() as session:
            tagged_ids = {r[0] for r in session.query(ReviewTag.review_id).filter(
                ReviewTag.model_id == model_id
            ).distinct().all()}

        untagged = [r for r in text_reviews if r["review_id"] not in tagged_ids]
        if not untagged:
            logger.info(f"所有 {len(text_reviews)} 条口碑已有标签，跳过 LLM 提取")
            return 0

        logger.info(f"启动 LLM 增量标签提取: {len(untagged)}/{len(text_reviews)} 条无标签口碑")

        try:
            from src.nlp.tagger import get_tagger
            tagger = await get_tagger()

            llm_results = await tagger.batch_extract(
                untagged, concurrency=0, progress_callback=progress_callback
            )
        except Exception as e:
            logger.error(f"LLM 标签提取失败: {e}")
            return 0

        saved = 0
        with session_scope() as session:
            for rid, tags in llm_results.items():
                if not tags:
                    continue
                session.query(ReviewTag).filter(
                    ReviewTag.review_id == rid
                ).delete()
                review_info = next((r for r in untagged if r["review_id"] == rid), {})
                for tag in tags:
                    session.add(ReviewTag(
                        review_id=rid,
                        owner_id=review_info.get("owner_id", ""),
                        model_full_name=review_info.get("model_full_name", ""),
                        model_id=model_id,
                        tag_name=tag["tag_name"],
                        sentiment=tag["sentiment"],
                        source_text=tag.get("source_text", ""),
                        confidence=tag.get("confidence", 0.8),
                    ))
                saved += 1

        logger.info(f"LLM 标签提取完成: {saved} 条口碑补充了标签")
        return saved
