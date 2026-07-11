"""packages.llm — concrete LLM client (OpenAI today, NIM-ready via base_url)."""
from packages.llm.llm_client import LlmClient, LlmConfig

__all__ = ["LlmClient", "LlmConfig"]
