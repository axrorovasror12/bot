from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.database.repository import Repository
from bot.keyboards import back_to_menu_kb, cancel_kb, confirm_order_kb, premium_packages_kb
from bot.services import ExcelService, FragmentResultError, FragmentService, PricingService, format_uzs
from bot.states import BuyPremiumState

logger = logging.getLogger(__name__)
router = Router(name="premium")

DEFAULT_PREMIUM_MONTHS = [3, 6, 12]


@router.message(F.text == "💎 Telegram Premium")
async def msg_premium_menu(
    message: Message,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
) -> None:
    await state.clear()
    wait_msg = await message.answer("⏳ Telegram Premium tariflari yuklanmoqda...")

    packages_ui: list[tuple[int, int]] = []
    ton_map: dict[int, str] = {}
    live_note = ""
    if fragment.is_ready:
        try:
            pkgs = await fragment.get_premium_packages()
            for p in pkgs:
                quote = await pricing.quote_from_ton(p.gram)
                packages_ui.append((p.months, quote.price_uzs))
                ton_map[p.months] = str(p.gram)
            packages_ui.sort(key=lambda x: x[0])
            live_note = "🟢 <i>Jonli Fragment narxlari</i>"
        except FragmentResultError:
            packages_ui = []

    if not packages_ui:
        for m in DEFAULT_PREMIUM_MONTHS:
            quote = await pricing.quote_premium_fallback(m)
            packages_ui.append((m, quote.price_uzs))
        live_note = "🟡 <i>Taxminiy kurs bo'yicha narxlar</i>"

    await state.update_data(premium_prices={str(m): p for m, p in packages_ui}, premium_ton=ton_map)
    await wait_msg.edit_text(
        f"💎 <b>Telegram Premium obunasi</b>\n\n"
        f"{live_note}\n"
        f"Muddatni tanlang (obuna sovg'a sifatida darhol faollashadi):",
        reply_markup=premium_packages_kb(packages_ui),
    )


@router.callback_query(F.data.startswith("prem:pkg:"))
async def cb_premium_package(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    months = int(callback.data.split(":")[-1])
    await state.update_data(premium_months=months)
    await state.set_state(BuyPremiumState.entering_username)

    rows = []
    if callback.from_user.username:
        rows.append([InlineKeyboardButton(text=f"🙋‍♂️ O'zimga (@{callback.from_user.username})", callback_data="prem:self")])
    rows.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="nav:cancel")])

    await callback.message.answer(
        f"💎 Tanlangan tarif: <b>{months} oylik Telegram Premium</b>\n\n"
        f"Premium yuboriladigan Telegram <code>@username</code> ni kiriting:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(BuyPremiumState.entering_username, F.data == "prem:self")
async def cb_prem_self(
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
    await _prepare_premium_confirmation(
        callback.message,
        callback.from_user.id,
        f"@{callback.from_user.username}",
        state,
        fragment,
        pricing,
        repo,
    )


@router.message(BuyPremiumState.entering_username)
async def msg_prem_username(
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
    await _prepare_premium_confirmation(
        message,
        message.from_user.id,
        target,
        state,
        fragment,
        pricing,
        repo,
    )


async def _prepare_premium_confirmation(
    message: Message,
    user_id: int,
    target_username: str,
    state: FSMContext,
    fragment: FragmentService,
    pricing: PricingService,
    repo: Repository,
) -> None:
    data = await state.get_data()
    months = int(data["premium_months"])
    wait_msg = await message.answer("🔍 Foydalanuvchi va Premium holati tekshirilmoqda...")

    recipient_name = target_username
    price_map: dict[str, int] = data.get("premium_prices") or {}
    ton_map: dict[str, str] = data.get("premium_ton") or {}
    price_uzs = price_map.get(str(months))
    cost_ton_str = ton_map.get(str(months))

    if fragment.is_ready:
        try:
            recipient = await fragment.check_premium_recipient(target_username, months)
            if recipient.name:
                recipient_name = f"{recipient.name} ({target_username})"
            if price_uzs is None:
                pkgs = await fragment.get_premium_packages()
                for p in pkgs:
                    if p.months == months:
                        q = await pricing.quote_from_ton(p.gram)
                        price_uzs = q.price_uzs
                        cost_ton_str = str(p.gram)
                        break
        except FragmentResultError as exc:
            await wait_msg.edit_text(f"❌ {exc.user_message}", reply_markup=cancel_kb())
            return

    if price_uzs is None:
        q = await pricing.quote_premium_fallback(months)
        price_uzs = q.price_uzs

    user = await repo.get_user(user_id)
    balance = int(user["balance_uzs"]) if user else 0
    await state.update_data(
        target_username=target_username,
        recipient_name=recipient_name,
        price_uzs=price_uzs,
        cost_ton=cost_ton_str,
    )
    await state.set_state(BuyPremiumState.confirming)

    balance_status = (
        "✅ Balansingiz yetarli"
        if balance >= price_uzs
        else f"⚠️ Balansingizda <b>{format_uzs(price_uzs - balance)}</b> yetmayapti"
    )
    await wait_msg.edit_text(
        f"🧾 <b>Telegram Premium buyurtmasini tasdiqlang</b>\n\n"
        f"👤 Qabul qiluvchi: <b>{html.escape(recipient_name)}</b>\n"
        f"💎 Tarif: <b>{months} oylik Premium</b>\n"
        f"💵 To'lov summasi: <b>{format_uzs(price_uzs)}</b>\n"
        f"💰 Sizning balansingiz: <b>{format_uzs(balance)}</b>\n"
        f"{balance_status}",
        reply_markup=confirm_order_kb("prem:confirm"),
    )


@router.callback_query(BuyPremiumState.confirming, F.data == "prem:confirm")
async def cb_prem_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: FragmentService,
    repo: Repository,
    excel: ExcelService,
) -> None:
    if callback.message is None:
        return
    data = await state.get_data()
    months = int(data["premium_months"])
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
        order_type="premium",
        target=target,
        quantity=months,
        price_uzs=price_uzs,
        cost_ton=cost_ton,
        status="processing",
    )
    await callback.message.edit_text(
        f"⏳ <b>Buyurtma #{order_id} bajarilmoqda...</b>\n"
        f"💎 {months} oylik Premium → <code>{html.escape(target)}</code>\n"
        f"Fragment tranzaksiyasi tasdiqlanmoqda..."
    )

    try:
        result = await fragment.purchase_premium(
            order_id=order_id,
            username=target,
            months=months,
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
            f"✅ <b>Telegram Premium faollashtirildi!</b>\n\n"
            f"🆔 Buyurtma: <b>#{order_id}</b>\n"
            f"💎 Muddat: <b>{result.amount} oy</b>\n"
            f"👤 Qabul qiluvchi: <code>{html.escape(result.username)}</code>\n"
            f"💵 Yechilgan summa: <b>{format_uzs(price_uzs)}</b>\n"
            f"🔗 Tranzaksiya ID: <code>{result.transaction_id}</code>",
            reply_markup=back_to_menu_kb(),
        )
    except FragmentResultError as exc:
        logger.warning("Premium order #%s failed: %s", order_id, exc.technical)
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
