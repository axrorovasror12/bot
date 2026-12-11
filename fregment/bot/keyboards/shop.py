from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def stars_packages_kb(packages: list[tuple[int, int]]) -> InlineKeyboardMarkup:
    """packages: list of (stars_amount, price_uzs)."""
    builder = InlineKeyboardBuilder()
    for stars, price_uzs in packages:
        price_str = f"{price_uzs:,}".replace(",", " ")
        builder.button(
            text=f"⭐ {stars:,} Stars — {price_str} so'm".replace(",", " "),
            callback_data=f"stars:pkg:{stars}",
        )
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(text="✏️ Boshqa miqdor (50 – 10 000 000)", callback_data="stars:custom")
    )
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home"))
    return builder.as_markup()


def premium_packages_kb(packages: list[tuple[int, int]]) -> InlineKeyboardMarkup:
    """packages: list of (months, price_uzs)."""
    builder = InlineKeyboardBuilder()
    labels = {3: "3 oylik", 6: "6 oylik", 12: "12 oylik (1 yil)"}
    for months, price_uzs in packages:
        price_str = f"{price_uzs:,}".replace(",", " ")
        title = labels.get(months, f"{months} oylik")
        builder.row(
            InlineKeyboardButton(
                text=f"💎 {title} — {price_str} so'm",
                callback_data=f"prem:pkg:{months}",
            )
        )
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home"))
    return builder.as_markup()


def confirm_order_kb(confirm_cb: str, cancel_cb: str = "nav:cancel") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash va sotib olish", callback_data=confirm_cb),
            ],
            [
                InlineKeyboardButton(text="❌ Bekor qilish", callback_data=cancel_cb),
            ],
        ]
    )


def gifts_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Tezkor Telegram Gifts (Avto-yuborish)", callback_data="gifts:bot_list:0")],
            [InlineKeyboardButton(text="💎 Fragment NFT Gifts (Katalog & Qidiruv)", callback_data="mkt:browse:gifts:sale")],
            [InlineKeyboardButton(text="🔍 Fragment Gift qidirish", callback_data="mkt:search:gifts")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home")],
        ]
    )


def gift_catalog_kb(
    items: list[tuple[str, str, int]],
    page: int,
    has_next: bool,
) -> InlineKeyboardMarkup:
    """items: list of (gift_id, label, price_uzs)."""
    builder = InlineKeyboardBuilder()
    for gift_id, label, price_uzs in items:
        price_str = f"{price_uzs:,}".replace(",", " ")
        builder.row(
            InlineKeyboardButton(
                text=f"{label} — {price_str} so'm",
                callback_data=f"gifts:buy_bot:{gift_id}",
            )
        )
    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"gifts:bot_list:{page - 1}"))
    if has_next:
        nav_row.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"gifts:bot_list:{page + 1}"))
    if nav_row:
        builder.row(*nav_row)
    builder.row(InlineKeyboardButton(text="🔙 Orqaga", callback_data="gifts:menu"))
    return builder.as_markup()


def marketplace_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🏷 Username'lar (Sotuvda)", callback_data="mkt:browse:usernames:sale"),
                InlineKeyboardButton(text="🔨 Username (Auksion)", callback_data="mkt:browse:usernames:auction"),
            ],
            [
                InlineKeyboardButton(text="📱 +888 Raqamlar (Sotuvda)", callback_data="mkt:browse:numbers:sale"),
                InlineKeyboardButton(text="🔨 +888 (Auksion)", callback_data="mkt:browse:numbers:auction"),
            ],
            [
                InlineKeyboardButton(text="🔍 Username qidirish", callback_data="mkt:search:usernames"),
                InlineKeyboardButton(text="🔍 +888 Raqam qidirish", callback_data="mkt:search:numbers"),
            ],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home")],
        ]
    )


def marketplace_items_kb(
    kind: str,
    listing_filter: str,
    items: list[tuple[int, str]],
    has_next: bool,
    page: int = 0,
) -> InlineKeyboardMarkup:
    """items: list of (index_in_cache, button_text)."""
    builder = InlineKeyboardBuilder()
    for idx, btn_text in items:
        builder.row(
            InlineKeyboardButton(
                text=btn_text,
                callback_data=f"mkt:select:{kind}:{idx}",
            )
        )
    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"mkt:page:{kind}:{listing_filter}:{page - 1}"))
    if has_next:
        nav_row.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"mkt:page:{kind}:{listing_filter}:{page + 1}"))
    if nav_row:
        builder.row(*nav_row)
    builder.row(
        InlineKeyboardButton(text="🔍 Qayta qidirish", callback_data=f"mkt:search:{kind}"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home"),
    )
    return builder.as_markup()


def profile_kb(bot_username: str, tg_id: int) -> InlineKeyboardMarkup:
    ref_link = f"https://t.me/{bot_username}?start=ref_{tg_id}" if bot_username else ""
    rows = [
        [InlineKeyboardButton(text="📦 Oxirgi buyurtmalarim", callback_data="profile:orders")],
        [InlineKeyboardButton(text="💳 Hisobni to'ldirish", callback_data="topup:start")],
    ]
    if ref_link:
        rows.append([InlineKeyboardButton(text="🔗 Do'stlarni taklif qilish", url=f"https://t.me/share/url?url={ref_link}")])
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def topup_amounts_kb() -> InlineKeyboardMarkup:
    amounts = [20000, 50000, 100000, 250000, 500000, 1000000]
    builder = InlineKeyboardBuilder()
    for amt in amounts:
        builder.button(
            text=f"{amt:,} so'm".replace(",", " "),
            callback_data=f"topup:amt:{amt}",
        )
    builder.adjust(2)
    builder.row(InlineKeyboardButton(text="✏️ Boshqa summa kiritish", callback_data="topup:custom"))
    builder.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home"))
    return builder.as_markup()


def topup_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📸 Chek yubordim / Yuborish", callback_data="topup:wait_receipt")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="nav:cancel")],
        ]
    )


def music_results_kb(items: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """items: list of (video_id, button_label)."""
    builder = InlineKeyboardBuilder()
    for video_id, label in items:
        builder.row(InlineKeyboardButton(text=label, callback_data=f"music:vid:{video_id}"))
    builder.row(
        InlineKeyboardButton(text="🔍 Boshqa qo'shiq qidirish", callback_data="music:search"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home"),
    )
    return builder.as_markup()
