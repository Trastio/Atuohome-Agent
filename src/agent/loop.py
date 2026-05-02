import json
import logging
from typing import Optional, Callable, Awaitable
from src.agent.types import ToolCall, ToolResult, AgentMessage

logger = logging.getLogger(__name__)

MAX_LOOP = 10


class AgentLoop:
    def __init__(self, llm_client, tools: list[dict],
                 tool_functions: Optional[dict[str, Callable[..., Awaitable[dict]]]] = None,
                 system_prompt: Optional[str] = None):
        self.llm = llm_client
        self.tools = tools
        self.tool_fns = tool_functions or {}
        self.system_prompt = system_prompt
        self.messages: list[dict] = []
        if system_prompt:
            self.messages.append(AgentMessage.make_system(system_prompt))

    def add_user_message(self, text: str):
        self.messages.append(AgentMessage.make_user(text))

    async def run(self) -> dict:
        loop_count = 0
        while loop_count < MAX_LOOP:
            loop_count += 1
            response = await self.llm.chat(
                messages=self.messages,
                tools=self.tools if self.tools else None,
            )
            choice = response["choices"][0]["message"]

            if choice.get("content") and not choice.get("tool_calls"):
                self.messages.append(AgentMessage.make_assistant(choice["content"]))
                return AgentMessage.make_assistant(choice["content"])

            if choice.get("tool_calls"):
                tool_calls = [
                    ToolCall(id=tc["id"], name=tc["function"]["name"],
                             arguments=tc["function"]["arguments"])
                    for tc in choice["tool_calls"]
                ]
                self.messages.append(AgentMessage.make_assistant_with_tools(tool_calls))

                for tc in tool_calls:
                    result = await self._execute_tool(tc)
                    self.messages.append(AgentMessage.make_tool_result(result))

            else:
                break

        return AgentMessage.make_assistant("抱歉，处理超时，请简化问题重试。")

    async def _execute_tool(self, tc: ToolCall) -> ToolResult:
        fn = self.tool_fns.get(tc.name)
        if fn is None:
            return ToolResult(tool_call_id=tc.id, name=tc.name,
                              error=f"工具 '{tc.name}' 不存在")

        try:
            args = json.loads(tc.arguments)
            output = await fn(**args)
            content = json.dumps(output, ensure_ascii=False)
            return ToolResult(tool_call_id=tc.id, name=tc.name, content=content)
        except Exception as e:
            logger.warning(f"Tool {tc.name} error: {e}")
            return ToolResult(tool_call_id=tc.id, name=tc.name, error=str(e))
