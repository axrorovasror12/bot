from __future__ import annotations

import asyncio
import html
import logging

from aiogram import BaseMiddleware, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message, TelegramObject

from bot.config import Settings
from bot.database.repository import Repository
from bot.keyboards import (
    admin_fragment_setup_kb,
    admin_main_kb,
    admin_order_action_kb,
    admin_settings_kb,
    admin_topup_action_kb,
    cancel_kb,
)
from bot.services import ExcelService, FragmentResultError, FragmentService, format_uzs
from bot.states import AdminState

logger = logging.getLogger(__name__)
router = Router(name="admin")


class AdminOnlyMiddleware(BaseMiddleware):
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg

    async def __call__(self, handler, event: TelegramObject, data: dict):
        user = data.get("event_from_user")
        if user is None or user.id not in self.cfg.admin_ids:
            if isinstance(event, CallbackQuery):
                await event.answer("⛔ Ruxsat yo'q!", show_alert=True)
            return None
        return await handler(event, data)


# ----------------------------------------------------------------------
# Admin Entry & Navigation
# ----------------------------------------------------------------------
@router.message(Command("admin"))
@router.message(F.text == "🛠 Admin Panel")
async def msg_admin_panel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🛠 <b>Admin Boshqaruv Paneli</b>\n\nKerakli bo'limni tanlang:",
        reply_markup=admin_main_kb(),
    )


@router.callback_query(F.data == "adm:home")
async def cb_admin_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if callback.message is None:
        return
    await callback.message.edit_text(
        "🛠 <b>Admin Boshqaruv Paneli</b>\n\nKerakli bo'limni tanlang:",
        reply_markup=admin_main_kb(),
    )


# ----------------------------------------------------------------------
# Statistics & Fragment Wallet
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:stats")
async def cb_admin_stats(callback: CallbackQuery, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    st = await repo.get_stats()
    await callback.message.answer(
        f"📊 <b>Bot Statistikasi</b>\n\n"
        f"👥 Jami foydalanuvchilar: <b>{st['total_users']}</b>\n"
        f"💰 Foydalanuvchilar jami balansi: <b>{format_uzs(st['total_balance_uzs'])}</b>\n"
        f"✅ Bajarilgan buyurtmalar: <b>{st['completed_orders']}</b>\n"
        f"🕒 Kutilayotgan buyurtmalar: <b>{st['pending_orders']}</b>\n"
        f"📈 Bugungi savdo: <b>{format_uzs(st['today_revenue_uzs'])}</b>\n"
        f"💵 Umumiy savdo: <b>{format_uzs(st['total_revenue_uzs'])}</b>\n"
        f"💳 Tasdiqlangan to'ldirishlar: <b>{format_uzs(st['approved_topups_uzs'])}</b>\n"
        f"⏳ Kutilayotgan cheklar: <b>{st['pending_topups']}</b>"
    )


async def _send_excel_report(message: Message, excel: ExcelService) -> None:
    await excel.sync()
    export_path = await excel.export_fresh_copy()
    try:
        await message.answer_document(
            document=FSInputFile(export_path, filename="users_stars.xlsx"),
            caption=(
                "📊 <b>Bot Excel hisoboti (faqat admin uchun)</b>\n\n"
                "• <b>Akkountlar</b> — botga kirgan barcha foydalanuvchilar va jami olgan Stars\n"
                "• <b>Stars Xaridlar</b> — har bir xaridda nechta yulduz va necha so'mga olingani\n"
                "• <b>Barcha Buyurtmalar</b> — Stars, Premium, Gifts, Username va +888 buyurtmalari"
            ),
        )
    finally:
        if export_path.exists():
            try:
                export_path.unlink()
            except OSError:
                pass


@router.message(Command("excel"))
async def cmd_admin_export_excel(message: Message, excel: ExcelService) -> None:
    await _send_excel_report(message, excel)


@router.callback_query(F.data == "adm:export_excel")
async def cb_admin_export_excel(callback: CallbackQuery, excel: ExcelService) -> None:
    await callback.answer("Excel tayyorlanmoqda...")
    if callback.message is None:
        return
    await _send_excel_report(callback.message, excel)


@router.callback_query(F.data == "adm:wallet")
async def cb_admin_wallet(callback: CallbackQuery, fragment: FragmentService) -> None:
    await callback.answer()
    if callback.message is None:
        return
    if not fragment.is_ready:
        await callback.message.answer(
            f"⚠️ <b>Fragment ulanmagan!</b>\n\n<code>{html.escape(fragment.init_error or '')}</code>"
        )
        return
    try:
        wallet = await fragment.get_wallet()
        usdt = f"{wallet.usdt_balance} USDT" if wallet.usdt_balance is not None else "Noma'lum"
        await callback.message.answer(
            f"💼 <b>Fragment TON Hamyoni</b>\n\n"
            f"📍 Manzil: <code>{html.escape(wallet.address)}</code>\n"
            f"📡 Holati: <b>{html.escape(wallet.state)}</b>\n"
            f"💎 GRAM (TON): <b>{wallet.gram_balance} TON</b>\n"
            f"💵 USDT (TON): <b>{usdt}</b>"
        )
    except FragmentResultError as exc:
        await callback.message.answer(f"❌ Hamyonni tekshirishda xato:\n<code>{html.escape(exc.technical)}</code>")


@router.callback_query(F.data == "adm:frag_history")
async def cb_admin_frag_history(callback: CallbackQuery, fragment: FragmentService) -> None:
    await callback.answer()
    if callback.message is None:
        return
    if not fragment.is_ready:
        await callback.message.answer("⚠️ Fragment ulanmagan.")
        return
    try:
        hist = await fragment.get_recent_fragment_history()
        lines = ["🧾 <b>Fragment oxirgi tranzaksiyalar:</b>\n\n<b>⭐ Stars:</b>"]
        for s in hist["stars"][:5]:
            lines.append(f"• {s}")
        lines.append("\n<b>💎 Premium:</b>")
        for p in hist["premium"][:5]:
            lines.append(f"• {p}")
        await callback.message.answer("\n".join(lines)[:4000])
    except FragmentResultError as exc:
        await callback.message.answer(f"❌ Tarixni olishda xato: <code>{html.escape(exc.technical)}</code>")


# ----------------------------------------------------------------------
# Fragment Connection & Setup Wizard
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:frag_setup")
async def cb_admin_frag_setup(
    callback: CallbackQuery,
    repo: Repository,
    cfg: Settings,
    fragment: FragmentService,
) -> None:
    await callback.answer()
    if callback.message is None:
        return
    s = await repo.get_all_settings()
    has_seed = "✅ Kiritilgan" if (cfg.fragment_seed or s.get("fragment_seed")) else "❌ Kiritilmagan"
    has_key = "✅ Kiritilgan" if (cfg.fragment_api_key or s.get("fragment_api_key")) else "❌ Kiritilmagan"
    has_cookies = "✅ Kiritilgan" if (cfg.fragment_cookies or s.get("fragment_cookies")) else "❌ Kiritilmagan"
    wallet_ver = s.get("fragment_wallet_version") or cfg.fragment_wallet_version
    conn_status = "🟢 Ulangan (Avtomatik sotuv faol)" if fragment.is_ready else "🟡 Ulanmagan (Faqat katalog qidiruvi faol)"

    await callback.message.edit_text(
        f"🔌 <b>Fragment.com ulanish holati</b>\n\n"
        f"📡 Holat: <b>{conn_status}</b>\n"
        f"🔑 Seed ibora: <b>{has_seed}</b>\n"
        f"🗝 API Key (tonapi): <b>{has_key}</b>\n"
        f"🍪 Cookies: <b>{has_cookies}</b>\n"
        f"🪪 Wallet versiya: <b>{html.escape(wallet_ver)}</b>\n\n"
        f"<i>Xavfsizlik uchun faqat botga ajratilgan TON hamyon ishlating. Kiritilgan maxfiy xabarlar chatdan avtomatik o'chiriladi.</i>",
        reply_markup=admin_fragment_setup_kb(),
    )


@router.callback_query(F.data.startswith("adm:frag_set:"))
async def cb_admin_frag_set_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    key = callback.data.split(":")[-1]
    prompts = {
        "fragment_seed": "🔑 12 yoki 24 so'zli TON hamyon <b>seed iborasini</b> yuboring (xabar darhol o'chiriladi):",
        "fragment_api_key": "🗝 <b>tonconsole.com (tonapi)</b> yoki <b>toncenter</b> API kalitini yuboring:",
        "fragment_cookies": (
            "🍪 Fragment.com cookie'larini JSON formatda yuboring:\n"
            '<code>{"stel_token": "...", "stel_ton_token": "...", "stel_ssid": "...", "stel_dt": "..."}</code>'
        ),
        "fragment_wallet_version": "🪪 Wallet versiyasini yozing: <code>V5R1</code>, <code>V4R2</code>, <code>TG</code>, <code>HighloadV2</code>:",
    }
    await state.update_data(frag_cred_key=key)
    await state.set_state(AdminState.editing_fragment_cred)
    await callback.message.answer(prompts.get(key, "Qiymatni kiriting:"), reply_markup=cancel_kb("adm:frag_setup"))


@router.message(AdminState.editing_fragment_cred)
async def msg_admin_frag_set_save(
    message: Message,
    state: FSMContext,
    repo: Repository,
    fragment: FragmentService,
) -> None:
    data = await state.get_data()
    key = str(data.get("frag_cred_key", ""))
    val = (message.text or "").strip()
    if not val:
        await message.answer("❌ Bo'sh qiymat kiritish mumkin emas.")
        return

    # Delete sensitive message from chat history
    if key in {"fragment_seed", "fragment_api_key", "fragment_cookies"}:
        try:
            await message.delete()
        except Exception:
            pass

    await repo.set_setting(key, val)
    await state.clear()
    ok, status_msg = await fragment.reload()
    badge = "✅" if ok else "ℹ️"
    await message.answer(
        f"✅ <code>{key}</code> saqlandi.\n{badge} {html.escape(status_msg)}",
        reply_markup=admin_fragment_setup_kb(),
    )


@router.callback_query(F.data == "adm:frag_reconnect")
async def cb_admin_frag_reconnect(callback: CallbackQuery, fragment: FragmentService) -> None:
    await callback.answer("Tekshirilmoqda...")
    if callback.message is None:
        return
    ok, status_msg = await fragment.reload()
    badge = "🟢" if ok else "🔴"
    await callback.message.answer(
        f"{badge} <b>Fragment ulanish natijasi:</b>\n<code>{html.escape(status_msg)}</code>",
        reply_markup=admin_fragment_setup_kb(),
    )


# ----------------------------------------------------------------------
# Top-up Approvals
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:topups")
async def cb_admin_pending_topups(callback: CallbackQuery, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    items = await repo.get_pending_topups(limit=10)
    if not items:
        await callback.message.answer("✅ Kutilayotgan to'lov cheklari yo'q.")
        return
    for t in items:
        uname = f"@{t['username']}" if t.get("username") else html.escape(t["full_name"])
        text = (
            f"💳 <b>Chek #{t['id']}</b>\n"
            f"👤 {uname} (<code>{t['user_id']}</code>)\n"
            f"💵 Summa: <b>{format_uzs(t['amount_uzs'])}</b>\n"
            f"🕒 Sana: {t['created_at']}"
        )
        if t.get("receipt_file_id"):
            try:
                await callback.message.answer_photo(
                    photo=t["receipt_file_id"],
                    caption=text,
                    reply_markup=admin_topup_action_kb(int(t["id"])),
                )
                continue
            except Exception:
                pass
        await callback.message.answer(text, reply_markup=admin_topup_action_kb(int(t["id"])))


@router.callback_query(F.data.startswith("adm:topup_ok:"))
async def cb_admin_topup_approve(callback: CallbackQuery, repo: Repository, excel: ExcelService) -> None:
    if callback.data is None or callback.message is None:
        return
    topup_id = int(callback.data.split(":")[-1])
    topup = await repo.approve_topup(topup_id, callback.from_user.id)
    if not topup:
        await callback.answer("Bu chek allaqachon ko'rib chiqilgan!", show_alert=True)
        return

    await excel.sync()
    await callback.answer("Tasdiqlandi!")
    suffix = f"\n\n✅ <b>Tasdiqlandi</b> (Admin: <code>{callback.from_user.id}</code>)"
    if callback.message.caption is not None:
        await callback.message.edit_caption(caption=callback.message.caption + suffix, reply_markup=None)
    else:
        await callback.message.edit_text(text=(callback.message.text or "") + suffix, reply_markup=None)

    try:
        await callback.bot.send_message(
            int(topup["user_id"]),
            f"✅ <b>Hisobingiz to'ldirildi!</b>\n\n"
            f"🆔 Chek: <b>#{topup_id}</b>\n"
            f"💰 Qo'shilgan summa: <b>{format_uzs(topup['amount_uzs'])}</b>",
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("adm:topup_no:"))
async def cb_admin_topup_reject(callback: CallbackQuery, repo: Repository) -> None:
    if callback.data is None or callback.message is None:
        return
    topup_id = int(callback.data.split(":")[-1])
    topup = await repo.reject_topup(topup_id, callback.from_user.id, note="Rejected by admin")
    if not topup:
        await callback.answer("Bu chek allaqachon ko'rib chiqilgan!", show_alert=True)
        return

    await callback.answer("Rad etildi!")
    suffix = f"\n\n❌ <b>Rad etildi</b> (Admin: <code>{callback.from_user.id}</code>)"
    if callback.message.caption is not None:
        await callback.message.edit_caption(caption=callback.message.caption + suffix, reply_markup=None)
    else:
        await callback.message.edit_text(text=(callback.message.text or "") + suffix, reply_markup=None)

    try:
        await callback.bot.send_message(
            int(topup["user_id"]),
            f"❌ <b>To'lov chekingiz (#{topup_id}) rad etildi.</b>\n"
            f"Sababini bilish uchun qo'llab-quvvatlash operatoriga murojaat qiling.",
        )
    except Exception:
        pass


# ----------------------------------------------------------------------
# Manual Marketplace Orders (Usernames / +888 Numbers / NFT Gifts)
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:orders")
async def cb_admin_pending_orders(callback: CallbackQuery, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    orders = await repo.get_pending_manual_orders(limit=15)
    if not orders:
        await callback.message.answer("✅ Kutilayotgan qo'lda bajariladigan buyurtmalar yo'q.")
        return
    for o in orders:
        uname = f"@{o['username']}" if o.get("username") else html.escape(o["full_name"])
        await callback.message.answer(
            f"📦 <b>Buyurtma #{o['id']}</b>\n"
            f"🔖 Turi: <b>{o['order_type'].upper()}</b>\n"
            f"🏷 Lot: <b>{html.escape(str(o['target']))}</b>\n"
            f"👤 Xaridor: {uname} (<code>{o['user_id']}</code>)\n"
            f"💵 Summa: <b>{format_uzs(o['price_uzs'])}</b>\n"
            f"📝 Tafsilot: <code>{html.escape(str(o.get('details') or ''))}</code>",
            reply_markup=admin_order_action_kb(int(o["id"])),
        )


@router.callback_query(F.data.startswith("adm:ord_ok:"))
async def cb_admin_order_complete(callback: CallbackQuery, repo: Repository, excel: ExcelService) -> None:
    if callback.data is None or callback.message is None:
        return
    order_id = int(callback.data.split(":")[-1])
    order = await repo.get_order(order_id)
    if not order or order["status"] != "pending":
        await callback.answer("Buyurtma allaqachon yopilgan!", show_alert=True)
        return

    await repo.update_order(order_id, status="completed")
    await excel.sync()
    await callback.answer("Bajarildi deb belgilandi!")
    await callback.message.edit_text(
        (callback.message.text or "") + f"\n\n✅ <b>Bajarildi</b> (Admin: <code>{callback.from_user.id}</code>)",
        reply_markup=None,
    )
    try:
        await callback.bot.send_message(
            int(order["user_id"]),
            f"🎉 <b>Buyurtmangiz #{order_id} bajarildi!</b>\n"
            f"🏷 Lot: <b>{html.escape(str(order['target']))}</b>",
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("adm:ord_refund:"))
async def cb_admin_order_refund(callback: CallbackQuery, repo: Repository, excel: ExcelService) -> None:
    if callback.data is None or callback.message is None:
        return
    order_id = int(callback.data.split(":")[-1])
    order = await repo.get_order(order_id)
    if not order or order["status"] != "pending":
        await callback.answer("Buyurtma allaqachon yopilgan!", show_alert=True)
        return

    if int(order["price_uzs"]) > 0:
        await repo.credit_balance(int(order["user_id"]), int(order["price_uzs"]), revert_spent=True)
    await repo.update_order(order_id, status="refunded", details="Refunded by admin")
    await excel.sync()
    await callback.answer("Bekor qilindi va mablag' qaytarildi!")
    await callback.message.edit_text(
        (callback.message.text or "") + f"\n\n↩️ <b>Bekor qilindi & Qaytarildi</b>",
        reply_markup=None,
    )
    try:
        await callback.bot.send_message(
            int(order["user_id"]),
            f"↩️ <b>Buyurtmangiz #{order_id} bekor qilindi.</b>\n"
            f"💰 <b>{format_uzs(order['price_uzs'])}</b> balansingizga qaytarildi.",
        )
    except Exception:
        pass


# ----------------------------------------------------------------------
# Settings Management
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:settings")
async def cb_admin_settings(callback: CallbackQuery, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    s = await repo.get_all_settings()
    await callback.message.edit_text(
        f"⚙️ <b>Joriy narx va karta sozlamalari</b>\n\n"
        f"💱 TON kursi: <b>{s.get('ton_uzs_rate')} so'm</b>\n"
        f"📈 Ustama foiz: <b>{s.get('markup_percent')}%</b>\n"
        f"⭐ 1 Star narxi (USD): <b>${s.get('stars_usd_price')}</b>\n"
        f"💵 USD kursi: <b>{s.get('usd_uzs_rate')} so'm</b>\n"
        f"💳 Karta: <code>{html.escape(s.get('card_number', ''))}</code>\n"
        f"👤 Karta egasi: <b>{html.escape(s.get('card_holder', ''))}</b>\n"
        f"🔻 Min. to'ldirish: <b>{s.get('min_topup_uzs')} so'm</b>\n"
        f"🎁 Referal bonus: <b>{s.get('referral_bonus_uzs')} so'm</b>\n\n"
        f"O'zgartirish uchun kerakli tugmani bosing:",
        reply_markup=admin_settings_kb(),
    )


@router.callback_query(F.data.startswith("adm:set:"))
async def cb_admin_set_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None or callback.data is None:
        return
    key = callback.data.split(":")[-1]
    await state.update_data(editing_setting_key=key)
    await state.set_state(AdminState.editing_setting)
    await callback.message.answer(
        f"✏️ <code>{key}</code> uchun yangi qiymatni kiriting:",
        reply_markup=cancel_kb("adm:home"),
    )


@router.message(AdminState.editing_setting)
async def msg_admin_set_save(message: Message, state: FSMContext, repo: Repository) -> None:
    data = await state.get_data()
    key = str(data.get("editing_setting_key", ""))
    val = (message.text or "").strip()
    if not val:
        await message.answer("❌ Bo'sh qiymat kiritish mumkin emas.")
        return

    numeric_keys = {"ton_uzs_rate", "markup_percent", "stars_usd_price", "usd_uzs_rate", "min_topup_uzs", "referral_bonus_uzs"}
    if key in numeric_keys:
        try:
            float(val.replace(",", "."))
            val = val.replace(",", ".")
        except ValueError:
            await message.answer("❌ Bu sozlama uchun son kiriting.")
            return

    await repo.set_setting(key, val)
    await state.clear()
    await message.answer(
        f"✅ <code>{key}</code> yangilandi → <b>{html.escape(val)}</b>",
        reply_markup=admin_main_kb(),
    )


# ----------------------------------------------------------------------
# Promo Code Creation
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:promo")
async def cb_admin_promo_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.set_state(AdminState.creating_promo)
    await callback.message.answer(
        "🎟 Yangi promokod yaratish uchun quyidagi formatda yuboring:\n"
        "<code>KOD BONUS_SUMMA MAX_FOYDALANISH</code>\n\n"
        "Masalan: <code>BONUS5000 5000 100</code>",
        reply_markup=cancel_kb("adm:home"),
    )


@router.message(AdminState.creating_promo)
async def msg_admin_promo_save(message: Message, state: FSMContext, repo: Repository) -> None:
    parts = (message.text or "").strip().split()
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("❌ Format noto'g'ri. Namuna: <code>BONUS5000 5000 100</code>")
        return
    code, bonus, max_uses = parts[0].upper(), int(parts[1]), int(parts[2])
    await repo.create_promo_code(code, bonus, max_uses)
    await state.clear()
    await message.answer(
        f"✅ Promokod yaratildi!\n🎟 Kod: <code>{html.escape(code)}</code>\n"
        f"💰 Bonus: <b>{format_uzs(bonus)}</b>\n🔢 Limit: <b>{max_uses} ta</b>",
        reply_markup=admin_main_kb(),
    )


# ----------------------------------------------------------------------
# User Balance Adjustment
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:user_bal")
async def cb_admin_user_bal(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.set_state(AdminState.finding_user)
    await callback.message.answer(
        "👤 Foydalanuvchining <b>Telegram ID</b> raqami yoki <code>@username</code> ini kiriting:",
        reply_markup=cancel_kb("adm:home"),
    )


@router.message(AdminState.finding_user)
async def msg_admin_find_user(message: Message, state: FSMContext, repo: Repository) -> None:
    raw = (message.text or "").strip()
    user = await repo.get_user(int(raw)) if raw.isdigit() else await repo.get_user_by_username(raw)
    if not user:
        await message.answer("❌ Bunday foydalanuvchi topilmadi.")
        return
    await state.update_data(target_user_id=user["tg_id"])
    await state.set_state(AdminState.adjusting_balance)
    await message.answer(
        f"👤 Topildi: <b>{html.escape(user['full_name'])}</b> (<code>{user['tg_id']}</code>)\n"
        f"💰 Joriy balans: <b>{format_uzs(user['balance_uzs'])}</b>\n\n"
        f"Qo'shish uchun <code>+50000</code>, ayirish uchun <code>-10000</code> yozing:",
        reply_markup=cancel_kb("adm:home"),
    )


@router.message(AdminState.adjusting_balance)
async def msg_admin_adjust_bal(message: Message, state: FSMContext, repo: Repository, excel: ExcelService) -> None:
    raw = (message.text or "").strip().replace(" ", "")
    try:
        delta = int(raw)
    except ValueError:
        await message.answer("❌ Namuna: <code>+50000</code> yoki <code>-10000</code>")
        return
    data = await state.get_data()
    uid = int(data["target_user_id"])
    if delta > 0:
        await repo.credit_balance(uid, delta)
    elif delta < 0:
        ok = await repo.deduct_balance(uid, abs(delta))
        if not ok:
            await message.answer("❌ Foydalanuvchi balansida buncha mablag' yo'q.")
            return
    user = await repo.get_user(uid)
    await excel.sync()
    await state.clear()
    await message.answer(
        f"✅ Balans yangilandi!\n👤 ID: <code>{uid}</code>\n"
        f"💰 Yangi balans: <b>{format_uzs(user['balance_uzs'] if user else 0)}</b>",
        reply_markup=admin_main_kb(),
    )


# ----------------------------------------------------------------------
# Broadcast
# ----------------------------------------------------------------------
@router.callback_query(F.data == "adm:broadcast")
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.set_state(AdminState.broadcasting)
    await callback.message.answer(
        "📢 Barcha foydalanuvchilarga yuboriladigan xabarni (matn yoki rasm) yuboring:",
        reply_markup=cancel_kb("adm:home"),
    )


@router.message(AdminState.broadcasting)
async def msg_admin_broadcast_send(message: Message, state: FSMContext, repo: Repository) -> None:
    await state.clear()
    user_ids = await repo.get_all_user_ids()
    status_msg = await message.answer(f"⏳ Tarqatish boshlandi ({len(user_ids)} ta foydalanuvchi)...")
    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await message.copy_to(chat_id=uid)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    await status_msg.edit_text(
        f"📢 <b>Tarqatish yakunlandi!</b>\n\n✅ Yuborildi: <b>{sent}</b>\n❌ Yetmadi: <b>{failed}</b>",
        reply_markup=admin_main_kb(),
    )
