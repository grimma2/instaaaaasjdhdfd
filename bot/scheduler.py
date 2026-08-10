from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiogram import Bot

from bot.config import BotConfig
from bot.storage import ScheduleJob, UserStore
from instagram import InstagramCredentials, InstagramUploadError, upload_reel

logger = logging.getLogger(__name__)


class JobRunner:
    def __init__(self, bot: Bot, store: UserStore, config: BotConfig) -> None:
        self.bot = bot
        self.store = store
        self.config = config
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stopping.clear()
        self._task = asyncio.create_task(self._loop(), name="job-runner")
        logger.info(
            "JobRunner started (interval=%sm, poll=%ss)",
            self.config.job_interval_minutes,
            self.config.job_poll_seconds,
        )

    async def stop(self) -> None:
        self._stopping.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("JobRunner stopped")

    async def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                await self._tick()
            except Exception:
                logger.exception("JobRunner tick failed")
            try:
                await asyncio.wait_for(
                    self._stopping.wait(),
                    timeout=self.config.job_poll_seconds,
                )
            except asyncio.TimeoutError:
                continue

    async def _tick(self) -> None:
        due_jobs = self.store.list_due_jobs()
        for job in due_jobs:
            await self._process_job(job.id)

    async def _process_job(self, job_id: int) -> None:
        claimed = self.store.claim_job(job_id)
        if claimed is None:
            return

        profile = self.store.get(claimed.telegram_id)
        if profile is None:
            self.store.mark_job_failure(
                job_id,
                "API-профиль удалён. Настройте /setup заново.",
                interval_minutes=self.config.job_interval_minutes,
                retry=False,
            )
            await self._notify(
                claimed.telegram_id,
                f"❌ Задание #{job_id} остановлено: нет настроек API (/setup).",
            )
            self._cleanup_video(claimed)
            return

        video_path = Path(claimed.video_path)
        if not video_path.is_file():
            self.store.mark_job_failure(
                job_id,
                "Файл видео задания не найден на диске.",
                interval_minutes=self.config.job_interval_minutes,
                retry=False,
            )
            await self._notify(
                claimed.telegram_id,
                f"❌ Задание #{job_id} остановлено: файл видео потерян.",
            )
            return

        credentials = InstagramCredentials(
            ig_user_id=profile.ig_user_id,
            fb_page_id=profile.fb_page_id,
            access_token=profile.access_token,
            api_version=self.config.api_version,
        )

        await self._notify(
            claimed.telegram_id,
            f"⏱ Задание #{job_id}: загружаю в Instagram "
            f"({claimed.uploads_done + 1}/{claimed.limit_label})...",
        )

        try:
            media_id = await asyncio.to_thread(
                upload_reel,
                credentials,
                video_path,
                claimed.caption,
            )
        except InstagramUploadError as exc:
            updated = self.store.mark_job_failure(
                job_id,
                str(exc),
                interval_minutes=self.config.job_interval_minutes,
                retry=True,
            )
            await self._notify(
                claimed.telegram_id,
                f"⚠️ Задание #{job_id}: ошибка API.\n"
                f"{exc}\n"
                f"Повтор через {self.config.job_interval_minutes} мин."
                + (f"\nПрогресс: {updated.progress_label}" if updated else ""),
            )
            return
        except Exception as exc:
            logger.exception("job %s unexpected error", job_id)
            self.store.mark_job_failure(
                job_id,
                str(exc),
                interval_minutes=self.config.job_interval_minutes,
                retry=True,
            )
            await self._notify(
                claimed.telegram_id,
                f"⚠️ Задание #{job_id}: неожиданная ошибка.\n{exc}\n"
                f"Повтор через {self.config.job_interval_minutes} мин.",
            )
            return

        updated = self.store.mark_job_success(
            job_id,
            media_id=media_id,
            interval_minutes=self.config.job_interval_minutes,
        )
        if updated is None:
            return

        if updated.status == "completed":
            await self._notify(
                claimed.telegram_id,
                f"✅ Задание #{job_id} завершено.\n"
                f"Отправлено: {updated.progress_label}\n"
                f"Последний media id: <code>{media_id}</code>",
            )
            self._cleanup_video(updated)
        else:
            await self._notify(
                claimed.telegram_id,
                f"✅ Задание #{job_id}: опубликовано.\n"
                f"Прогресс: {updated.progress_label}\n"
                f"Media id: <code>{media_id}</code>\n"
                f"Следующий запуск через {self.config.job_interval_minutes} мин.",
            )

    async def _notify(self, telegram_id: int, text: str) -> None:
        try:
            await self.bot.send_message(telegram_id, text)
        except Exception:
            logger.exception("failed to notify user %s", telegram_id)

    @staticmethod
    def _cleanup_video(job: ScheduleJob) -> None:
        try:
            Path(job.video_path).unlink(missing_ok=True)
        except OSError:
            logger.warning("failed to delete job video %s", job.video_path)
