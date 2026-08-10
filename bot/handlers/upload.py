from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import BotConfig
from bot.keyboards import main_keyboard
from bot.storage import UserStore
from instagram import InstagramCredentials, InstagramUploadError, upload_reel

logger = logging.getLogger(__name__)
router = Router(name="upload")

MAX_CAPTION_FROM_TELEGRAM = 2200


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


@router.message(F.video | F.document)
async def handle_media(
    message: Message,
    bot: Bot,
    state: FSMContext,
    store: UserStore,
    config: BotConfig,
) -> None:
    current_state = await state.get_state()
    if current_state is not None:
        # JobStates.waiting_video is handled by jobs router (included before this one).
        await message.answer(
            "Сейчас идёт диалог. Завершите его или нажмите «❌ Отмена».",
            reply_markup=main_keyboard(),
        )
        return

    if not _is_mp4(message):
        await message.answer("Нужен файл в формате <b>mp4</b>.", reply_markup=main_keyboard())
        return

    profile = store.get(message.from_user.id)
    if profile is None:
        await message.answer(
            "API ещё не настроен. Сначала /setup.",
            reply_markup=main_keyboard(),
        )
        return

    tg_file = message.video or message.document
    assert tg_file is not None

    max_bytes = config.max_telegram_file_mb * 1024 * 1024
    if tg_file.file_size and tg_file.file_size > max_bytes:
        await message.answer(
            f"Файл слишком большой для скачивания через Bot API "
            f"(лимит ~{config.max_telegram_file_mb} МБ).",
            reply_markup=main_keyboard(),
        )
        return

    caption = (message.caption or "").strip() or profile.default_caption
    if len(caption) > MAX_CAPTION_FROM_TELEGRAM:
        caption = caption[:MAX_CAPTION_FROM_TELEGRAM]

    status = await message.answer("Скачиваю файл из Telegram...")

    temp_dir = Path(config.temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    local_path = temp_dir / f"{message.from_user.id}_{message.message_id}.mp4"

    try:
        await bot.download(tg_file, destination=local_path)
    except Exception as exc:
        logger.exception("telegram download failed")
        await status.edit_text(f"❌ Не удалось скачать файл из Telegram:\n{exc}")
        return

    async def report(text: str, *, html: bool = False) -> None:
        try:
            await status.edit_text(text, parse_mode="HTML" if html else None)
        except Exception:
            pass

    credentials = InstagramCredentials(
        ig_user_id=profile.ig_user_id,
        fb_page_id=profile.fb_page_id,
        access_token=profile.access_token,
        api_version=config.api_version,
    )

    loop = asyncio.get_running_loop()

    def progress(text: str) -> None:
        asyncio.run_coroutine_threadsafe(report(text), loop)

    await report("Файл получен. Начинаю загрузку в Instagram...")

    try:
        media_id = await asyncio.to_thread(
            upload_reel,
            credentials,
            local_path,
            caption,
            on_progress=progress,
        )
    except InstagramUploadError as exc:
        await report(f"❌ Ошибка Instagram API:\n{exc}")
        return
    except Exception as exc:
        logger.exception("upload failed")
        await report(f"❌ Неожиданная ошибка:\n{exc}")
        return
    finally:
        try:
            local_path.unlink(missing_ok=True)
        except OSError:
            pass

    username = f"@{profile.ig_username}" if profile.ig_username else profile.ig_user_id
    await report(
        f"✅ Готово!\n"
        f"Аккаунт: {username}\n"
        f"Media ID: <code>{media_id}</code>",
        html=True,
    )
