from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.database.repository import Repository
from bot.keyboards import admin_topup_action_kb, back_to_menu_kb, cancel_kb, topup_amounts_kb, topup_confirm_kb
from bot.services import format_uzs
from bot.states import PromoState, TopUpState

logger = logging.getLogger(__name__)
router = Router(name="topup")
entry_router = Router(name="topup_entry")


@entry_router.message(F.text == "💳 Hisobni to'ldirish")
async def msg_topup_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "💳 <b>Hisobni to'ldirish</b>\n\n"
        "To'ldirmoqchi bo'lgan summani tanlang yoki o'zingiz kiriting:",
        reply_markup=topup_amounts_kb(),
    )


@router.callback_query(F.data == "topup:start")
async def cb_topup_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if callback.message is None:
        return
    await callback.message.answer(
        "💳 <b>Hisobni to'ldirish</b>\n\nTo'ldirmoqchi bo'lgan summani tanlang:",
        reply_markup=topup_amounts_kb(),
    )


@router.callback_query(F.data.startswith("topup:amt:"))
async def cb_topup_amount(
    callback: CallbackQuery,
    state: FSMContext,
    repo: Repository,
) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    amount = int(callback.data.split(":")[-1])
    await _show_payment_requisites(callback.message, state, repo, amount)


@router.callback_query(F.data == "topup:custom")
async def cb_topup_custom(callback: CallbackQuery, state: FSMContext, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    min_topup = int(await repo.get_setting("min_topup_uzs", "10000"))
    await state.set_state(TopUpState.entering_amount)
    await callback.message.answer(
        f"✏️ To'ldirish summasini kiriting (minimal <b>{format_uzs(min_topup)}</b>):",
        reply_markup=cancel_kb(),
    )


@router.message(TopUpState.entering_amount)
async def msg_topup_custom_amount(
    message: Message,
    state: FSMContext,
    repo: Repository,
) -> None:
    raw = (message.text or "").strip().replace(" ", "")
    if not raw.isdigit():
        await message.answer("❌ Faqat raqam kiriting (masalan: <code>150000</code>).")
        return
    amount = int(raw)
    min_topup = int(await repo.get_setting("min_topup_uzs", "10000"))
    if amount < min_topup:
        await message.answer(f"❌ Minimal to'ldirish summasi: <b>{format_uzs(min_topup)}</b>.")
        return
    await _show_payment_requisites(message, state, repo, amount)


async def _show_payment_requisites(
    message: Message,
    state: FSMContext,
    repo: Repository,
    amount: int,
) -> None:
    card = await repo.get_setting("card_number", "8600 0000 0000 0000")
    holder = await repo.get_setting("card_holder", "ADMIN")
    await state.update_data(topup_amount=amount)
    await state.set_state(TopUpState.uploading_receipt)
    await message.answer(
        f"💳 <b>To'lov rekvizitlari</b>\n\n"
        f"💵 Summa: <b>{format_uzs(amount)}</b>\n"
        f"💳 Karta raqami: <code>{html.escape(card)}</code>\n"
        f"👤 Karta egasi: <b>{html.escape(holder)}</b>\n\n"
        f"📌 Yuqoridagi kartaga aniq <b>{format_uzs(amount)}</b> o'tkazing va to'lov chekini (skrinshot/rasm) shu yerga yuboring!",
        reply_markup=topup_confirm_kb(),
    )


@router.callback_query(TopUpState.uploading_receipt, F.data == "topup:wait_receipt")
async def cb_wait_receipt(callback: CallbackQuery) -> None:
    await callback.answer("Chek rasmini shu chatga yuboring 📸", show_alert=True)


@router.message(TopUpState.uploading_receipt, F.photo | F.document)
async def msg_topup_receipt(
    message: Message,
    state: FSMContext,
    repo: Repository,
    cfg: Settings,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    amount = int(data.get("topup_amount", 0))
    if amount <= 0:
        await state.clear()
        await message.answer("❌ To'lov ma'lumoti topilmadi, qaytadan urinib ko'ring.", reply_markup=back_to_menu_kb())
        return

    file_id: str | None = None
    is_photo = False
    if message.photo:
        file_id = message.photo[-1].file_id
        is_photo = True
    elif message.document:
        file_id = message.document.file_id

    topup_id = await repo.create_topup(
        user_id=message.from_user.id,
        amount_uzs=amount,
        method="card",
        receipt_file_id=file_id,
    )
    await state.clear()

    user_mention = f"@{message.from_user.username}" if message.from_user.username else html.escape(message.from_user.full_name)
    caption = (
        f"💳 <b>Yangi to'lov cheki #{topup_id}</b>\n\n"
        f"👤 Foydalanuvchi: {user_mention} (<code>{message.from_user.id}</code>)\n"
        f"💵 Summa: <b>{format_uzs(amount)}</b>"
    )
    for admin_id in cfg.admin_ids:
        try:
            if file_id and is_photo:
                await message.bot.send_photo(
                    admin_id,
                    photo=file_id,
                    caption=caption,
                    reply_markup=admin_topup_action_kb(topup_id),
                )
            elif file_id:
                await message.bot.send_document(
                    admin_id,
                    document=file_id,
                    caption=caption,
                    reply_markup=admin_topup_action_kb(topup_id),
                )
            else:
                await message.bot.send_message(
                    admin_id,
                    caption,
                    reply_markup=admin_topup_action_kb(topup_id),
                )
        except Exception:
            logger.exception("Failed to send topup #%s to admin %s", topup_id, admin_id)

    await message.answer(
        f"✅ <b>Chekingiz qabul qilindi! (Ariza #{topup_id})</b>\n\n"
        f"💵 Summa: <b>{format_uzs(amount)}</b>\n"
        f"⏳ Admin tekshirib tasdiqlashi bilan balansingiz avtomatik to'ldiriladi.",
        reply_markup=back_to_menu_kb(),
    )


@router.message(TopUpState.uploading_receipt)
async def msg_topup_invalid_receipt(message: Message) -> None:
    await message.answer("📸 Iltimos, to'lov chekining <b>rasmini</b> yoki <b>faylini</b> yuboring.")


# ======================================================================
# PROMO CODES
# ======================================================================
@entry_router.message(F.text == "🎟 Promokod")
async def msg_promo_prompt(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(PromoState.entering_code)
    await message.answer(
        "🎟 <b>Promokodni kiriting:</b>",
        reply_markup=cancel_kb(),
    )


@router.message(PromoState.entering_code)
async def msg_promo_redeem(message: Message, state: FSMContext, repo: Repository) -> None:
    if message.from_user is None:
        return
    code = (message.text or "").strip()
    ok, msg, bonus = await repo.redeem_promo_code(code, message.from_user.id)
    await state.clear()
    if ok:
        await message.answer(
            f"🎉 {msg}\n💰 Hisobingizga <b>{format_uzs(bonus)}</b> qo'shildi!",
            reply_markup=back_to_menu_kb(),
        )
    else:
        await message.answer(f"❌ {msg}", reply_markup=back_to_menu_kb())
