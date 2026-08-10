from __future__ import annotations

from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.keyboards import main_keyboard
from bot.storage import UserStore
from bot.texts import HELP_TEXT, status_text

router = Router(name="common")


async def _cleanup_pending_job_video(state: FSMContext) -> None:
    data = await state.get_data()
    pending = data.get("pending_video_path")
    if pending:
        try:
            Path(pending).unlink(missing_ok=True)
        except OSError:
            pass


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, store: UserStore) -> None:
    await _cleanup_pending_job_video(state)
    await state.clear()
    profile = store.get(message.from_user.id)
    await message.answer(
        "Привет! Я загружаю mp4 в Instagram Reels через Graph API.\n\n"
        + status_text(profile),
        reply_markup=main_keyboard(),
    )


@router.message(Command("help"))
@router.message(F.text == "❓ Помощь")
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=main_keyboard())


@router.message(Command("status"))
@router.message(F.text == "📊 Статус")
async def cmd_status(message: Message, store: UserStore) -> None:
    profile = store.get(message.from_user.id)
    await message.answer(status_text(profile), reply_markup=main_keyboard())


@router.message(Command("cancel"))
@router.message(F.text == "❌ Отмена")
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await _cleanup_pending_job_video(state)
    await state.clear()
    await message.answer("Отменено.", reply_markup=main_keyboard())
