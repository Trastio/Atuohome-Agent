import json
import re
import os
import logging
import httpx
import asyncio

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位汽车产品分析师。请分析以下车主口碑文本，从中提取买点（优点）和槽点（缺点）标签。

规则：
1. 标签不超过8个字，使用汽车行业通用表述（如"用电成本低""高速隔音差"）
2. 只提取有明确评价倾向的内容，忽略纯客观事实描述
3. 每个标签附带 0-1 之间的置信度和原始句子片段
4. 输出严格JSON格式，不要包含任何其他文字

示例输出：
{"pros":[{"tag":"用电成本极低","confidence":0.95,"source":"电费才花了三百多块钱"}],"cons":[{"tag":"高速隔音差","confidence":0.90,"source":"胎噪和风噪就比较明显"}]}"""


class BaseLLMClient:
    """Shared OpenAI-compatible LLM client — handles HTTP, rate-limiting, streaming."""

    def __init__(self, base_url: str = "", api_key: str = "", model: str = "qwen-max"):
        self.base_url = base_url or os.environ.get(
            "LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.api_key = api_key or os.environ.get("DASHSCOPE_API_KEY", "")
        self.model = model or os.environ.get("LLM_MODEL", "qwen-max")
        if not self.api_key:
            logger.warning("DASHSCOPE_API_KEY 未设置，LLM 调用将失败。请设置环境变量后重启。")
        self._http_client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=120.0)
        return self._http_client

    async def close(self):
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def chat_nonstream(self, messages: list, tools: list | None = None,
                              max_tokens: int = 2048, temperature: float = 0,
                              max_retries: int = 3) -> dict:
        body = {
            "model": self.model, "messages": messages,
            "max_tokens": max_tokens, "temperature": temperature,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        client = await self._get_client()
        for attempt in range(max_retries):
            resp = await client.post(f"{self.base_url}/chat/completions",
                                      headers=self._headers(), json=body)
            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", "5"))
                logger.warning(f"Rate limited (attempt {attempt + 1}/{max_retries}), waiting {retry_after}s")
                await asyncio.sleep(retry_after)
                if attempt == max_retries - 1:
                    raise RuntimeError("Rate limited after max retries")
                continue
            resp.raise_for_status()
            return resp.json()

    async def chat_stream(self, messages: list, tools: list | None = None,
                           max_tokens: int = 2048, temperature: float = 0,
                           max_retries: int = 3):
        """Async generator yielding parsed SSE chunks."""
        body = {
            "model": self.model, "messages": messages,
            "max_tokens": max_tokens, "temperature": temperature, "stream": True,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        client = await self._get_client()
        for attempt in range(max_retries):
            async with client.stream("POST", f"{self.base_url}/chat/completions",
                                      headers=self._headers(), json=body) as resp:
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", "5"))
                    logger.warning(f"Rate limited (attempt {attempt + 1}/{max_retries}), waiting {retry_after}s")
                    await asyncio.sleep(retry_after)
                    if attempt < max_retries - 1:
                        continue
                    raise RuntimeError("Rate limited after max retries")
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if line.startswith("data: "):
                        data = line[6:]
                        if data == "[DONE]":
                            return
                        yield json.loads(data)
                return


class LLMClient:
    """Review analysis client — wraps BaseLLMClient for tag extraction."""

    def __init__(self, base_url: str = "", api_key: str = "", model: str = ""):
        self._llm = BaseLLMClient(base_url=base_url, api_key=api_key, model=model)

    async def close(self):
        await self._llm.close()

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
        import httpx
        user_prompt = self.build_prompt(best_review, worst_review)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        for attempt in range(max_retries):
            try:
                data = await self._llm.chat_nonstream(messages, max_tokens=1024)
                content = data["choices"][0]["message"]["content"]
                return self.parse_response(content)
            except RuntimeError:
                if attempt == max_retries - 1:
                    return {"pros": [], "cons": [], "error": "rate_limited"}
            except (httpx.HTTPStatusError, httpx.RequestError) as e:
                logger.warning(f"LLM HTTP error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt == max_retries - 1:
                    return {"pros": [], "cons": [], "error": str(e)}
                await asyncio.sleep(1)
