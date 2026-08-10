from __future__ import annotations

import asyncio
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import BotConfig
from bot.keyboards import cancel_keyboard, main_keyboard
from bot.states import CaptionStates, SetupStates
from bot.storage import UserStore
from bot.texts import status_text
from instagram import InstagramCredentials, InstagramUploadError, verify_credentials

router = Router(name="setup")


@router.message(Command("setup"))
@router.message(F.text == "⚙️ Настроить API")
async def cmd_setup(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SetupStates.ig_user_id)
    await message.answer(
        "Шаг 1/3. Пришлите <b>IG User ID</b>\n"
        "(число вида <code>178414...</code> из Graph API).",
        reply_markup=cancel_keyboard(),
    )


@router.message(SetupStates.ig_user_id, F.text)
async def setup_ig_user_id(message: Message, state: FSMContext) -> None:
    value = (message.text or "").strip()
    if value == "❌ Отмена":
        return
    if not value.isdigit():
        await message.answer("Нужен числовой IG User ID. Попробуйте ещё раз.")
        return
    await state.update_data(ig_user_id=value)
    await state.set_state(SetupStates.fb_page_id)
    await message.answer(
        "Шаг 2/3. Пришлите <b>FB Page ID</b>\n"
        "(числовой id Facebook Page).",
        reply_markup=cancel_keyboard(),
    )


@router.message(SetupStates.fb_page_id, F.text)
async def setup_fb_page_id(message: Message, state: FSMContext) -> None:
    value = (message.text or "").strip()
    if value == "❌ Отмена":
        return
    if not value.isdigit():
        await message.answer("Нужен числовой FB Page ID. Попробуйте ещё раз.")
        return
    await state.update_data(fb_page_id=value)
    await state.set_state(SetupStates.access_token)
    await message.answer(
        "Шаг 3/3. Пришлите <b>Access Token</b>\n"
        "Лучше long-lived token из Graph API Explorer.\n\n"
        "Сообщение с токеном лучше потом удалить из чата.",
        reply_markup=cancel_keyboard(),
    )


@router.message(SetupStates.access_token, F.text)
async def setup_access_token(
    message: Message,
    state: FSMContext,
    store: UserStore,
    config: BotConfig,
) -> None:
    token = (message.text or "").strip()
    if token == "❌ Отмена":
        return
    if len(token) < 20:
        await message.answer("Токен слишком короткий. Пришлите полный Access Token.")
        return

    data = await state.get_data()
    credentials = InstagramCredentials(
        ig_user_id=data["ig_user_id"],
        fb_page_id=data["fb_page_id"],
        access_token=token,
        api_version=config.api_version,
    )

    status_msg = await message.answer("Проверяю доступ к Instagram API...")
    try:
        info = await asyncio.to_thread(verify_credentials, credentials)
    except InstagramUploadError as exc:
        await status_msg.edit_text(f"❌ Проверка не прошла:\n{exc}")
        await message.answer(
            "Исправьте данные и запустите /setup снова.",
            reply_markup=main_keyboard(),
        )
        await state.clear()
        return

    profile = store.upsert(
        message.from_user.id,
        ig_user_id=credentials.ig_user_id,
        fb_page_id=credentials.fb_page_id,
        access_token=credentials.access_token,
        ig_username=str(info.get("ig_username") or ""),
    )
    await state.clear()
    await status_msg.edit_text("✅ Данные сохранены и проверены.")
    await message.answer(status_text(profile), reply_markup=main_keyboard())

    try:
        await message.delete()
    except Exception:
        pass


@router.message(Command("caption"))
@router.message(F.text == "✏️ Подпись")
async def cmd_caption(message: Message, state: FSMContext, store: UserStore) -> None:
    profile = store.get(message.from_user.id)
    if profile is None:
        await message.answer("Сначала настройте API через /setup.", reply_markup=main_keyboard())
        return
    await state.set_state(CaptionStates.waiting)
    current = profile.default_caption or "— пустая —"
    await message.answer(
        f"Текущая подпись:\n{current}\n\n"
        "Пришлите новый текст подписи для следующих рилсов.\n"
        "Отправьте <code>-</code> чтобы очистить.",
        reply_markup=cancel_keyboard(),
    )


@router.message(CaptionStates.waiting, F.text)
async def save_caption(message: Message, state: FSMContext, store: UserStore) -> None:
    text = (message.text or "").strip()
    if text == "❌ Отмена":
        return
    caption = "" if text == "-" else text
    store.set_caption(message.from_user.id, caption)
    await state.clear()
    await message.answer(
        "Подпись сохранена." if caption else "Подпись очищена.",
        reply_markup=main_keyboard(),
    )


@router.message(Command("reset"))
@router.message(F.text == "🗑 Сбросить настройки")
async def cmd_reset(message: Message, state: FSMContext, store: UserStore) -> None:
    await state.clear()
    video_paths = store.list_job_video_paths(message.from_user.id)
    deleted = store.delete(message.from_user.id)
    for path in video_paths:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
    if deleted:
        await message.answer(
            "Настройки API и все задания удалены.",
            reply_markup=main_keyboard(),
        )
    else:
        await message.answer("Сохранённых настроек не было.", reply_markup=main_keyboard())
