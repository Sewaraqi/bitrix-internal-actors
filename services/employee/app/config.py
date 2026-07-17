"""Employee service configuration.

LLM = OpenAI for now. Leave `openai_base_url` unset to use OpenAI's default
endpoint; set it to a NIM URL later to switch to NVIDIA with no code change.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PERSONAS_DIR = Path(__file__).resolve().parent.parent / "personas"


class Settings(BaseSettings):
    # --- LLM ---
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"       # dev default; gpt-4o for real runs
    openai_base_url: str | None = None      # None -> OpenAI; NIM URL -> NVIDIA (later)
    llm_temperature: float = 0.1

    # --- BitriX systems the employee acts through ---
    # Internal Messaging System (v2): reached over REST, identity = Bearer <employee_id>.
    internal_messaging_url: str = "http://localhost:8085"
    mail_url: str = "http://localhost:8082"        # provisional (Team 3)
    portal_url: str = "http://localhost:8083"      # provisional (Team 3)

    # --- Activation ---
    # The worker embeds the coordinator, which polls the messaging firehose as this
    # identity (must be registered with a `system`/`coordinator` role → chat:system).
    coordinator_id: str = "COORD-1"
    poll_interval: float = 2.0                     # seconds between activation polls

    # --- Personas ---
    profiles_dir: str = str(_PERSONAS_DIR)

    model_config = SettingsConfigDict(env_file=".env", env_prefix="EMPLOYEE_", extra="ignore")
