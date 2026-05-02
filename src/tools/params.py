import json
from typing import Any


def validate_params(params: dict, schema: dict) -> tuple[bool, str]:
    """Validate tool parameters against schema. Returns (is_valid, error_message)."""
    required = schema.get("required", [])
    for key in required:
        if key not in params:
            return False, f"缺少必要参数: {key}"

    prop_schema = schema.get("properties", {})
    for key, value in params.items():
        if key in prop_schema:
            expected_type = prop_schema[key].get("type", "string")
            if expected_type == "integer" and not isinstance(value, int):
                return False, f"参数 {key} 应为整数，实际为 {type(value).__name__}"

    return True, ""


def safe_json_loads(text: str) -> tuple[dict, str]:
    """Parse JSON with error handling."""
    try:
        return json.loads(text), ""
    except json.JSONDecodeError as e:
        return {}, f"JSON 解析错误: {e}"
