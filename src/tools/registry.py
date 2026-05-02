import inspect
import json
import typing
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

        # Parse :param lines from docstring
        param_docs = {}
        if func.__doc__:
            for line in func.__doc__.split("\n"):
                stripped = line.strip()
                if stripped.startswith(":param"):
                    parts = stripped.split(":", 2)
                    if len(parts) >= 3:
                        param_name = parts[1].replace("param", "").strip()
                        param_doc = parts[2].strip()
                        param_docs[param_name] = param_doc

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue

            param_type, items_type = cls._infer_type(param.annotation)
            prop = {"type": param_type, "description": param_docs.get(param_name, param_name)}
            if items_type:
                prop["items"] = {"type": items_type}
            properties[param_name] = prop

            if param.default is inspect.Parameter.empty:
                required.append(param_name)

        parameters = {"type": "object", "properties": properties}
        if required:
            parameters["required"] = required

        return cls(name=name, description=description, parameters=parameters, func=func)

    @staticmethod
    def _infer_type(annotation) -> tuple[str, str | None]:
        """Return (json_type, items_type) for a Python annotation."""
        if annotation is inspect.Parameter.empty:
            return ("string", None)
        if annotation is int:
            return ("integer", None)
        if annotation is float:
            return ("number", None)
        if annotation is bool:
            return ("boolean", None)
        origin = typing.get_origin(annotation)
        if origin is list:
            args = typing.get_args(annotation)
            if args:
                inner, _ = ToolDef._infer_type(args[0])
                return ("array", inner)
            return ("array", "string")
        if origin is dict:
            return ("object", None)
        return ("string", None)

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
