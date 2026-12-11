from aiogram import Dispatcher

from bot.config import Settings
from bot.handlers.admin import AdminOnlyMiddleware, entry_router as admin_entry_router, router as admin_router
from bot.handlers.marketplace import entry_router as marketplace_entry_router, router as marketplace_router
from bot.handlers.music import (
    entry_router as music_entry_router,
    fallback_router as music_fallback_router,
    router as music_router,
)
from bot.handlers.premium import entry_router as premium_entry_router, router as premium_router
from bot.handlers.stars import entry_router as stars_entry_router, router as stars_router
from bot.handlers.start import entry_router as start_entry_router, router as start_router
from bot.handlers.topup import entry_router as topup_entry_router, router as topup_router


def register_routers(dp: Dispatcher, cfg: Settings) -> None:
    """Attach all feature routers to the Dispatcher (menu/commands before FSM states)."""
    admin_mw = AdminOnlyMiddleware(cfg)
    admin_entry_router.message.middleware(admin_mw)
    admin_router.message.middleware(admin_mw)
    admin_router.callback_query.middleware(admin_mw)

    # Register menu/command entry points first so navigation always escapes active FSM states
    dp.include_router(admin_entry_router)
    dp.include_router(start_entry_router)
    dp.include_router(stars_entry_router)
    dp.include_router(premium_entry_router)
    dp.include_router(marketplace_entry_router)
    dp.include_router(music_entry_router)
    dp.include_router(topup_entry_router)

    dp.include_router(admin_router)
    dp.include_router(start_router)
    dp.include_router(stars_router)
    dp.include_router(premium_router)
    dp.include_router(marketplace_router)
    dp.include_router(music_router)
    dp.include_router(topup_router)
    dp.include_router(music_fallback_router)
