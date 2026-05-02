import inspect
import json
from typing import Callable, Awaitable, Optional


class ToolDef:
    def __init__(self, name: str, description: str, parameters: dict,
                 func: Callable[..., Awaitable[dict]]):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.func = func

    @classmethod
    def from_function(cls, func: Callable) -> "ToolDef":
        name = func.__name__
        description = (func.__doc__ or "").strip()
        sig = inspect.signature(func)
        properties = {}
        required = []

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue
            param_type = "string"
            if param.annotation is int:
                param_type = "integer"
            elif param.annotation is float:
                param_type = "number"
            elif param.annotation is bool:
                param_type = "boolean"

            properties[param_name] = {"type": param_type, "description": param_name}
            if param.default is inspect.Parameter.empty:
                required.append(param_name)

        parameters = {"type": "object", "properties": properties}
        if required:
            parameters["required"] = required

        return cls(name=name, description=description, parameters=parameters, func=func)

    def to_openai_tool(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDef] = {}

    def register(self, func: Callable):
        td = ToolDef.from_function(func)
        if td.name in self._tools:
            raise ValueError(f"Tool '{td.name}' already registered")
        self._tools[td.name] = td

    def get_function(self, name: str) -> Optional[Callable[..., Awaitable[dict]]]:
        td = self._tools.get(name)
        return td.func if td else None

    def get_tool_descriptions(self) -> list[dict]:
        return [td.to_openai_tool() for td in self._tools.values()]

    def __len__(self):
        return len(self._tools)
