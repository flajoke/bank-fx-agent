from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    from_email: str
    from_name: str
    recipients: list[str]
    send_hour_msk: int
    send_minute_msk: int
    timezone: str
    city_name: str
    city_slug: str
    top_banks_count: int
    request_timeout: int
    log_level: str
    run_on_start: bool


    @staticmethod
    def load() -> "Settings":
        recipients = [x.strip() for x in os.getenv("RECIPIENTS", "").split(",") if x.strip()]
        return Settings(
            smtp_host=os.getenv("SMTP_HOST", ""),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", ""),
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            from_email=os.getenv("FROM_EMAIL", ""),
            from_name=os.getenv("FROM_NAME", "FX Agent"),
            recipients=recipients,
            send_hour_msk=int(os.getenv("SEND_HOUR_MSK", "12")),
            send_minute_msk=int(os.getenv("SEND_MINUTE_MSK", "0")),
            timezone=os.getenv("TIMEZONE", "Europe/Moscow"),
            city_name=os.getenv("CITY_NAME", "Новосибирск"),
            city_slug=os.getenv("CITY_SLUG", "novosibirsk"),
            top_banks_count=int(os.getenv("TOP_BANKS_COUNT", "10")),
            request_timeout=int(os.getenv("REQUEST_TIMEOUT", "25")),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            run_on_start=_get_bool("RUN_ON_START", False),
        )

    def validate(self) -> None:
        missing = []
        for key, value in {
            "SMTP_HOST": self.smtp_host,
            "SMTP_USER": self.smtp_user,
            "SMTP_PASSWORD": self.smtp_password,
            "FROM_EMAIL": self.from_email,
            "RECIPIENTS": ",".join(self.recipients),
        }.items():
            if not value:
                missing.append(key)
        if missing:
            raise ValueError(f"Missing required env vars: {', '.join(missing)}")
