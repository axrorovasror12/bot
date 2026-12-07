from aiogram import Dispatcher

from bot.config import Settings
from bot.handlers.admin import AdminOnlyMiddleware, router as admin_router
from bot.handlers.marketplace import router as marketplace_router
from bot.handlers.premium import router as premium_router
from bot.handlers.stars import router as stars_router
from bot.handlers.start import router as start_router
from bot.handlers.topup import router as topup_router


def register_routers(dp: Dispatcher, cfg: Settings) -> None:
    """Attach all feature routers to the Dispatcher."""
    admin_router.message.middleware(AdminOnlyMiddleware(cfg))
    admin_router.callback_query.middleware(AdminOnlyMiddleware(cfg))

    dp.include_router(admin_router)
    dp.include_router(start_router)
    dp.include_router(stars_router)
    dp.include_router(premium_router)
    dp.include_router(marketplace_router)
    dp.include_router(topup_router)
