from src.agent.prompts import UNIFIED_SYSTEM_PROMPT


def classify_intent(user_message: str) -> str:
    """Deprecated. LLM now decides intent autonomously. Always returns 'unified'."""
    return "unified"


def get_prompt(mode: str = None) -> str:
    """Return the unified system prompt (mode parameter ignored)."""
    return UNIFIED_SYSTEM_PROMPT
