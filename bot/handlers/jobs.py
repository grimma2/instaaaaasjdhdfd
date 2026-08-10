from __future__ import annotations

import logging
import re
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import BotConfig
from bot.keyboards import cancel_keyboard, jobs_keyboard, main_keyboard
from bot.states import JobStates
from bot.storage import UserStore
from bot.texts import jobs_list_text

logger = logging.getLogger(__name__)
router = Router(name="jobs")

MAX_CAPTION = 2200


def _is_mp4(message: Message) -> bool:
    if message.video and (message.video.mime_type or "").endswith("mp4"):
        return True
    if message.video and message.video.file_name and message.video.file_name.lower().endswith(".mp4"):
        return True
    if message.document:
        name = (message.document.file_name or "").lower()
        mime = (message.document.mime_type or "").lower()
        return name.endswith(".mp4") or mime in {"video/mp4", "application/mp4"}
    return bool(message.video)


@router.message(Command("jobs"))
@router.message(F.text == "📋 Задания")
async def cmd_jobs(message: Message, state: FSMContext, store: UserStore) -> None:
    await state.clear()
    jobs = store.list_jobs(message.from_user.id)
    await message.answer(
        jobs_list_text(jobs),
        reply_markup=jobs_keyboard(jobs) or main_keyboard(),
    )
    if jobs:
        await message.answer("Меню:", reply_markup=main_keyboard())


@router.message(Command("newjob"))
@router.message(F.text == "➕ Новое задание")
async def cmd_newjob(
    message: Message,
    state: FSMContext,
    store: UserStore,
    config: BotConfig,
) -> None:
    await state.clear()
    profile = store.get(message.from_user.id)
    if profile is None:
        await message.answer("Сначала настройте API: /setup", reply_markup=main_keyboard())
        return

    active = store.count_active_jobs(message.from_user.id)
    if active >= config.max_active_jobs_per_user:
        await message.answer(
            f"Слишком много активных заданий ({active}/{config.max_active_jobs_per_user}).\n"
            "Удалите лишние в /jobs.",
            reply_markup=main_keyboard(),
        )
        return

    await state.set_state(JobStates.waiting_video)
    await message.answer(
        f"Шаг 1/3. Пришлите <b>mp4</b> для задания.\n"
        f"Интервал публикации: каждые <b>{config.job_interval_minutes}</b> мин.\n"
        f"Первая отправка — сразу после создания.",
        reply_markup=cancel_keyboard(),
    )


@router.message(JobStates.waiting_video, F.video | F.document)
async def job_receive_video(
    message: Message,
    bot: Bot,
    state: FSMContext,
    store: UserStore,
    config: BotConfig,
) -> None:
    if not _is_mp4(message):
        await message.answer("Нужен файл mp4.")
        return

    profile = store.get(message.from_user.id)
    if profile is None:
        await state.clear()
        await message.answer("Сначала /setup", reply_markup=main_keyboard())
        return

    tg_file = message.video or message.document
    assert tg_file is not None

    max_bytes = config.max_telegram_file_mb * 1024 * 1024
    if tg_file.file_size and tg_file.file_size > max_bytes:
        await message.answer(
            f"Файл больше лимита Bot API (~{config.max_telegram_file_mb} МБ).",
            reply_markup=cancel_keyboard(),
        )
        return

    jobs_dir = Path(config.jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    temp_name = f"pending_{message.from_user.id}_{message.message_id}.mp4"
    local_path = jobs_dir / temp_name

    status = await message.answer("Сохраняю видео для задания...")
    try:
        await bot.download(tg_file, destination=local_path)
    except Exception as exc:
        logger.exception("job video download failed")
        await status.edit_text(f"❌ Не удалось скачать файл:\n{exc}")
        return

    file_name = (
        getattr(tg_file, "file_name", None)
        or (message.video.file_name if message.video else None)
        or "video.mp4"
    )
    caption_hint = (message.caption or "").strip()

    await state.update_data(
        pending_video_path=str(local_path),
        pending_file_name=file_name,
        pending_caption_hint=caption_hint,
    )
    await state.set_state(JobStates.waiting_limit)
    await status.edit_text("Видео сохранено.")
    await message.answer(
        "Шаг 2/3. Сколько раз публиковать это видео?\n\n"
        "Примеры:\n"
        "• <code>5</code> — остановиться после 5 публикаций\n"
        "• <code>0</code> или <code>inf</code> — без лимита (пока не удалите задание)",
        reply_markup=cancel_keyboard(),
    )


@router.message(JobStates.waiting_video)
async def job_waiting_video_invalid(message: Message) -> None:
    await message.answer("Пришлите mp4-файл или нажмите «❌ Отмена».")


@router.message(JobStates.waiting_limit, F.text)
async def job_receive_limit(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip().lower()
    if text == "❌ отмена":
        return

    if text in {"0", "inf", "infinity", "∞", "безлимит", "unlimited"}:
        upload_limit = None
    elif re.fullmatch(r"\d+", text):
        value = int(text)
        if value < 1:
            await message.answer("Лимит должен быть ≥ 1, либо 0 для безлимита.")
            return
        if value > 10000:
            await message.answer("Слишком большой лимит (макс. 10000).")
            return
        upload_limit = value
    else:
        await message.answer("Введите число, например <code>5</code>, или <code>0</code>.")
        return

    await state.update_data(upload_limit=upload_limit)
    await state.set_state(JobStates.waiting_caption)
    await message.answer(
        "Шаг 3/3. Подпись для рилсов этого задания.\n"
        "Отправьте текст или <code>-</code>:\n"
        "• если у видео уже была подпись — возьму её\n"
        "• иначе подпись по умолчанию из /caption",
        reply_markup=cancel_keyboard(),
    )


@router.message(JobStates.waiting_caption, F.text)
async def job_receive_caption(
    message: Message,
    state: FSMContext,
    store: UserStore,
    config: BotConfig,
) -> None:
    text = (message.text or "").strip()
    if text == "❌ Отмена":
        return

    data = await state.get_data()
    pending_path = data.get("pending_video_path")
    if not pending_path:
        await state.clear()
        await message.answer("Сессия сброшена. Начните /newjob снова.", reply_markup=main_keyboard())
        return

    profile = store.get(message.from_user.id)
    if profile is None:
        await state.clear()
        await message.answer("Сначала /setup", reply_markup=main_keyboard())
        return

    hint = (data.get("pending_caption_hint") or "").strip()
    if text == "-":
        caption = hint or profile.default_caption
    else:
        caption = text
    caption = caption[:MAX_CAPTION]

    upload_limit = data.get("upload_limit")
    file_name = data.get("pending_file_name") or "video.mp4"
    src = Path(pending_path)
    if not src.is_file():
        await state.clear()
        await message.answer("Файл задания пропал. Создайте /newjob заново.", reply_markup=main_keyboard())
        return

    # Create job not-due yet, finalize file path, then arm for immediate run.
    job = store.create_job(
        telegram_id=message.from_user.id,
        video_path=str(src),
        file_name=file_name,
        caption=caption,
        interval_minutes=config.job_interval_minutes,
        upload_limit=upload_limit,
        run_immediately=False,
    )

    final_path = Path(config.jobs_dir) / f"job_{job.id}.mp4"
    try:
        src.replace(final_path)
        store.update_job_video_path(job.id, str(final_path))
        store.arm_job_now(job.id)
    except OSError:
        logger.exception("failed to finalize job video")
        store.delete_job(job.id, message.from_user.id)
        await state.clear()
        await message.answer(
            "Не удалось сохранить файл задания. Попробуйте /newjob снова.",
            reply_markup=main_keyboard(),
        )
        return

    await state.clear()
    limit_label = "∞" if upload_limit is None else str(upload_limit)
    await message.answer(
        f"✅ Задание <b>#{job.id}</b> создано.\n\n"
        f"Файл: <code>{file_name}</code>\n"
        f"Лимит: {limit_label}\n"
        f"Интервал: каждые {config.job_interval_minutes} мин\n"
        f"Первая публикация начнётся в ближайшие секунды.\n\n"
        f"Список: /jobs",
        reply_markup=main_keyboard(),
    )


@router.callback_query(F.data.startswith("job_del:"))
async def job_delete_callback(
    callback: CallbackQuery,
    store: UserStore,
) -> None:
    if callback.from_user is None or callback.data is None:
        return
    try:
        job_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    job = store.delete_job(job_id, callback.from_user.id)
    if job is None:
        await callback.answer("Задание не найдено", show_alert=True)
        return

    try:
        Path(job.video_path).unlink(missing_ok=True)
    except OSError:
        pass

    await callback.answer(f"Задание #{job_id} удалено")
    jobs = store.list_jobs(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(
            jobs_list_text(jobs),
            reply_markup=jobs_keyboard(jobs),
        )
