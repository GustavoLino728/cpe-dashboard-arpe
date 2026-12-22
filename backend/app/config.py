from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_debug: bool = False
    google_sheet_url: str | None = None
    google_credentials: str | None = None
    google_api_key: str | None = None

    # Database
    database_url: str
    database_pool_size: int = 10
    database_max_overflow: int = 20
    postgres_user: str
    postgres_password: str
    postgres_db: str

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    # Auth — JWT
    secret_key: str = "troque-esta-chave-em-producao-com-openssl-rand-hex-32"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24h (1 dia)

    # Auth — Cookie
    cookie_name: str = "access_token"
    cookie_secure: bool = False   # True em produção (HTTPS)
    cookie_httponly: bool = True
    cookie_samesite: str = "lax"

    # Email — Brevo HTTP API (recomendado no Render Free, porta 443) + fallback SMTP
    deadline_alerts_enabled: bool = False  # Alertas 30/60/90d suspensos temporariamente
    brevo_api_key: str | None = None
    email_sender_name: str = "CPE - ARPE"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "notificacoes@suaempresa.com.br"
    smtp_tls: bool = True

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL deve usar o driver postgresql+asyncpg://")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()