from __future__ import annotations

import html
import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from pyfragment.enums import AuctionFilter, AuctionSort

from bot.config import Settings
from bot.database.repository import Repository
from bot.keyboards import (
    admin_order_action_kb,
    back_to_menu_kb,
    cancel_kb,
    confirm_order_kb,
    gift_catalog_kb,
    gifts_menu_kb,
    marketplace_items_kb,
    marketplace_menu_kb,
)
from bot.services import ExcelService, FragmentResultError, FragmentService, GiftService, PricingService, format_uzs
from bot.states import MarketplaceState

logger = logging.getLogger(__name__)
router = Router(name="marketplace")

GIFTS_PER_PAGE = 6
MKT_ITEMS_PER_PAGE = 8


def _parse_ton_price(raw_price: str | None) -> Decimal | None:
    if not raw_price:
        return None
    cleaned = re.sub(r"[^\d.]", "", str(raw_price).replace(",", ""))
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
        return val if val > 0 else None
    except InvalidOperation:
        return None


# ======================================================================
# 1. GIFTS MENU (Bot API Instant Gifts + Fragment NFT Gifts)
# ======================================================================
@router.message(F.text == "🎁 Sovg'alar (Gifts)")
async def msg_gifts_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🎁 <b>Sovg'alar bo'limi</b>\n\n"
        "• <b>Tezkor Telegram Gifts</b> — Bot orqali darhol avtomatik yuboriladi.\n"
        "• <b>Fragment NFT Gifts</b> — Fragment.com kolleksiya sovg'alarini qidirish va buyurtma berish.",
        reply_markup=gifts_menu_kb(),
    )


@router.message(F.text == "🏷 Username & +888 Raqam")
async def msg_marketplace_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🏷 <b>Fragment Marketplace: Usernames & +888 Raqamlar</b>\n\n"
        "Fragment.com bazasidan jonli narxlar bilan qidiring yoki mavjud lotlarni ko'ring:",
        reply_markup=marketplace_menu_kb(),
    )


@router.callback_query(F.data == "gifts:menu")
async def cb_gifts_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if callback.message is None:
        return
    await callback.message.edit_text(
        "🎁 <b>Sovg'alar bo'limi</b>\n\nKerakli yo'nalishni tanlang:",
        reply_markup=gifts_menu_kb(),
    )


@router.callback_query(F.data.startswith("gifts:bot_list:"))
async def cb_bot_gifts_list(
    callback: CallbackQuery,
    state: FSMContext,
    gift_service: GiftService,
    pricing: PricingService,
) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    page = int(callback.data.split(":")[-1])
    gifts = await gift_service.list_available_gifts()
    if not gifts:
        await callback.message.edit_text(
            "😕 Hozircha Bot API orqali mavjud sovg'alar topilmadi.",
            reply_markup=gifts_menu_kb(),
        )
        return

    start = page * GIFTS_PER_PAGE
    chunk = gifts[start : start + GIFTS_PER_PAGE]
    has_next = (start + GIFTS_PER_PAGE) < len(gifts)

    buttons: list[tuple[str, str, int]] = []
    cached: dict[str, dict[str, Any]] = {}
    for g in chunk:
        quote = await pricing.quote_bot_gift(g.star_count)
        stock_txt = f" ({g.remaining_count} ta qoldi)" if g.remaining_count is not None else ""
        label = f"{g.emoji} {g.star_count}⭐{stock_txt}"
        buttons.append((g.gift_id, label, quote.price_uzs))
        cached[g.gift_id] = {
            "gift_id": g.gift_id,
            "emoji": g.emoji,
            "star_count": g.star_count,
            "price_uzs": quote.price_uzs,
        }

    await state.update_data(bot_gifts_cache=cached)
    await callback.message.edit_text(
        f"🎁 <b>Tezkor Telegram Gifts</b> (Sahifa {page + 1})\n"
        f"Kerakli sovg'ani tanlang — to'lovdan so'ng darhol yuboriladi:",
        reply_markup=gift_catalog_kb(buttons, page=page, has_next=has_next),
    )


@router.callback_query(F.data.startswith("gifts:buy_bot:"))
async def cb_buy_bot_gift(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    gift_id = callback.data.split(":")[-1]
    data = await state.get_data()
    cache: dict[str, dict[str, Any]] = data.get("bot_gifts_cache") or {}
    item = cache.get(gift_id)
    if not item:
        await callback.message.answer("❌ Sovg'a ma'lumoti eskirgan. Qaytadan oching.", reply_markup=gifts_menu_kb())
        return

    await state.update_data(selected_bot_gift=item)
    await state.set_state(MarketplaceState.entering_gift_recipient)
    await callback.message.answer(
        f"{item['emoji']} Tanlangan sovg'a: <b>{item['star_count']}⭐ Gift</b>\n"
        f"💵 Narxi: <b>{format_uzs(item['price_uzs'])}</b>\n\n"
        f"Sovg'ani kimga yuboramiz?\n"
        f"Qabul qiluvchining <b>Telegram ID</b> raqamini yozing (masalan: <code>123456789</code>)\n"
        f"yoki pastdagi tugma orqali o'zingizga yuboring:",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🙋‍♂️ O'zimga yuborish", callback_data="gifts:bot_self")],
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="nav:cancel")],
            ]
        ),
    )


@router.callback_query(MarketplaceState.entering_gift_recipient, F.data == "gifts:bot_self")
async def cb_bot_gift_self(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.update_data(gift_recipient_id=callback.from_user.id)
    await state.set_state(MarketplaceState.entering_gift_text)
    await callback.message.answer(
        "✍️ Sovg'a bilan birga yuboriladigan tabrik matnini yozing\n"
        "(yoki matnsiz yuborish uchun <code>-</code> belgisini yuboring):",
        reply_markup=cancel_kb(),
    )


@router.message(MarketplaceState.entering_gift_recipient)
async def msg_bot_gift_recipient(message: Message, state: FSMContext, repo: Repository) -> None:
    raw = (message.text or "").strip()
    recipient_id: int | None = None
    if raw.isdigit():
        recipient_id = int(raw)
    elif raw.startswith("@") and len(raw) >= 4:
        known = await repo.get_user_by_username(raw)
        if known:
            recipient_id = int(known["tg_id"])
        else:
            await message.answer(
                "❌ Bu @username hali botdan foydalanmagan, shu sababli Telegram Bot API uchun uning raqamli "
                "<b>Telegram ID</b> sini kiriting (masalan: <code>123456789</code>)."
            )
            return
    else:
        await message.answer(
            "❌ Iltimos, raqamli Telegram ID (masalan: <code>123456789</code>) yoki botga kirgan @username kiriting."
        )
        return

    await state.update_data(gift_recipient_id=recipient_id)
    await state.set_state(MarketplaceState.entering_gift_text)
    await message.answer(
        "✍️ Sovg'a bilan birga yuboriladigan tabrik matnini yozing\n"
        "(yoki matnsiz yuborish uchun <code>-</code> belgisini yuboring):",
        reply_markup=cancel_kb(),
    )


@router.message(MarketplaceState.entering_gift_text)
async def msg_bot_gift_text(
    message: Message,
    state: FSMContext,
    repo: Repository,
) -> None:
    if message.from_user is None:
        return
    txt = (message.text or "").strip()
    gift_text = None if txt == "-" or not txt else txt[:128]
    data = await state.get_data()
    item = data["selected_bot_gift"]
    recipient_id = int(data["gift_recipient_id"])

    user = await repo.get_user(message.from_user.id)
    balance = int(user["balance_uzs"]) if user else 0

    await state.update_data(gift_text=gift_text)
    await state.set_state(MarketplaceState.confirming_gift)
    await message.answer(
        f"🧾 <b>Sovg'a buyurtmasini tasdiqlang</b>\n\n"
        f"{item['emoji']} Sovg'a: <b>{item['star_count']}⭐ Gift</b>\n"
        f"🆔 Qabul qiluvchi ID: <code>{recipient_id}</code>\n"
        f"💬 Izoh: <i>{html.escape(gift_text or 'Yo`q')}</i>\n"
        f"💵 Narxi: <b>{format_uzs(item['price_uzs'])}</b>\n"
        f"💰 Balansingiz: <b>{format_uzs(balance)}</b>",
        reply_markup=confirm_order_kb("gifts:bot_confirm"),
    )


@router.callback_query(MarketplaceState.confirming_gift, F.data == "gifts:bot_confirm")
async def cb_bot_gift_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    gift_service: GiftService,
    repo: Repository,
    excel: ExcelService,
) -> None:
    if callback.message is None:
        return
    data = await state.get_data()
    item = data.get("selected_bot_gift")
    recipient_id = data.get("gift_recipient_id")
    if not item or not recipient_id:
        await callback.answer("Ma'lumot topilmadi.", show_alert=True)
        await state.clear()
        return

    price_uzs = int(item["price_uzs"])
    if not await repo.deduct_balance(callback.from_user.id, price_uzs):
        await callback.answer("Balansingiz yetarli emas!", show_alert=True)
        await callback.message.answer(
            f"❌ Balansingizda mablag' yetarli emas. Kerakli summa: <b>{format_uzs(price_uzs)}</b>",
            reply_markup=back_to_menu_kb(),
        )
        await state.clear()
        return

    await callback.answer("Sovg'a yuborilmoqda...")
    gift_text = data.get("gift_text")
    await state.clear()

    order_id = await repo.create_order(
        user_id=callback.from_user.id,
        order_type="gift_bot",
        target=str(recipient_id),
        quantity=1,
        price_uzs=price_uzs,
        status="processing",
        details=f"gift_id={item['gift_id']}, stars={item['star_count']}",
    )
    ok, msg = await gift_service.send_gift(
        gift_id=str(item["gift_id"]),
        user_id=int(recipient_id),
        text=gift_text,
    )
    if ok:
        await repo.update_order(order_id, status="completed")
        await excel.sync()
        await callback.message.edit_text(
            f"✅ <b>Sovg'a muvaffaqiyatli yuborildi!</b>\n\n"
            f"🆔 Buyurtma: <b>#{order_id}</b>\n"
            f"{item['emoji']} Sovg'a: <b>{item['star_count']}⭐</b>\n"
            f"👤 Qabul qiluvchi ID: <code>{recipient_id}</code>",
            reply_markup=back_to_menu_kb(),
        )
    else:
        await repo.credit_balance(callback.from_user.id, price_uzs, revert_spent=True)
        await repo.update_order(order_id, status="refunded", details=msg[:300])
        await excel.sync()
        await callback.message.edit_text(
            f"❌ <b>Sovg'a yuborilmadi (pulingiz qaytarildi)</b>\n\n{html.escape(msg)}",
            reply_markup=back_to_menu_kb(),
        )


# ======================================================================
# 2. FRAGMENT MARKETPLACE (Usernames, +888 Numbers, NFT Gifts)
# ======================================================================
@router.callback_query(F.data.startswith("mkt:search:"))
async def cb_mkt_search_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    kind = callback.data.split(":")[-1]
    labels = {
        "usernames": "username (masalan: <code>crypto</code> yoki <code>uzb</code>)",
        "numbers": "+888 raqam qismi (masalan: <code>888 0777</code>)",
        "gifts": "NFT gift nomi (masalan: <code>plush</code> yoki <code>brick</code>)",
    }
    await state.update_data(mkt_search_kind=kind)
    await state.set_state(MarketplaceState.entering_query)
    await callback.message.answer(
        f"🔍 Qidirish uchun {labels.get(kind, 'so`z')} kiriting:",
        reply_markup=cancel_kb(),
    )


@router.message(MarketplaceState.entering_query)
async def msg_mkt_search_exec(
    message: Message,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
) -> None:
    data = await state.get_data()
    kind = str(data.get("mkt_search_kind", "usernames"))
    query = (message.text or "").strip().lstrip("@")
    await state.set_state(None)
    await _run_marketplace_listing(
        message,
        state,
        fragment,
        pricing,
        kind=kind,
        listing_filter=AuctionFilter.AVAILABLE,
        query=query,
        page=0,
        edit=False,
    )


@router.callback_query(F.data.startswith("mkt:browse:"))
async def cb_mkt_browse(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    _, _, kind, listing_filter = callback.data.split(":")
    await _run_marketplace_listing(
        callback.message,
        state,
        fragment,
        pricing,
        kind=kind,
        listing_filter=listing_filter,
        query="",
        page=0,
        edit=True,
    )


@router.callback_query(F.data.startswith("mkt:page:"))
async def cb_mkt_page(
    callback: CallbackQuery,
    state: FSMContext,
    pricing: PricingService,
) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    _, _, kind, listing_filter, page_str = callback.data.split(":")
    page = int(page_str)
    data = await state.get_data()
    items: list[dict[str, Any]] = data.get("mkt_items") or []
    await _render_marketplace_page(
        callback.message,
        pricing,
        kind=kind,
        listing_filter=listing_filter,
        items=items,
        page=page,
        edit=True,
    )


async def _run_marketplace_listing(
    message: Message,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
    *,
    kind: str,
    listing_filter: str,
    query: str,
    page: int,
    edit: bool,
) -> None:
    wait_msg = await (message.edit_text("🔍 Fragment.com dan ma'lumot olinmoqda...") if edit else message.answer("🔍 Fragment.com dan ma'lumot olinmoqda..."))
    try:
        if kind == "usernames":
            res = await fragment.search_usernames(query=query, sort=AuctionSort.PRICE_ASC, listing_filter=listing_filter)
        elif kind == "numbers":
            res = await fragment.search_numbers(query=query, sort=AuctionSort.PRICE_ASC, listing_filter=listing_filter)
        else:
            res = await fragment.search_gifts(query=query, sort=AuctionSort.PRICE_ASC, listing_filter=listing_filter)
    except FragmentResultError as exc:
        await wait_msg.edit_text(f"❌ {exc.user_message}", reply_markup=back_to_menu_kb())
        return

    items = [dict(x) for x in res.items]
    if not items:
        await wait_msg.edit_text(
            "😕 So'rovingiz bo'yicha Fragment'da mos natija topilmadi.",
            reply_markup=marketplace_menu_kb(),
        )
        return

    await state.update_data(mkt_items=items, mkt_kind=kind, mkt_filter=listing_filter)
    await _render_marketplace_page(
        wait_msg,
        pricing,
        kind=kind,
        listing_filter=listing_filter,
        items=items,
        page=page,
        edit=True,
    )


async def _render_marketplace_page(
    message: Message,
    pricing: PricingService,
    *,
    kind: str,
    listing_filter: str,
    items: list[dict[str, Any]],
    page: int,
    edit: bool,
) -> None:
    start = page * MKT_ITEMS_PER_PAGE
    chunk = items[start : start + MKT_ITEMS_PER_PAGE]
    has_next = (start + MKT_ITEMS_PER_PAGE) < len(items)

    kb_items: list[tuple[int, str]] = []
    for offset, item in enumerate(chunk):
        idx = start + offset
        name = str(item.get("name") or item.get("slug") or "Item")
        ton_val = _parse_ton_price(item.get("price"))
        if ton_val is not None:
            q = await pricing.quote_from_ton(ton_val)
            price_label = f"{ton_val} TON (~{format_uzs(q.price_uzs)})"
        else:
            price_label = str(item.get("status") or "Narx ko'rish")
        kb_items.append((idx, f"{name} — {price_label}"))

    title_map = {
        "usernames": "🏷 Fragment Usernames",
        "numbers": "📱 Fragment +888 Raqamlar",
        "gifts": "💎 Fragment NFT Gifts",
    }
    text = (
        f"<b>{title_map.get(kind, 'Marketplace')}</b> (Sahifa {page + 1})\n"
        f"Batafsil ko'rish va buyurtma berish uchun kerakli lotni tanlang:"
    )
    kb = marketplace_items_kb(kind, listing_filter, kb_items, has_next=has_next, page=page)
    if edit:
        await message.edit_text(text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("mkt:select:"))
async def cb_mkt_select_item(
    callback: CallbackQuery,
    state: FSMContext,
    pricing: PricingService,
) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    _, _, kind, idx_str = callback.data.split(":")
    idx = int(idx_str)
    data = await state.get_data()
    items: list[dict[str, Any]] = data.get("mkt_items") or []
    if idx < 0 or idx >= len(items):
        await callback.message.answer("❌ Lot ma'lumoti eskirgan. Qaytadan qidiring.")
        return

    item = items[idx]
    name = str(item.get("name") or item.get("slug"))
    slug = str(item.get("slug") or "").lstrip("/")
    status = str(item.get("status") or "Mavjud")
    raw_price = item.get("price")
    ton_val = _parse_ton_price(raw_price)
    url = f"https://fragment.com/{slug}"

    price_block = "Narx: <i>Auksion / kelishilgan</i>"
    if ton_val is not None:
        q = await pricing.quote_from_ton(ton_val)
        price_block = f"💎 Fragment narxi: <b>{ton_val} TON</b>\n💵 Botdagi narx: <b>{format_uzs(q.price_uzs)}</b>"

    await callback.message.answer(
        f"📦 <b>Lot tafsilotlari</b>\n\n"
        f"🏷 Nomi: <b>{html.escape(name)}</b>\n"
        f"📌 Holati: <b>{html.escape(status)}</b>\n"
        f"{price_block}\n"
        f"🔗 Havola: {url}\n\n"
        f"Buyurtma bersangiz, mablag' balansingizdan band qilinadi va operatorimiz Fragment orqali lotni nomingizga o'tkazib beradi.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🛒 Sotib olishga buyurtma berish", callback_data=f"mkt:order:{kind}:{idx}")],
                [InlineKeyboardButton(text="🌐 Fragment'da ko'rish", url=url)],
                [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home")],
            ]
        ),
    )


@router.callback_query(F.data.startswith("mkt:order:"))
async def cb_mkt_order_item(
    callback: CallbackQuery,
    state: FSMContext,
    pricing: PricingService,
    repo: Repository,
    cfg: Settings,
    excel: ExcelService,
) -> None:
    if callback.message is None or callback.data is None:
        return
    _, _, kind, idx_str = callback.data.split(":")
    idx = int(idx_str)
    data = await state.get_data()
    items: list[dict[str, Any]] = data.get("mkt_items") or []
    if idx < 0 or idx >= len(items):
        await callback.answer("Ma'lumot eskirgan!", show_alert=True)
        return

    item = items[idx]
    name = str(item.get("name") or item.get("slug"))
    slug = str(item.get("slug") or "").lstrip("/")
    url = f"https://fragment.com/{slug}"
    ton_val = _parse_ton_price(item.get("price"))

    price_uzs = 0
    if ton_val is not None:
        q = await pricing.quote_from_ton(ton_val)
        price_uzs = q.price_uzs

    if price_uzs > 0:
        if not await repo.deduct_balance(callback.from_user.id, price_uzs):
            await callback.answer("Balansingiz yetarli emas!", show_alert=True)
            await callback.message.answer(
                f"❌ Balansingizda mablag' yetarli emas.\n"
                f"Kerakli summa: <b>{format_uzs(price_uzs)}</b>\n"
                f"Avval hisobingizni to'ldiring.",
                reply_markup=back_to_menu_kb(),
            )
            return

    await callback.answer("Buyurtma yaratildi!")
    order_type = {"usernames": "username", "numbers": "number", "gifts": "gift_fragment"}.get(kind, kind)
    order_id = await repo.create_order(
        user_id=callback.from_user.id,
        order_type=order_type,
        target=name,
        quantity=1,
        price_uzs=price_uzs,
        cost_ton=str(ton_val) if ton_val else None,
        status="pending",
        details=f"slug={slug}",
    )
    await excel.sync()

    await callback.message.edit_text(
        f"✅ <b>Buyurtma #{order_id} qabul qilindi!</b>\n\n"
        f"🏷 Lot: <b>{html.escape(name)}</b>\n"
        f"💵 Summa: <b>{format_uzs(price_uzs)}</b>\n"
        f"⏳ Operatorimiz tez orada Fragment orqali rasmiylashtirib sizga xabar beradi.",
        reply_markup=back_to_menu_kb(),
    )

    user_mention = f"@{callback.from_user.username}" if callback.from_user.username else f"ID:{callback.from_user.id}"
    admin_text = (
        f"🆕 <b>Yangi Marketplace buyurtma #{order_id}</b>\n\n"
        f"📦 Turi: <b>{order_type.upper()}</b>\n"
        f"🏷 Lot: <b>{html.escape(name)}</b>\n"
        f"👤 Xaridor: {html.escape(user_mention)} (<code>{callback.from_user.id}</code>)\n"
        f"💵 Band qilingan summa: <b>{format_uzs(price_uzs)}</b>\n"
        f"💎 TON narxi: <b>{ton_val or 'Auksion'}</b>\n"
        f"🔗 Fragment: {url}"
    )
    for admin_id in cfg.admin_ids:
        try:
            await callback.bot.send_message(
                admin_id,
                admin_text,
                reply_markup=admin_order_action_kb(order_id),
            )
        except Exception:
            logger.exception("Failed to notify admin %s for order #%s", admin_id, order_id)
