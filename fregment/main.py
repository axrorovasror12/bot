from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot.config import load_settings
from bot.database import Database, Repository
from bot.handlers import register_routers
from bot.middlewares import UserAccessMiddleware
from bot.services import FragmentService, GiftService, MusicService, PricingService


async def main() -> None:
    cfg = load_settings()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    logger = logging.getLogger("main")

    if not cfg.bot_token:
        logger.error("BOT_TOKEN .env faylida ko'rsatilmagan! .env.example dan nusxa olib to'ldiring.")
        sys.exit(1)

    db = Database(cfg.db_path)
    conn = await db.connect()
    repo = Repository(conn)
    await repo.seed_default_settings(cfg)

    bot = Bot(
        token=cfg.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    fragment = FragmentService(cfg, repo)
    await fragment.start()
    pricing = PricingService(repo)
    gift_service = GiftService(bot)
    music_service = MusicService()

    access_mw = UserAccessMiddleware(repo, cfg)
    dp.message.middleware(access_mw)
    dp.callback_query.middleware(access_mw)

    register_routers(dp, cfg)

    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Bosh menyu"),
            BotCommand(command="admin", description="Admin panel (faqat adminlar uchun)"),
        ]
    )

    logger.info("Bot ishga tushmoqda...")
    try:
        await dp.start_polling(
            bot,
            cfg=cfg,
            repo=repo,
            fragment=fragment,
            pricing=pricing,
            gift_service=gift_service,
            music_service=music_service,
        )
    finally:
        await fragment.close()
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
