import json
import re
import logging
import httpx

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位汽车产品分析师。请分析以下车主口碑文本，从中提取买点（优点）和槽点（缺点）标签。

规则：
1. 标签不超过8个字，使用汽车行业通用表述（如"用电成本低""高速隔音差"）
2. 只提取有明确评价倾向的内容，忽略纯客观事实描述
3. 每个标签附带 0-1 之间的置信度和原始句子片段
4. 输出严格JSON格式，不要包含任何其他文字

示例输出：
{"pros":[{"tag":"用电成本极低","confidence":0.95,"source":"电费才花了三百多块钱"}],"cons":[{"tag":"高速隔音差","confidence":0.90,"source":"胎噪和风噪就比较明显"}]}"""


class LLMClient:
    def __init__(self, base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1",
                 api_key: str = "", model: str = "qwen-max"):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        if not self.api_key:
            logger.warning("LLMClient: DASHSCOPE_API_KEY 未设置，分析功能将失败")

    def build_prompt(self, best_review: str, worst_review: str) -> str:
        return f"""最满意：
{best_review}

最不满意：
{worst_review}"""

    def parse_response(self, response_text: str) -> dict:
        text = response_text.strip()
        code_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
        if code_match:
            text = code_match.group(1).strip()
        brace_match = re.search(r'\{.*\}', text, re.DOTALL)
        if brace_match:
            text = brace_match.group(0)
        try:
            data = json.loads(text)
            return {"pros": data.get("pros", []), "cons": data.get("cons", [])}
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse LLM JSON: {e}\nRaw: {text[:200]}")
            return {"pros": [], "cons": []}

    async def analyze(self, best_review: str, worst_review: str, max_retries: int = 3) -> dict:
        import asyncio
        user_prompt = self.build_prompt(best_review, worst_review)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "max_tokens": 1024,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }

        for attempt in range(max_retries):
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions", headers=headers, json=body,
                )
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", "5"))
                    logger.warning(f"Rate limited (attempt {attempt + 1}/{max_retries}), waiting {retry_after}s")
                    await asyncio.sleep(retry_after)
                    if attempt == max_retries - 1:
                        return {"pros": [], "cons": [], "error": "rate_limited"}
                    continue
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                return self.parse_response(content)
