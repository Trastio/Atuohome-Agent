import json


def sse_event(event_type: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    lines = [f"event: {event_type}", f"data: {payload}"]
    if event_type == "done":
        lines.append("")
        lines.append("[DONE]")
    else:
        lines.append("")
    return "\n".join(lines)


async def stream_agent_response(loop: "AgentLoop") -> str:
    """Generator that yields SSE event strings during agent execution."""
    import asyncio
    import json

    loop_count = 0
    while loop_count < 10:
        loop_count += 1
        response = await loop.llm.chat(
            messages=loop.messages,
            tools=loop.tools if loop.tools else None,
            stream=True,
        )

        content_chunks = []
        tool_calls = {}
        finish_reason = None

        async for chunk in response:
            delta = chunk["choices"][0].get("delta", {})
            finish_reason = chunk["choices"][0].get("finish_reason")

            if delta.get("content"):
                content_chunks.append(delta["content"])
                yield sse_event("text", {"content": delta["content"]})

            if delta.get("tool_calls"):
                for tc_delta in delta["tool_calls"]:
                    idx = tc_delta.get("index", 0)
                    if idx not in tool_calls:
                        tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                    if "id" in tc_delta:
                        tool_calls[idx]["id"] += tc_delta["id"]
                    fn = tc_delta.get("function", {})
                    tool_calls[idx]["name"] += fn.get("name", "")
                    tool_calls[idx]["arguments"] += fn.get("arguments", "")

        if finish_reason == "stop" and not tool_calls:
            text = "".join(content_chunks)
            loop.messages.append(AgentMessage.make_assistant(text))
            yield sse_event("done", {"content": text})
            return

        if tool_calls:
            from src.agent.types import ToolCall, AgentMessage
            tcs = [
                ToolCall(id=tc["id"], name=tc["name"], arguments=tc["arguments"])
                for tc in tool_calls.values()
            ]
            loop.messages.append(AgentMessage.make_assistant_with_tools(tcs))

            for tc in tcs:
                yield sse_event("tool_call", {"name": tc.name, "args": tc.arguments})
                result = await loop._execute_tool(tc)
                loop.messages.append(AgentMessage.make_tool_result(result))
                if result.is_error:
                    yield sse_event("tool_result", {"name": tc.name, "error": result.error})
                else:
                    yield sse_event("tool_result", {"name": tc.name, "content": result.content[:200]})

    yield sse_event("done", {})
