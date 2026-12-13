"""App settings. Values come from the .env file in the backend folder."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    # Database: PostgreSQL. Set POSTGRES_PASSWORD in .env. With no password set, the app falls back to the
    # SQLite file edugreet.db. Setting DATABASE_URL overrides both (used by the automated tests).
    postgres_password: str = ""
    postgres_user: str = "postgres"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "edugreet"
    database_url: str = ""

    # Security
    jwt_secret: str = "change-me-in-env"
    jwt_expire_minutes: int = 480

    # Gemini. Leave the key empty to run in offline mode (local embeddings, extractive answers).
    gemini_api_key: str = ""
    gemini_api_key_2: str = ""  # backup keys, used the moment the one before hits its limit
    gemini_api_key_3: str = ""
    gemini_api_key_4: str = ""
    gemini_api_key_5: str = ""
    gemini_api_key_6: str = ""
    gemini_api_key_7: str = ""
    gemini_api_key_8: str = ""
    gemini_api_key_9: str = ""
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"  # used when the main model is busy
    gemini_timeout_seconds: int = 30
    gemini_embed_model: str = "gemini-embedding-001"
    answer_validation: bool = True  # second LLM pass that removes unsupported claims

    # Fictional leads, conversations and payments for automated tests only. Keep off for the real database.
    load_demo_data: bool = False

    # Retrieval confidence thresholds (tune during testing)
    confidence_high: float = 0.65
    confidence_low: float = 0.40

    # Mock IQSF / Empirica API (Module 8)
    iqsf_api_url: str = "http://127.0.0.1:8001"
    iqsf_api_key: str = "dev-empirica-key"

    # Frontend origin for CORS
    # WhatsApp Business (Meta Cloud API). Leave empty to keep WhatsApp simulated; fill in when IQSF provides the number.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""  # any secret string, also entered in the Meta webhook settings
    whatsapp_app_secret: str = ""  # used to check that webhook calls really come from Meta
    whatsapp_graph_version: str = "v21.0"

    frontend_origin: str = "http://localhost:5173"

    @property
    def gemini_keys(self) -> list[str]:
        # Free-tier limits are per Google Cloud project: each key should come from its own project.
        keys = [k.strip() for k in (self.gemini_api_key, self.gemini_api_key_2, self.gemini_api_key_3,
                                    self.gemini_api_key_4, self.gemini_api_key_5, self.gemini_api_key_6,
                                    self.gemini_api_key_7, self.gemini_api_key_8, self.gemini_api_key_9)]
        return list(dict.fromkeys(k for k in keys if k))

    def model_post_init(self, _ctx) -> None:
        if self.database_url:
            return
        if self.postgres_password:
            self.database_url = URL.create(
                "postgresql+psycopg", self.postgres_user, self.postgres_password, self.postgres_host,
                self.postgres_port, self.postgres_db).render_as_string(hide_password=False)
        else:
            self.database_url = f"sqlite:///{(BASE_DIR / 'edugreet.db').as_posix()}"


settings = Settings()
