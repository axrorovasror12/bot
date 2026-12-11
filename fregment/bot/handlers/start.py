from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.database.repository import Repository
from bot.keyboards import main_menu_kb, profile_kb
from bot.services import format_uzs

router = Router(name="start")
entry_router = Router(name="start_entry")


@entry_router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    repo: Repository,
    cfg: Settings,
) -> None:
    await state.clear()
    if message.from_user is None:
        return

    referrer_id: int | None = None
    if message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) == 2 and parts[1].startswith("ref_"):
            raw_ref = parts[1][4:]
            if raw_ref.isdigit():
                referrer_id = int(raw_ref)

    bonus = int(await repo.get_setting("referral_bonus_uzs", str(cfg.default_referral_bonus_uzs)))
    user, is_new = await repo.ensure_user(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
        referrer_id=referrer_id,
        referral_bonus_uzs=bonus,
    )

    if is_new and user.get("referrer_id"):
        try:
            await message.bot.send_message(
                int(user["referrer_id"]),
                f"🎉 Sizning taklif havolangiz orqali yangi foydalanuvchi qo'shildi!\n"
                f"💰 Hisobingizga <b>{format_uzs(bonus)}</b> bonus qo'shildi.",
            )
        except Exception:
            pass

    is_admin = message.from_user.id in cfg.admin_ids
    name = html.escape(message.from_user.full_name)
    text = (
        f"👋 Assalomu alaykum, <b>{name}</b>!\n\n"
        f"🚀 <b>Fragment Pro Market</b> botiga xush kelibsiz!\n\n"
        f"Bu yerda siz tez, ishonchli va qulay narxlarda xarid qilishingiz mumkin:\n"
        f"⭐ <b>Telegram Stars</b> (50 dan 10 000 000 gacha — avtomatik)\n"
        f"💎 <b>Telegram Premium</b> (3 / 6 / 12 oy — avtomatik)\n"
        f"🎁 <b>Telegram Gifts & Fragment NFT Gifts</b>\n"
        f"🏷 <b>Fragment Usernames</b> & 📱 <b>+888 Raqamlar</b>\n\n"
        f"💰 Joriy balansingiz: <b>{format_uzs(user['balance_uzs'])}</b>\n\n"
        f"Kerakli bo'limni tanlang 👇"
    )
    await message.answer(text, reply_markup=main_menu_kb(is_admin=is_admin))


@router.callback_query(F.data.in_({"nav:home", "nav:cancel"}))
async def cb_nav_home(
    callback: CallbackQuery,
    state: FSMContext,
    repo: Repository,
    cfg: Settings,
) -> None:
    await state.clear()
    await callback.answer()
    if callback.message is None:
        return
    is_admin = callback.from_user.id in cfg.admin_ids
    user = await repo.get_user(callback.from_user.id)
    balance = format_uzs(user["balance_uzs"]) if user else format_uzs(0)
    await callback.message.answer(
        f"🏠 Bosh menyu.\n💰 Balansingiz: <b>{balance}</b>",
        reply_markup=main_menu_kb(is_admin=is_admin),
    )


@entry_router.message(F.text == "👤 Profil & Buyurtmalar")
async def msg_profile(message: Message, state: FSMContext, repo: Repository) -> None:
    await state.clear()
    if message.from_user is None:
        return
    user, _ = await repo.ensure_user(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )
    me = await message.bot.get_me()
    bot_username = me.username or ""
    ref_link = f"https://t.me/{bot_username}?start=ref_{user['tg_id']}" if bot_username else "—"
    bonus = int(await repo.get_setting("referral_bonus_uzs", "2000"))

    text = (
        f"👤 <b>Shaxsiy kabinet</b>\n\n"
        f"🆔 ID: <code>{user['tg_id']}</code>\n"
        f"👤 Ism: <b>{html.escape(user['full_name'])}</b>\n"
        f"💰 Balans: <b>{format_uzs(user['balance_uzs'])}</b>\n"
        f"💸 Jami xaridlar: <b>{format_uzs(user['total_spent_uzs'])}</b>\n"
        f"👥 Taklif qilgan do'stlar: <b>{user['referral_count']} ta</b>\n\n"
        f"🔗 <b>Referal havolangiz</b> (har bir do'st uchun {format_uzs(bonus)}):\n"
        f"<code>{ref_link}</code>"
    )
    await message.answer(text, reply_markup=profile_kb(bot_username, int(user["tg_id"])))


@router.callback_query(F.data == "profile:orders")
async def cb_profile_orders(callback: CallbackQuery, repo: Repository) -> None:
    await callback.answer()
    if callback.message is None:
        return
    orders = await repo.get_user_orders(callback.from_user.id, limit=10)
    if not orders:
        await callback.message.answer("📭 Sizda hali buyurtmalar mavjud emas.")
        return

    status_map = {
        "completed": "✅ Bajarilgan",
        "processing": "⏳ Jarayonda",
        "pending": "🕒 Admin kutilmoqda",
        "refunded": "↩️ Qaytarilgan",
        "failed": "❌ Xato",
        "cancelled": "🚫 Bekor qilingan",
    }
    lines = ["📦 <b>Oxirgi 10 ta buyurtmangiz:</b>\n"]
    for o in orders:
        st = status_map.get(o["status"], o["status"])
        lines.append(
            f"• <b>#{o['id']}</b> | {o['order_type'].upper()} → <code>{html.escape(str(o['target']))}</code> "
            f"(x{o['quantity']}) — <b>{format_uzs(o['price_uzs'])}</b> [{st}]"
        )
    await callback.message.answer("\n".join(lines))


@entry_router.message(F.text == "🆘 Yordam")
async def msg_help(message: Message, state: FSMContext, cfg: Settings) -> None:
    await state.clear()
    channel_line = f"\n📢 Yangiliklar kanali: {cfg.channel_username}" if cfg.channel_username else ""
    await message.answer(
        f"🆘 <b>Yordam va Qo'llab-quvvatlash</b>\n\n"
        f"1️⃣ <b>Stars va Premium</b> to'lov tasdiqlangach 5–30 soniya ichida avtomatik tushadi.\n"
        f"2️⃣ <b>Username, +888 Raqam va NFT Gift</b> buyurtmalari Fragment orqali rasmiylashtiriladi.\n"
        f"3️⃣ Xarid qilishdan oldin Telegram hisobingizda <code>@username</code> o'rnatilganligiga ishonch hosil qiling.\n\n"
        f"👨‍💻 Operator: {cfg.support_username}{channel_line}"
    )
