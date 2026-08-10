from __future__ import annotations

import asyncio
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import load_config
from bot.handlers import common_router, jobs_router, setup_router, upload_router
from bot.middlewares import AccessMiddleware, InjectMiddleware, setup_logging
from bot.scheduler import JobRunner
from bot.storage import UserStore


async def main() -> None:
    setup_logging()
    config = load_config()

    Path(config.data_dir).mkdir(parents=True, exist_ok=True)
    Path(config.temp_dir).mkdir(parents=True, exist_ok=True)
    Path(config.jobs_dir).mkdir(parents=True, exist_ok=True)

    store = UserStore(config.db_path)
    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    runner = JobRunner(bot, store, config)

    inject = InjectMiddleware(store=store, config=config)
    access = AccessMiddleware(config)
    dp.message.middleware(access)
    dp.message.middleware(inject)
    dp.callback_query.middleware(access)
    dp.callback_query.middleware(inject)

    dp.include_router(common_router)
    dp.include_router(setup_router)
    dp.include_router(jobs_router)
    dp.include_router(upload_router)

    async def on_startup() -> None:
        runner.start()

    async def on_shutdown() -> None:
        await runner.stop()

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


def run() -> None:
    asyncio.run(main())


if __name__ == "__main__":
    run()
