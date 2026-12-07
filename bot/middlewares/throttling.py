from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot.config import Settings
from bot.database.repository import Repository

if TYPE_CHECKING:
    from bot.services.excel_service import ExcelService


class UserAccessMiddleware(BaseMiddleware):
    """Rate-limits requests, enforces ban checks, and keeps SQLite/Excel user records in sync."""

    def __init__(
        self,
        repo: Repository,
        cfg: Settings,
        excel: ExcelService | None = None,
        cooldown_sec: float = 0.45,
    ) -> None:
        self.repo = repo
        self.cfg = cfg
        self.excel = excel
        self.cooldown_sec = cooldown_sec
        self._last_seen: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)

        uid = int(user.id)
        now = time.monotonic()
        last = self._last_seen.get(uid, 0.0)
        if uid not in self.cfg.admin_ids and (now - last) < self.cooldown_sec:
            if isinstance(event, CallbackQuery):
                await event.answer("⏳ Biroz shoshilmang...", show_alert=False)
            return None
        self._last_seen[uid] = now

        db_user = await self.repo.get_user(uid)
        is_start_cmd = isinstance(event, Message) and (event.text or "").startswith("/start")
        if db_user is None and not is_start_cmd:
            db_user, _ = await self.repo.ensure_user(
                tg_id=uid,
                username=user.username,
                full_name=user.full_name,
            )
            if self.excel is not None:
                await self.excel.sync()
        elif db_user is not None and (
            db_user.get("username") != user.username or db_user.get("full_name") != user.full_name
        ):
            await self.repo.ensure_user(
                tg_id=uid,
                username=user.username,
                full_name=user.full_name,
            )
            if self.excel is not None:
                await self.excel.sync()

        if db_user and db_user.get("is_banned"):
            if isinstance(event, Message):
                await event.answer("🚫 Sizning hisobingiz bloklangan. Admin bilan bog'laning.")
            elif isinstance(event, CallbackQuery):
                await event.answer("🚫 Hisobingiz bloklangan.", show_alert=True)
            return None

        return await handler(event, data)
