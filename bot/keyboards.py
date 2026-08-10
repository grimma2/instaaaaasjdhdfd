from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from bot.storage import ScheduleJob


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⚙️ Настроить API"), KeyboardButton(text="📊 Статус")],
            [KeyboardButton(text="👤 Username"), KeyboardButton(text="🔑 Access Token")],
            [KeyboardButton(text="📋 Задания"), KeyboardButton(text="➕ Новое задание")],
            [KeyboardButton(text="✏️ Подпись"), KeyboardButton(text="❓ Помощь")],
            [KeyboardButton(text="🗑 Сбросить настройки")],
        ],
        resize_keyboard=True,
    )


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True,
    )


def remove_keyboard() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


def jobs_keyboard(jobs: list[ScheduleJob]) -> InlineKeyboardMarkup | None:
    if not jobs:
        return None
    rows: list[list[InlineKeyboardButton]] = []
    for job in jobs[:20]:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Удалить #{job.id}",
                    callback_data=f"job_del:{job.id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
