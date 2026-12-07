from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram Bot
    bot_token: str = ""
    admin_ids: list[int] = [8871109645]
    support_username: str = "@support"
    channel_username: str = ""

    # Fragment / pyfragment
    fragment_seed: str = ""
    fragment_api_key: str = ""
    fragment_cookies: str = ""
    fragment_wallet_version: str = "V5R1"
    fragment_api_provider: str = "tonapi"
    fragment_payment_method: str = "ton"

    # Pricing defaults (can also be overridden dynamically via /admin)
    default_ton_uzs_rate: float = 45000.0
    default_markup_percent: float = 12.0
    default_stars_usd_price: float = 0.015
    default_usd_uzs_rate: float = 12850.0
    default_card_number: str = "8600 0000 0000 0000"
    default_card_holder: str = "ADMIN"
    default_min_topup_uzs: int = 10000
    default_referral_bonus_uzs: int = 2000

    # Database, Excel & logging
    db_path: str = "data/fragment_bot.db"
    excel_path: str = "data/users_stars.xlsx"
    log_level: str = "INFO"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value: Any) -> list[int]:
        if value is None or value == "":
            return [8871109645]
        if isinstance(value, int):
            return [value]
        if isinstance(value, list):
            return [int(v) for v in value]
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("["):
                return [int(v) for v in json.loads(raw)]
            return [int(part.strip()) for part in raw.split(",") if part.strip()]
        raise ValueError(f"Invalid ADMIN_IDS value: {value!r}")

    @property
    def is_fragment_configured(self) -> bool:
        """Return True if all mandatory Fragment credentials look populated."""
        return bool(
            self.fragment_seed.strip()
            and self.fragment_api_key.strip()
            and self.fragment_cookies.strip()
        )

    def ensure_db_dir(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    """Create and return a Settings instance."""
    return Settings()
