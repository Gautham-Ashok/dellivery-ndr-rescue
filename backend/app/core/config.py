from decimal import Decimal
from pathlib import Path

from pydantic import AnyHttpUrl, Field, NonNegativeInt, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8-sig",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: str = "development"
    ops_access_key: SecretStr | None = None
    app_name: str = "Dellivery NDR Rescue"
    app_version: str = "0.1.0"
    pilot_data_dir: Path | None = None
    database_url: SecretStr | None = None
    payload_encryption_key: SecretStr | None = None
    identity_hmac_key: SecretStr | None = None
    credential_retention_hours: int = Field(24, ge=1, le=720)
    polling_enabled: bool = False
    poll_interval_seconds: int = Field(300, ge=30)
    poll_batch_size: int = Field(5, ge=1, le=20)
    recovery_enabled: bool = False
    reminders_enabled: bool = False
    reminder_interval_seconds: int = Field(60, ge=10)
    recovery_interval_seconds: int = Field(60, ge=10)
    recovery_batch_size: int = Field(5, ge=1, le=20)
    openai_api_key: SecretStr | None = None
    openai_enabled: bool = False
    openai_model: str = "gpt-4.1-mini"
    openai_max_daily_cost_usd: Decimal = Field(Decimal("0.50"), ge=0, le=Decimal("0.50"))
    openai_max_total_cost_usd: Decimal = Field(Decimal("3.00"), ge=0, le=3)
    openai_timeout_seconds: float = Field(6, gt=0, le=30)
    openai_max_output_tokens: int = Field(180, ge=16, le=512)
    openai_input_usd_per_million: Decimal = Field(Decimal("0.40"), gt=0, decimal_places=6)
    openai_output_usd_per_million: Decimal = Field(Decimal("1.60"), gt=0, decimal_places=6)
    openai_inr_per_usd: Decimal = Field(Decimal("85"), gt=0)
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: SecretStr | None = None
    payment_link_host: str | None = None
    eval_enabled: bool = False
    frontend_url: AnyHttpUrl = "http://localhost:5173"
    reminder_delay_minutes: NonNegativeInt | None = None
    handoff_delay_minutes: NonNegativeInt | None = None

    @property
    def production(self) -> bool:
        return self.app_env.strip().lower() in ("production", "prod")

    @field_validator("frontend_url")
    @classmethod
    def validate_origin(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if (url.username or url.password or url.path != "/" or url.query is not None
                or url.fragment is not None or "*" in str(url)):
            raise ValueError("FRONTEND_URL must be a single HTTP or HTTPS origin")
        return url
