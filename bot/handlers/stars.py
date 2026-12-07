from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.database.repository import Repository
from bot.keyboards import back_to_menu_kb, cancel_kb, confirm_order_kb, stars_packages_kb
from bot.services import ExcelService, FragmentResultError, FragmentService, PricingService, format_uzs
from bot.states import BuyStarsState

logger = logging.getLogger(__name__)
router = Router(name="stars")

DEFAULT_STAR_AMOUNTS = [50, 100, 250, 500, 1000, 2500, 5000, 10000]


@router.message(F.text == "⭐ Telegram Stars")
async def msg_stars_menu(
    message: Message,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
) -> None:
    await state.clear()
    wait_msg = await message.answer("⏳ Telegram Stars narxlari yuklanmoqda...")

    packages_ui: list[tuple[int, int]] = []
    live_note = ""
    if fragment.is_ready:
        try:
            pkgs = await fragment.get_stars_packages()
            for p in pkgs:
                quote = await pricing.quote_from_ton(p.gram)
                packages_ui.append((p.stars, quote.price_uzs))
            live_note = "🟢 <i>Jonli Fragment narxlari</i>"
        except FragmentResultError:
            packages_ui = []

    if not packages_ui:
        for amt in DEFAULT_STAR_AMOUNTS:
            quote = await pricing.quote_stars_fallback(amt)
            packages_ui.append((amt, quote.price_uzs))
        live_note = "🟡 <i>Taxminiy kurs bo'yicha narxlar</i>"

    if packages_ui:
        sample_stars, sample_price = packages_ui[0]
        unit_uzs = sample_price / sample_stars if sample_stars else 0
    else:
        unit_uzs = 0

    await wait_msg.edit_text(
        f"⭐ <b>Telegram Stars sotib olish</b>\n\n"
        f"{live_note} (~<b>{unit_uzs:.0f} so'm / 1⭐</b>)\n"
        f"Kerakli Stars paketini tanlang yoki o'zingiz istalgan miqdorni kiriting (50 – 10 000 000):",
        reply_markup=stars_packages_kb(packages_ui),
    )


@router.callback_query(F.data.startswith("stars:pkg:"))
async def cb_stars_package(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    amount = int(callback.data.split(":")[-1])
    await _ask_stars_username(callback.message, state, amount, callback.from_user.username)


@router.callback_query(F.data == "stars:custom")
async def cb_stars_custom(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.set_state(BuyStarsState.entering_custom_amount)
    await callback.message.answer(
        "✏️ Nechta <b>Telegram Stars</b> sotib olmoqchisiz?\n"
        "50 dan 10 000 000 gacha butun son kiriting (masalan: <code>350</code>):",
        reply_markup=cancel_kb(),
    )


@router.message(BuyStarsState.entering_custom_amount)
async def msg_stars_custom_amount(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip().replace(" ", "")
    if not raw.isdigit():
        await message.answer("❌ Iltimos, faqat butun son kiriting (masalan: <code>500</code>).")
        return
    amount = int(raw)
    if amount < 50 or amount > 10_000_000:
        await message.answer("❌ Minimal miqdor <b>50</b>, maksimal miqdor <b>10 000 000</b> Stars.")
        return
    username = message.from_user.username if message.from_user else None
    await _ask_stars_username(message, state, amount, username)


async def _ask_stars_username(
    message: Message,
    state: FSMContext,
    amount: int,
    own_username: str | None,
) -> None:
    await state.update_data(stars_amount=amount)
    await state.set_state(BuyStarsState.entering_username)
    rows = []
    if own_username:
        rows.append([InlineKeyboardButton(text=f"🙋‍♂️ O'zimga (@{own_username})", callback_data="stars:self")])
    rows.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="nav:cancel")])
    await message.answer(
        f"⭐ Tanlangan miqdor: <b>{amount:,} Stars</b>\n\n"
        f"Stars yuboriladigan Telegram <code>@username</code> ni kiriting:".replace(",", " "),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(BuyStarsState.entering_username, F.data == "stars:self")
async def cb_stars_self(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
    repo: Repository,
) -> None:
    await callback.answer()
    if callback.message is None:
        return
    if not callback.from_user.username:
        await callback.message.answer("❌ Sizda Telegram @username o'rnatilmagan. Qabul qiluvchi @username ni yozing.")
        return
    await _prepare_stars_confirmation(
        callback.message,
        callback.from_user.id,
        f"@{callback.from_user.username}",
        state,
        fragment,
        pricing,
        repo,
    )


@router.message(BuyStarsState.entering_username)
async def msg_stars_username(
    message: Message,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
    repo: Repository,
) -> None:
    if message.from_user is None:
        return
    target = (message.text or "").strip()
    if not target or len(target) < 3:
        await message.answer("❌ To'g'ri Telegram @username kiriting (masalan: <code>@durov</code>).")
        return
    if not target.startswith("@") and not target.startswith("https://t.me/"):
        target = f"@{target}"
    await _prepare_stars_confirmation(
        message,
        message.from_user.id,
        target,
        state,
        fragment,
        pricing,
        repo,
    )


async def _prepare_stars_confirmation(
    message: Message,
    user_id: int,
    target_username: str,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
    repo: Repository,
) -> None:
    data = await state.get_data()
    amount = int(data["stars_amount"])
    wait_msg = await message.answer("🔍 Qabul qiluvchi va jonli narx tekshirilmoqda...")

    recipient_name = target_username
    cost_ton_str: str | None = None
    if fragment.is_ready:
        try:
            recipient = await fragment.check_stars_recipient(target_username)
            if recipient.name:
                recipient_name = f"{recipient.name} ({target_username})"
            ton_price = await fragment.get_stars_price(amount)
            quote = await pricing.quote_from_ton(ton_price)
            cost_ton_str = str(ton_price)
        except FragmentResultError as exc:
            await wait_msg.edit_text(f"❌ {exc.user_message}", reply_markup=cancel_kb())
            return
    else:
        quote = await pricing.quote_stars_fallback(amount)

    user = await repo.get_user(user_id)
    balance = int(user["balance_uzs"]) if user else 0
    await state.update_data(
        target_username=target_username,
        recipient_name=recipient_name,
        price_uzs=quote.price_uzs,
        cost_ton=cost_ton_str,
    )
    await state.set_state(BuyStarsState.confirming)

    balance_status = (
        "✅ Balansingiz yetarli"
        if balance >= quote.price_uzs
        else f"⚠️ Balansingizda <b>{format_uzs(quote.price_uzs - balance)}</b> yetmayapti"
    )
    await wait_msg.edit_text(
        f"🧾 <b>Stars buyurtmasini tasdiqlang</b>\n\n"
        f"👤 Qabul qiluvchi: <b>{html.escape(recipient_name)}</b>\n"
        f"⭐ Miqdor: <b>{amount:,} Stars</b>\n"
        f"💵 To'lov summasi: <b>{format_uzs(quote.price_uzs)}</b>\n"
        f"💰 Sizning balansingiz: <b>{format_uzs(balance)}</b>\n"
        f"{balance_status}".replace(",", " "),
        reply_markup=confirm_order_kb("stars:confirm"),
    )


@router.callback_query(BuyStarsState.confirming, F.data == "stars:confirm")
async def cb_stars_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: FragmentService,
    repo: Repository,
    excel: ExcelService,
) -> None:
    if callback.message is None:
        return
    data = await state.get_data()
    amount = int(data["stars_amount"])
    target = str(data["target_username"])
    price_uzs = int(data["price_uzs"])
    cost_ton = data.get("cost_ton")

    if not fragment.is_ready:
        await callback.answer("Fragment API ulanmagan!", show_alert=True)
        await callback.message.edit_text(
            "⚠️ Hozircha Fragment hamyoni ulanmagan. Admin sozlamalarni kiritgach avtomatik ishlaydi.",
            reply_markup=back_to_menu_kb(),
        )
        await state.clear()
        return

    deducted = await repo.deduct_balance(callback.from_user.id, price_uzs)
    if not deducted:
        await callback.answer("Balansingiz yetarli emas!", show_alert=True)
        await callback.message.answer(
            f"❌ Hisobingizda mablag' yetarli emas.\nKerakli summa: <b>{format_uzs(price_uzs)}</b>\n"
            f"Iltimos, avval <b>💳 Hisobni to'ldirish</b> bo'limi orqali balansni to'ldiring.",
            reply_markup=back_to_menu_kb(),
        )
        await state.clear()
        return

    await callback.answer("Buyurtma yuborilmoqda...")
    await state.clear()

    order_id = await repo.create_order(
        user_id=callback.from_user.id,
        order_type="stars",
        target=target,
        quantity=amount,
        price_uzs=price_uzs,
        cost_ton=cost_ton,
        status="processing",
    )
    await callback.message.edit_text(
        f"⏳ <b>Buyurtma #{order_id} bajarilmoqda...</b>\n"
        f"⭐ {amount:,} Stars → <code>{html.escape(target)}</code>\n"
        f"Fragment tranzaksiyasi tasdiqlanmoqda, iltimos kuting...".replace(",", " ")
    )

    try:
        result = await fragment.purchase_stars(
            order_id=order_id,
            username=target,
            amount=amount,
            show_sender=False,
        )
        await repo.update_order(
            order_id,
            status="completed",
            tx_id=result.transaction_id,
            details=f"confirmed={result.confirmed}",
        )
        await excel.sync()
        await callback.message.edit_text(
            f"✅ <b>Muvaffaqiyatli yetkazildi!</b>\n\n"
            f"🆔 Buyurtma: <b>#{order_id}</b>\n"
            f"⭐ Miqdor: <b>{result.amount:,} Stars</b>\n"
            f"👤 Qabul qiluvchi: <code>{html.escape(result.username)}</code>\n"
            f"💵 Yechilgan summa: <b>{format_uzs(price_uzs)}</b>\n"
            f"🔗 Tranzaksiya ID: <code>{result.transaction_id}</code>".replace(",", " "),
            reply_markup=back_to_menu_kb(),
        )
    except FragmentResultError as exc:
        logger.warning("Stars order #%s failed: %s", order_id, exc.technical)
        if exc.should_refund:
            await repo.credit_balance(callback.from_user.id, price_uzs, revert_spent=True)
            await repo.update_order(order_id, status="refunded", details=exc.technical[:300])
        else:
            await repo.update_order(order_id, status="failed", details=exc.technical[:300])
        await excel.sync()
        await callback.message.edit_text(
            f"❌ <b>Buyurtma #{order_id} bajarilmadi</b>\n\n{exc.user_message}",
            reply_markup=back_to_menu_kb(),
        )
