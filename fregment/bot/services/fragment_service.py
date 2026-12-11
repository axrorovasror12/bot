from __future__ import annotations

import logging
from contextvars import ContextVar
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from curl_cffi.requests import AsyncSession
from pyfragment import (
    AlreadySubscribedError,
    AboveMaximumError,
    BelowMinimumError,
    ChainError,
    CookieError,
    FragmentAPIError,
    FragmentClient,
    FragmentError,
    InvalidPackageError,
    InvoiceExpiredError,
    PaymentMethod,
    SessionExpiredError,
    TransferIntent,
    UserNotFoundError,
    VerificationError,
)
from pyfragment.domains.marketplace.models import GiftsResult, NumbersResult, UsernamesResult
from pyfragment.domains.marketplace.parser import parse_auction_rows, parse_gift_items
from pyfragment.domains.purchases.models import PremiumPackage, PremiumResult, StarsPackage, StarsResult
from pyfragment.domains.recipients import Recipient
from pyfragment.domains.wallet.models import WalletInfo
from pyfragment.enums import AuctionFilter, AuctionSort

from bot.config import Settings
from bot.database.repository import Repository

logger = logging.getLogger(__name__)

_current_order_id: ContextVar[int | None] = ContextVar("current_order_id", default=None)


class FragmentResultError(Exception):
    """Domain-level translated Fragment error for bot handlers."""

    def __init__(self, user_message: str, *, should_refund: bool = True, technical: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.should_refund = should_refund
        self.technical = technical


class FragmentService:
    """Manages pyfragment FragmentClient + public Fragment live marketplace access."""

    def __init__(self, cfg: Settings, repo: Repository) -> None:
        self.cfg = cfg
        self.repo = repo
        self._client: FragmentClient | None = None
        self._public_session: AsyncSession[Any] | None = None
        self._init_error: str | None = None
        self._active_payment_method: str = cfg.fragment_payment_method

    @property
    def is_ready(self) -> bool:
        """True when authenticated FragmentClient (seed + api_key + cookies) is active."""
        return self._client is not None

    @property
    def init_error(self) -> str | None:
        return self._init_error

    @property
    def payment_method(self) -> PaymentMethod:
        raw = self._active_payment_method.strip().lower()
        if raw in ("usdt_ton", "usdt", "usdt_gram"):
            return PaymentMethod.USDT_GRAM
        return PaymentMethod.GRAM

    def _get_public_session(self) -> AsyncSession[Any]:
        if self._public_session is None:
            self._public_session = AsyncSession(impersonate="chrome", timeout=20.0)
        return self._public_session

    async def _resolve_credentials(self) -> dict[str, str]:
        """Resolve Fragment credentials from .env first, falling back to SQLite settings."""
        db_settings = await self.repo.get_all_settings()
        return {
            "seed": (self.cfg.fragment_seed or db_settings.get("fragment_seed", "")).strip(),
            "api_key": (self.cfg.fragment_api_key or db_settings.get("fragment_api_key", "")).strip(),
            "cookies": (self.cfg.fragment_cookies or db_settings.get("fragment_cookies", "")).strip(),
            "wallet_version": (
                db_settings.get("fragment_wallet_version") or self.cfg.fragment_wallet_version or "V5R1"
            ).strip(),
            "api_provider": (
                db_settings.get("fragment_api_provider") or self.cfg.fragment_api_provider or "tonapi"
            ).strip(),
            "payment_method": (
                db_settings.get("fragment_payment_method") or self.cfg.fragment_payment_method or "ton"
            ).strip(),
        }

    async def start(self) -> None:
        """Initialize or reinitialize FragmentClient from .env or DB credentials."""
        await self._close_client_only()
        creds = await self._resolve_credentials()
        self._active_payment_method = creds["payment_method"]

        if not (creds["seed"] and creds["api_key"] and creds["cookies"]):
            self._init_error = (
                "Fragment to'liq ulanmagan: FRAGMENT_SEED, FRAGMENT_API_KEY va FRAGMENT_COOKIES "
                "kiritilishi kerak (.env yoki /admin -> Fragment ulash orqali)."
            )
            logger.warning(self._init_error)
            return

        try:
            self._client = FragmentClient(
                seed=creds["seed"],
                api_key=creds["api_key"],
                cookies=creds["cookies"],
                wallet_version=creds["wallet_version"],
                api_provider=creds["api_provider"],
                on_transfer_prepared=self._on_transfer_prepared,
            )
            self._init_error = None
            logger.info("FragmentClient muvaffaqiyatli ulandi (%s / %s).", creds["wallet_version"], creds["api_provider"])
        except (FragmentError, Exception) as exc:
            self._client = None
            self._init_error = f"FragmentClient ulanish xatosi: {exc}"
            logger.exception("FragmentClient init failed")

    async def reload(self) -> tuple[bool, str]:
        """Reload credentials and reconnect FragmentClient at runtime."""
        await self.start()
        if self._client is None:
            return False, self._init_error or "Ulanib bo'lmadi."
        try:
            wallet = await self._client.get_wallet()
            return True, f"Ulandi! Hamyon: {wallet.address} | {wallet.gram_balance} TON"
        except Exception as exc:
            translated = self._translate_error(exc)
            return False, f"Client yaratildi, lekin tekshiruvda xato: {translated.technical}"

    async def _close_client_only(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def close(self) -> None:
        await self._close_client_only()
        if self._public_session is not None:
            await self._public_session.close()
            self._public_session = None

    async def _on_transfer_prepared(self, intent: TransferIntent) -> None:
        """Persist signed transaction details before broadcasting for crash recovery."""
        order_id = _current_order_id.get()
        try:
            await self.repo.save_transfer_intent(
                order_id=order_id,
                msg_hash=intent.msg_hash,
                req_id=intent.req_id,
                destination=intent.destination,
                amount_nano=intent.amount_nano,
                payment_method=str(intent.payment_method),
                comment=intent.comment,
            )
        except Exception:
            logger.exception("Failed to persist TransferIntent msg_hash=%s", intent.msg_hash)

    def _require_client(self) -> FragmentClient:
        if self._client is None:
            raise FragmentResultError(
                "Hozircha Fragment avtomatik hamyoni ulanmagan. Admin /admin -> Fragment ulash orqali ulashi kerak.",
                should_refund=True,
                technical=self._init_error or "Client not initialized",
            )
        return self._client

    @staticmethod
    def _translate_error(exc: Exception) -> FragmentResultError:
        if isinstance(exc, UserNotFoundError):
            return FragmentResultError(
                "Kiritilgan Telegram @username topilmadi. Iltimos, username to'g'riligini tekshiring.",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, AlreadySubscribedError):
            return FragmentResultError(
                "Ushbu foydalanuvchida Telegram Premium allaqachon faol!",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, (BelowMinimumError, AboveMaximumError, InvalidPackageError)):
            return FragmentResultError(
                f"Miqdor Fragment cheklovlariga mos emas: {exc}",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, (SessionExpiredError, CookieError)):
            return FragmentResultError(
                "Fragment sessiyasi eskirgan. Admin cookie'larni yangilashi kerak. Pulingiz qaytarildi.",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, VerificationError):
            return FragmentResultError(
                "Fragment hisobida tasdiqlash (KYC/Wallet) talab qilinmoqda. Pulingiz qaytarildi.",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, InvoiceExpiredError):
            return FragmentResultError(
                "To'lov hisob-fakturasi muddati tugadi (hech narsa yechilmadi). Qaytadan urinib ko'ring.",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, ChainError):
            return FragmentResultError(
                "TON hamyonida balans yetarli emas yoki tarmoqda vaqtincha xatolik yuz berdi. Pulingiz qaytarildi.",
                should_refund=True,
                technical=str(exc),
            )
        if isinstance(exc, FragmentAPIError):
            return FragmentResultError(
                f"Fragment API xatoligi: {exc}. Pulingiz qaytarildi.",
                should_refund=True,
                technical=str(exc),
            )
        return FragmentResultError(
            "Kutilmagan texnik xatolik yuz berdi. Pulingiz qaytarildi.",
            should_refund=True,
            technical=repr(exc),
        )

    # ------------------------------------------------------------------
    # Wallet & Packages
    # ------------------------------------------------------------------
    async def get_wallet(self) -> WalletInfo:
        client = self._require_client()
        try:
            return await client.get_wallet()
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def get_stars_packages(self) -> list[StarsPackage]:
        client = self._require_client()
        try:
            return await client.get_stars_packages()
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def get_stars_price(self, amount: int) -> Decimal:
        client = self._require_client()
        try:
            return await client.get_stars_price(amount)
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def get_premium_packages(self) -> list[PremiumPackage]:
        client = self._require_client()
        try:
            return await client.get_premium_packages()
        except Exception as exc:
            raise self._translate_error(exc) from exc

    # ------------------------------------------------------------------
    # Recipient Checks & Purchases
    # ------------------------------------------------------------------
    async def check_stars_recipient(self, username: str) -> Recipient:
        client = self._require_client()
        try:
            return await client.check_stars_recipient(username)
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def check_premium_recipient(self, username: str, months: int) -> Recipient:
        client = self._require_client()
        try:
            return await client.check_premium_recipient(username, months=months)
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def purchase_stars(
        self,
        *,
        order_id: int,
        username: str,
        amount: int,
        show_sender: bool = False,
    ) -> StarsResult:
        client = self._require_client()
        token = _current_order_id.set(order_id)
        try:
            return await client.purchase_stars(
                username=username,
                amount=amount,
                show_sender=show_sender,
                payment_method=self.payment_method,
            )
        except Exception as exc:
            raise self._translate_error(exc) from exc
        finally:
            _current_order_id.reset(token)

    async def purchase_premium(
        self,
        *,
        order_id: int,
        username: str,
        months: int,
        show_sender: bool = False,
    ) -> PremiumResult:
        client = self._require_client()
        token = _current_order_id.set(order_id)
        try:
            return await client.purchase_premium(
                username=username,
                months=months,
                show_sender=show_sender,
                payment_method=self.payment_method,
            )
        except Exception as exc:
            raise self._translate_error(exc) from exc
        finally:
            _current_order_id.reset(token)

    # ------------------------------------------------------------------
    # Marketplace Search (Uses authenticated client if ready, else live public Fragment.com)
    # ------------------------------------------------------------------
    async def _public_fetch(self, path: str, query: str, sort: str, listing_filter: str) -> str:
        params: dict[str, str] = {}
        if query:
            params["query"] = query
        if sort:
            params["sort"] = str(sort)
        if listing_filter:
            params["filter"] = str(listing_filter)
        qs = f"?{urlencode(params)}" if params else ""
        url = f"https://fragment.com{path}{qs}"
        session = self._get_public_session()
        resp = await session.get(url)
        if resp.status_code != 200:
            raise FragmentResultError(
                f"Fragment.com saytidan ma'lumot olib bo'lmadi (HTTP {resp.status_code}).",
                should_refund=False,
                technical=f"GET {url} -> {resp.status_code}",
            )
        return resp.text

    async def search_usernames(
        self,
        query: str = "",
        sort: AuctionSort | str = AuctionSort.PRICE_ASC,
        listing_filter: AuctionFilter | str = AuctionFilter.SALE,
        offset_id: str | None = None,
    ) -> UsernamesResult:
        if self._client is not None:
            try:
                return await self._client.search_usernames(
                    query=query,
                    sort=sort,
                    filter=listing_filter,
                    offset_id=offset_id,
                )
            except Exception as exc:
                logger.warning("Authenticated search_usernames failed, falling back to public: %s", exc)
        try:
            html = await self._public_fetch("/", query, str(sort), str(listing_filter))
            items, next_offset = parse_auction_rows(html)
            return UsernamesResult(items=items, next_offset_id=next_offset)
        except FragmentResultError:
            raise
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def search_numbers(
        self,
        query: str = "",
        sort: AuctionSort | str = AuctionSort.PRICE_ASC,
        listing_filter: AuctionFilter | str = AuctionFilter.SALE,
        offset_id: str | None = None,
    ) -> NumbersResult:
        if self._client is not None:
            try:
                return await self._client.search_numbers(
                    query=query,
                    sort=sort,
                    filter=listing_filter,
                    offset_id=offset_id,
                )
            except Exception as exc:
                logger.warning("Authenticated search_numbers failed, falling back to public: %s", exc)
        try:
            html = await self._public_fetch("/numbers", query, str(sort), str(listing_filter))
            items, next_offset = parse_auction_rows(html)
            return NumbersResult(items=items, next_offset_id=next_offset)
        except FragmentResultError:
            raise
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def search_gifts(
        self,
        query: str = "",
        sort: AuctionSort | str = AuctionSort.PRICE_ASC,
        listing_filter: AuctionFilter | str = AuctionFilter.SALE,
        offset: int | None = None,
    ) -> GiftsResult:
        if self._client is not None:
            try:
                return await self._client.search_gifts(
                    query=query,
                    sort=sort,
                    filter=listing_filter,
                    offset=offset,
                )
            except Exception as exc:
                logger.warning("Authenticated search_gifts failed, falling back to public: %s", exc)
        try:
            html = await self._public_fetch("/gifts", query, str(sort), str(listing_filter))
            items, next_offset = parse_gift_items(html)
            return GiftsResult(items=items, next_offset=next_offset)
        except FragmentResultError:
            raise
        except Exception as exc:
            raise self._translate_error(exc) from exc

    # ------------------------------------------------------------------
    # History & Owned Assets
    # ------------------------------------------------------------------
    async def get_recent_fragment_history(self) -> dict[str, list[Any]]:
        client = self._require_client()
        try:
            stars = await client.get_stars_history(newest_first=True)
            premium = await client.get_premium_history(newest_first=True)
            return {"stars": stars[:10], "premium": premium[:10]}
        except Exception as exc:
            raise self._translate_error(exc) from exc

    async def get_owned_summary(self) -> dict[str, list[Any]]:
        client = self._require_client()
        try:
            usernames = await client.get_my_usernames()
            numbers = await client.get_my_numbers()
            gifts = await client.get_my_gifts()
            return {
                "usernames": usernames.items,
                "numbers": numbers.items,
                "gifts": gifts.items,
            }
        except Exception as exc:
            raise self._translate_error(exc) from exc
