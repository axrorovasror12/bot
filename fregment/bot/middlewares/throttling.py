from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot.config import Settings
from bot.database.repository import Repository


class UserAccessMiddleware(BaseMiddleware):
    """Rate-limits requests, enforces ban checks, and refreshes user profile metadata."""

    def __init__(self, repo: Repository, cfg: Settings, cooldown_sec: float = 0.45) -> None:
        self.repo = repo
        self.cfg = cfg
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
        if db_user and db_user.get("is_banned"):
            if isinstance(event, Message):
                await event.answer("🚫 Sizning hisobingiz bloklangan. Admin bilan bog'laning.")
            elif isinstance(event, CallbackQuery):
                await event.answer("🚫 Hisobingiz bloklangan.", show_alert=True)
            return None

        return await handler(event, data)
