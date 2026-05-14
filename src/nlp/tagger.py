"""LLM 标签提取器：使用 qwen3.5-27b 从口碑文本中语义提取买点/槽点标签

策略：关键词匹配优先（快速零成本），LLM 兜底补充（语义理解）。
- 关键词已命中的口碑不再调用 LLM
- 关键词未命中的口碑由 LLM 从预定义标签集选择 + 发现新标签
- 支持批量处理、速率控制、断点续传
"""
import json
import asyncio
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

TAGGER_BASE_URL = os.environ.get(
    "TAGGER_LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4"
)
TAGGER_API_KEY = (
    os.environ.get("TAGGER_LLM_API_KEY", "")
    or os.environ.get("GLM_api", "")
    or os.environ.get("DASHSCOPE_API_KEY", "")
)
TAGGER_MODEL = os.environ.get("TAGGER_LLM_MODEL", "GLM-4-Flash-250414")

_REASONING_MODEL_PATTERNS = ["reasoning", "thinking", "deepseek-r1", "deepseek-reasoner", "o1", "o3"]


def _is_reasoning_model(model: str) -> bool:
    model_lower = model.lower()
    return any(p in model_lower for p in _REASONING_MODEL_PATTERNS)

PRO_TAGS = [
    "空间大", "外观好看", "动力强", "续航长", "舒适性好",
    "性价比高", "操控好", "配置丰富", "油耗低", "内饰好",
]
CON_TAGS = [
    "空间小", "外观不好看", "动力弱", "续航短", "舒适性差",
    "性价比低", "操控差", "内饰差", "油耗高",
]

TAGGER_SYSTEM_PROMPT = """你是一个汽车口碑标签提取器。从车主口碑文本中提取买点（正面）和槽点（负面）标签。

## 预定义标签集

买点标签：空间大、外观好看、动力强、续航长、舒适性好、性价比高、操控好、配置丰富、油耗低、内饰好
槽点标签：空间小、外观不好看、动力弱、续航短、舒适性差、性价比低、操控差、内饰差、油耗高

## 提取规则

1. 优先从预定义标签集中选择语义匹配的标签
2. 如果口碑文本中存在预定义标签无法覆盖的明显买点或槽点，可以新增自定义标签（不超过8字）
3. 语义泛化：同义表达应归入同一标签
   - "空间很大"、"空间超大"、"后排很宽敞" → 空间大
   - "续航扎实"、"续航超出预期" → 续航长
   - "胎噪大"、"风噪明显"、"隔音差" → 舒适性差
   - "塑料感强"、"做工粗糙" → 内饰差
4. 每条口碑至少提取1个标签，最多5个标签
5. 必须提供 source_text（触发该标签的原文片段）

## 输出格式

严格输出 JSON，不要输出其他内容：
{"tags": [{"tag_name": "标签名", "sentiment": "pro或con", "confidence": 0.9, "source_text": "原文片段"}]}"""

TAGGER_USER_TEMPLATE = """请从以下车主口碑文本中提取标签：

【最满意】{best_text}

【最不满意】{worst_text}

请输出 JSON 格式的标签列表。"""


def _build_messages(best_text: str, worst_text: str) -> list[dict]:
    best = best_text.strip() if best_text else "（无内容）"
    worst = worst_text.strip() if worst_text else "（无内容）"
    return [
        {"role": "system", "content": TAGGER_SYSTEM_PROMPT},
        {"role": "user", "content": TAGGER_USER_TEMPLATE.format(best_text=best, worst_text=worst)},
    ]


def _parse_response(response: dict) -> list[dict]:
    """解析 LLM 返回的 JSON 标签列表"""
    try:
        choices = response.get("choices", [])
        if not choices:
            return []
        content = choices[0].get("message", {}).get("content", "")
        content = content.strip()
        import re
        content = re.sub(r'<think[\s\S]*?</think\s*>', '', content, flags=re.IGNORECASE).strip()
        if content.startswith("```"):
            lines = content.split("\n")
            content = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        if content.startswith("```json"):
            lines = content.split("\n")
            content = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        data = json.loads(content)
        if isinstance(data, list):
            tags = data
        elif isinstance(data, dict):
            tags = data.get("tags", [])
        else:
            tags = []
        result = []
        for tag in tags:
            tag_name = tag.get("tag_name", "").strip()
            sentiment = tag.get("sentiment", "")
            if not tag_name or sentiment not in ("pro", "con"):
                continue
            confidence = tag.get("confidence", 0.8)
            try:
                confidence = float(confidence)
            except (ValueError, TypeError):
                confidence = 0.8
            confidence = max(0.0, min(1.0, confidence))
            source_text = tag.get("source_text", "")[:100]
            result.append({
                "tag_name": tag_name,
                "sentiment": sentiment,
                "confidence": confidence,
                "source_text": source_text,
            })
        return result
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        logger.warning(f"LLM 标签解析失败: {e}, content={content[:200] if 'content' in dir() else ''}")
        return []


class LLMTagger:
    """LLM 标签提取器，基于 qwen3.5-27b"""

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 model: str | None = None):
        self.base_url = base_url or TAGGER_BASE_URL
        self.api_key = api_key or TAGGER_API_KEY
        self.model = model or TAGGER_MODEL
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> "httpx.AsyncClient":
        if self._client is None:
            import httpx
            limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
            timeout = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=30.0)
            self._client = httpx.AsyncClient(timeout=timeout, limits=limits)
        return self._client

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def extract_tags(self, best_text: str, worst_text: str,
                           max_retries: int = 3) -> list[dict]:
        """对单条口碑提取标签"""
        if not best_text.strip() and not worst_text.strip():
            return []

        messages = _build_messages(best_text, worst_text)
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 1024,
        }
        if not _is_reasoning_model(self.model):
            body["temperature"] = 0

        client = await self._get_client()
        last_error = None

        for attempt in range(max_retries):
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                )
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", "5"))
                    logger.warning(f"标签提取限流，等待 {retry_after}s")
                    await asyncio.sleep(retry_after)
                    continue
                if resp.status_code >= 400:
                    err = resp.text[:500]
                    logger.error(f"标签提取 API 错误 {resp.status_code}: {err}")
                    resp.raise_for_status()
                result = resp.json()
                tags = _parse_response(result)
                return tags
            except Exception as e:
                last_error = e
                wait = 3 * (2 ** attempt)
                logger.warning(f"标签提取失败 (attempt {attempt + 1}/{max_retries}): {type(e).__name__}: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait)

        logger.error(f"标签提取最终失败: {type(last_error).__name__}: {last_error}")
        return []

    async def batch_extract(self, reviews: list[dict],
                            concurrency: int = 0,
                            skip_review_ids: set | None = None,
                            progress_callback=None) -> dict[str, list[dict]]:
        """并发批量提取标签，返回 {review_id: [tag_dict, ...]}

        reviews: [{"review_id": ..., "best_review_text": ..., "worst_review_text": ...}]
        concurrency: 最大并发请求数（0表示从环境变量读取，默认10）
        skip_review_ids: 已有标签的口碑 ID 集合，跳过不处理
        progress_callback: 进度回调函数 callback(processed, total, skipped)
        """
        if concurrency <= 0:
            concurrency = int(os.environ.get("TAGGER_CONCURRENCY", "10"))
        skip = skip_review_ids or set()
        semaphore = asyncio.Semaphore(concurrency)
        results: dict[str, list[dict]] = {}
        total = len(reviews)
        processed = 0
        skipped = 0
        lock = asyncio.Lock()

        async def process_one(r: dict):
            nonlocal processed, skipped
            rid = r.get("review_id", "")
            if rid in skip:
                async with lock:
                    skipped += 1
                return None

            best = r.get("best_review_text", "") or ""
            worst = r.get("worst_review_text", "") or ""
            if not best.strip() and not worst.strip():
                async with lock:
                    skipped += 1
                return None

            async with semaphore:
                tags = await self.extract_tags(best, worst)

            async with lock:
                processed += 1
                if processed % 10 == 0 or processed == total:
                    logger.info(f"LLM 标签提取进度: {processed}/{total} (跳过 {skipped})")
                    if progress_callback:
                        try:
                            progress_callback(processed, total, skipped)
                        except Exception:
                            pass

            if tags:
                return (rid, tags)
            return None

        tasks = [process_one(r) for r in reviews]
        gathered = await asyncio.gather(*tasks, return_exceptions=True)

        for item in gathered:
            if isinstance(item, tuple) and len(item) == 2:
                rid, tags = item
                results[rid] = tags

        logger.info(f"LLM 标签提取完成: 处理 {processed} 条, 跳过 {skipped} 条, 提取标签 {sum(len(v) for v in results.values())} 个")
        return results


_tagger: LLMTagger | None = None


async def get_tagger() -> LLMTagger:
    global _tagger
    if _tagger is None:
        _tagger = LLMTagger()
    return _tagger


async def close_tagger():
    global _tagger
    if _tagger:
        await _tagger.close()
        _tagger = None
