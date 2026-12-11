from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING

from bot.database.repository import Repository


def format_uzs(amount: int | float) -> str:
    """Format an integer UZS amount with space thousands separators."""
    return f"{int(amount):,}".replace(",", " ") + " so'm"


@dataclass(frozen=True)
class PriceQuote:
    cost_ton: Decimal | None
    cost_usd: Decimal | None
    price_uzs: int
    markup_percent: float


class PricingService:
    """Calculates dynamic user prices in UZS from TON/USD costs and admin markup."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    async def get_rates(self) -> tuple[float, float, float, float]:
        """Return (ton_uzs_rate, markup_percent, stars_usd_price, usd_uzs_rate)."""
        s = await self.repo.get_all_settings()
        ton_uzs = float(s.get("ton_uzs_rate", "45000"))
        markup = float(s.get("markup_percent", "12.0"))
        stars_usd = float(s.get("stars_usd_price", "0.015"))
        usd_uzs = float(s.get("usd_uzs_rate", "12850"))
        return ton_uzs, markup, stars_usd, usd_uzs

    @staticmethod
    def _round_uzs(raw_uzs: Decimal) -> int:
        if raw_uzs <= 0:
            return 0
        hundreds = (raw_uzs / Decimal("100")).to_integral_value(rounding=ROUND_CEILING)
        return int(hundreds * Decimal("100"))

    async def quote_from_ton(self, ton_amount: Decimal) -> PriceQuote:
        ton_uzs, markup, _, _ = await self.get_rates()
        base = ton_amount * Decimal(str(ton_uzs))
        factor = Decimal("1") + (Decimal(str(markup)) / Decimal("100"))
        final = self._round_uzs(base * factor)
        return PriceQuote(
            cost_ton=ton_amount,
            cost_usd=None,
            price_uzs=final,
            markup_percent=markup,
        )

    async def quote_stars_fallback(self, stars: int) -> PriceQuote:
        """Fallback estimate when live Fragment pricing is unavailable."""
        _, markup, stars_usd, usd_uzs = await self.get_rates()
        cost_usd = Decimal(str(stars)) * Decimal(str(stars_usd))
        base_uzs = cost_usd * Decimal(str(usd_uzs))
        factor = Decimal("1") + (Decimal(str(markup)) / Decimal("100"))
        final = self._round_uzs(base_uzs * factor)
        return PriceQuote(
            cost_ton=None,
            cost_usd=cost_usd,
            price_uzs=final,
            markup_percent=markup,
        )

    async def quote_premium_fallback(self, months: int) -> PriceQuote:
        """Fallback estimate for Premium 3/6/12 months when offline."""
        approx_usd = {3: Decimal("12"), 6: Decimal("16"), 12: Decimal("29")}.get(months, Decimal("15"))
        _, markup, _, usd_uzs = await self.get_rates()
        base_uzs = approx_usd * Decimal(str(usd_uzs))
        factor = Decimal("1") + (Decimal(str(markup)) / Decimal("100"))
        final = self._round_uzs(base_uzs * factor)
        return PriceQuote(
            cost_ton=None,
            cost_usd=approx_usd,
            price_uzs=final,
            markup_percent=markup,
        )

    async def quote_bot_gift(self, star_count: int) -> PriceQuote:
        """Calculate UZS price for a standard Telegram Bot API gift priced in Stars."""
        _, markup, stars_usd, usd_uzs = await self.get_rates()
        cost_usd = Decimal(str(star_count)) * Decimal(str(stars_usd))
        base_uzs = cost_usd * Decimal(str(usd_uzs))
        factor = Decimal("1") + (Decimal(str(markup)) / Decimal("100"))
        final = self._round_uzs(base_uzs * factor)
        return PriceQuote(
            cost_ton=None,
            cost_usd=cost_usd,
            price_uzs=final,
            markup_percent=markup,
        )
