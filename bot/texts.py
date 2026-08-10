from __future__ import annotations

from datetime import datetime, timezone

from bot.storage import ScheduleJob, from_iso


HELP_TEXT = """
🎬 <b>Instagram Reels Uploader Bot</b>

Пришлите <b>mp4</b> — сразу загружу в Instagram Reels.
Или создайте <b>задание</b>: то же видео будет публиковаться каждые 30 минут, пока не кончится лимит.

<b>Команды</b>
/start — меню
/setup — IG User ID, FB Page ID, username, Access Token
/username — изменить Instagram username
/token — обновить Access Token
/status — настройки API
/jobs — список заданий
/newjob — создать задание (видео + лимит)
/caption — подпись по умолчанию
/reset — удалить API-данные и задания
/cancel — отмена диалога
/help — справка

<b>Задания</b>
1. /newjob
2. Пришлите mp4
3. Укажите лимит отправок (например <code>5</code>) или <code>0</code> = без лимита
4. Подпись (или <code>-</code> = подпись по умолчанию)
5. Первая публикация сразу, дальше каждые 30 минут

Удалить задание можно кнопкой в /jobs.

<b>Ограничения</b>
Telegram Bot API ~20 МБ на файл.
Instagram API: порядка 50 постов / 24 часа на аккаунт.
""".strip()


def mask_token(token: str) -> str:
    if len(token) <= 12:
        return "*" * len(token)
    return f"{token[:6]}…{token[-4:]}"


def status_text(profile) -> str:
    if profile is None:
        return (
            "❌ API ещё не настроен.\n"
            "Нажмите «⚙️ Настроить API» или отправьте /setup."
        )
    username = f"@{profile.ig_username}" if profile.ig_username else "—"
    caption = profile.default_caption or "— (пустая)"
    return (
        "✅ <b>Настройки сохранены</b>\n\n"
        f"IG username: {username}\n"
        f"IG User ID: <code>{profile.ig_user_id}</code>\n"
        f"FB Page ID: <code>{profile.fb_page_id or '—'}</code>\n"
        f"Access Token: <code>{mask_token(profile.access_token)}</code>\n"
        f"Подпись по умолчанию: {caption}\n\n"
        "mp4 — сразу в Reels, либо «➕ Новое задание» для расписания."
    )


def _fmt_next_run(job: ScheduleJob) -> str:
    if job.status == "completed":
        return "завершено"
    if job.status == "failed":
        return "остановлено"
    if job.status == "running":
        return "выполняется сейчас"
    dt = from_iso(job.next_run_at)
    if dt is None:
        return "—"
    now = datetime.now(timezone.utc)
    seconds = int((dt - now).total_seconds())
    if seconds <= 0:
        return "скоро"
    minutes = seconds // 60
    if minutes < 60:
        return f"через {minutes} мин"
    hours, minutes = divmod(minutes, 60)
    return f"через {hours} ч {minutes} мин"


def job_line(job: ScheduleJob) -> str:
    status_map = {
        "active": "🟢 active",
        "running": "🔵 running",
        "completed": "✅ completed",
        "failed": "🔴 failed",
    }
    status = status_map.get(job.status, job.status)
    name = job.file_name or "video.mp4"
    err = f"\n   ошибка: {job.last_error[:120]}" if job.last_error else ""
    return (
        f"<b>#{job.id}</b> {status} | {job.progress_label} | {_fmt_next_run(job)}\n"
        f"   файл: <code>{name}</code>{err}"
    )


def jobs_list_text(jobs: list[ScheduleJob]) -> str:
    if not jobs:
        return (
            "Заданий нет.\n"
            "Создайте через «➕ Новое задание» или /newjob."
        )
    lines = ["📋 <b>Ваши задания</b>\n"]
    lines.extend(job_line(job) for job in jobs)
    lines.append("\nУдалить — кнопкой ниже.")
    return "\n".join(lines)
