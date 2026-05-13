from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal, Optional

from src.agent.compression import SubagentCompression
from src.agent.loop import AgentLoop
from src.agent.types import AgentMessage

logger = logging.getLogger(__name__)


@dataclass
class TodoItem:
    id: str
    text: str
    status: Literal["pending", "in_progress", "completed"] = "pending"


class TodoManager:
    def __init__(self, max_items: int = 20):
        self.todos: list[TodoItem] = []
        self.max_items = max_items
        self.rounds_since_todo: int = 0

    def update(self, items: list[str]):
        new_todos = [TodoItem(id=str(i), text=text)
                     for i, text in enumerate(items[:self.max_items])]
        self.todos = new_todos
        self.rounds_since_todo = 0

    def set_in_progress(self, item_id: str):
        for t in self.todos:
            if t.status == "in_progress":
                t.status = "pending"
        for t in self.todos:
            if t.id == item_id:
                t.status = "in_progress"
                break
        self.rounds_since_todo = 0

    def complete(self, item_id: str):
        for t in self.todos:
            if t.id == item_id:
                t.status = "completed"
                break
        self.rounds_since_todo = 0

    def render(self) -> str:
        completed = sum(1 for t in self.todos if t.status == "completed")
        total = len(self.todos)
        lines = [f"Todo [{completed}/{total}]"]
        for t in self.todos:
            marker = {"pending": " ", "in_progress": ">", "completed": "x"}[t.status]
            lines.append(f"  [{marker}] #{t.id}: {t.text}")
        return "\n".join(lines)


class SubagentRunner:
    def __init__(self, llm_client, tool_registry, task: str,
                 focus: str = "", max_iterations: int = 20):
        self.task = task
        self.focus = focus
        self.max_iterations = max_iterations
        self.todo_mgr = TodoManager()
        self.compression = SubagentCompression()
        self.messages: list[dict] = []
        self.rounds_since_todo = 0
        self._llm = llm_client
        self._tool_registry = tool_registry

    async def run(self) -> str:
        system_msg = f"你是一个执行特定任务的助手。\n\n任务：{self.task}"
        if self.focus:
            system_msg += f"\n关注点：{self.focus}"
        system_msg += "\n\n你可以使用 todo 工具来规划和跟踪你的工作步骤。"

        self.messages = [AgentMessage.make_system(system_msg)]
        self.messages.append(AgentMessage.make_user(f"请执行任务：{self.task}"))

        tools = self._tool_registry.get_all_descriptions()
        tool_fns = {name: self._tool_registry.get_function(name)
                    for name in [td["function"]["name"] for td in tools]}

        loop = AgentLoop(
            llm_client=self._llm,
            tools=tools,
            tool_functions=tool_fns,
            messages=self.messages,
            compression=self.compression,
        )

        for iteration in range(self.max_iterations):
            self.rounds_since_todo += 1

            if self.rounds_since_todo >= 3:
                reminder = (
                    f"<reminder>Update your todos. You are working on: {self.task}</reminder>"
                )
                self.messages.append(AgentMessage.make_user(reminder))
                self.rounds_since_todo = 0

            result = await loop.run()
            if result.get("content") and not any(
                m.get("tool_calls") for m in loop.messages[-3:]
            ):
                return result["content"]

        last_assistant = ""
        for m in reversed(loop.messages):
            if m.get("role") == "assistant" and m.get("content"):
                last_assistant = m["content"]
                break
        return last_assistant or "Subagent completed but produced no text output."
