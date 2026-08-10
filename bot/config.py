from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _parse_ids(raw: str) -> set[int]:
    values: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        values.add(int(part))
    return values


@dataclass(frozen=True)
class BotConfig:
    bot_token: str
    api_version: str
    data_dir: str
    allowed_user_ids: set[int]
    max_telegram_file_mb: int
    job_interval_minutes: int
    job_poll_seconds: int
    max_active_jobs_per_user: int

    @property
    def db_path(self) -> str:
        return os.path.join(self.data_dir, "bot.db")

    @property
    def temp_dir(self) -> str:
        return os.path.join(self.data_dir, "tmp")

    @property
    def jobs_dir(self) -> str:
        return os.path.join(self.data_dir, "jobs")


def load_config() -> BotConfig:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is required in .env")

    data_dir = os.getenv("DATA_DIR", "./data").strip() or "./data"
    allowed_raw = os.getenv("ALLOWED_TELEGRAM_IDS", "").strip()
    max_mb = int(os.getenv("MAX_TELEGRAM_FILE_MB", "20"))

    return BotConfig(
        bot_token=bot_token,
        api_version=os.getenv("API_VERSION", "v25.0").strip() or "v25.0",
        data_dir=data_dir,
        allowed_user_ids=_parse_ids(allowed_raw) if allowed_raw else set(),
        max_telegram_file_mb=max_mb,
        job_interval_minutes=max(1, int(os.getenv("JOB_INTERVAL_MINUTES", "30"))),
        job_poll_seconds=max(5, int(os.getenv("JOB_POLL_SECONDS", "20"))),
        max_active_jobs_per_user=max(1, int(os.getenv("MAX_ACTIVE_JOBS_PER_USER", "10"))),
    )
