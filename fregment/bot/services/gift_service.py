from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AvailableGiftDTO:
    gift_id: str
    star_count: int
    upgrade_star_count: int | None
    total_count: int | None
    remaining_count: int | None
    emoji: str


class GiftService:
    """Handles standard Telegram Gifts via Telegram Bot API (`get_available_gifts` / `send_gift`)."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def list_available_gifts(self) -> list[AvailableGiftDTO]:
        try:
            result = await self.bot.get_available_gifts()
        except Exception:
            logger.exception("Failed to fetch Bot API available gifts")
            return []

        items: list[AvailableGiftDTO] = []
        for g in result.gifts:
            emoji = getattr(g.sticker, "emoji", None) or "🎁"
            items.append(
                AvailableGiftDTO(
                    gift_id=g.id,
                    star_count=int(g.star_count),
                    upgrade_star_count=int(g.upgrade_star_count) if g.upgrade_star_count else None,
                    total_count=int(g.total_count) if g.total_count else None,
                    remaining_count=int(g.remaining_count) if g.remaining_count else None,
                    emoji=emoji,
                )
            )
        items.sort(key=lambda x: x.star_count)
        return items

    async def send_gift(
        self,
        *,
        gift_id: str,
        user_id: int,
        text: str | None = None,
    ) -> tuple[bool, str]:
        try:
            ok = await self.bot.send_gift(
                gift_id=gift_id,
                user_id=user_id,
                text=text,
            )
            if ok:
                return True, "Sovg'a muvaffaqiyatli yuborildi!"
            return False, "Telegram sovg'ani yuborishni tasdiqlamadi."
        except TelegramBadRequest as exc:
            msg = str(exc)
            if "BALANCE_TOO_LOW" in msg or "STARS" in msg.upper():
                return False, "Botning Telegram Stars balansida mablag' yetarli emas. Admin bilan bog'laning."
            return False, f"Sovg'a yuborishda xatolik: {msg}"
        except Exception as exc:
            logger.exception("Unexpected error in send_gift")
            return False, f"Kutilmagan xatolik: {exc}"
