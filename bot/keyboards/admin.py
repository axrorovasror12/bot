from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def admin_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stats"),
                InlineKeyboardButton(text="💼 Fragment Hamyon", callback_data="adm:wallet"),
            ],
            [
                InlineKeyboardButton(text="🔌 Fragment ulash / Holati", callback_data="adm:frag_setup"),
                InlineKeyboardButton(text="🧾 Fragment tarixi", callback_data="adm:frag_history"),
            ],
            [
                InlineKeyboardButton(text="💳 Kutilayotgan to'lovlar", callback_data="adm:topups"),
                InlineKeyboardButton(text="📦 Qo'lda bajariladigan buyurtmalar", callback_data="adm:orders"),
            ],
            [
                InlineKeyboardButton(text="⚙️ Narx & Karta sozlamalari", callback_data="adm:settings"),
                InlineKeyboardButton(text="🎟 Promokod yaratish", callback_data="adm:promo"),
            ],
            [
                InlineKeyboardButton(text="👤 Foydalanuvchi balansi", callback_data="adm:user_bal"),
                InlineKeyboardButton(text="📢 Xabar tarqatish", callback_data="adm:broadcast"),
            ],
            [
                InlineKeyboardButton(text="📥 Excel (XLSX) yuklash", callback_data="adm:export_excel"),
            ],
        ]
    )


def admin_fragment_setup_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔑 Seed ibora kiritish", callback_data="adm:frag_set:fragment_seed"),
                InlineKeyboardButton(text="🗝 API Key kiritish", callback_data="adm:frag_set:fragment_api_key"),
            ],
            [
                InlineKeyboardButton(text="🍪 Cookies (JSON) kiritish", callback_data="adm:frag_set:fragment_cookies"),
                InlineKeyboardButton(text="🪪 Wallet versiya (V5R1/V4R2)", callback_data="adm:frag_set:fragment_wallet_version"),
            ],
            [
                InlineKeyboardButton(text="🔄 Fragmentni ulash / Tekshirish", callback_data="adm:frag_reconnect"),
            ],
            [
                InlineKeyboardButton(text="🔙 Admin menyu", callback_data="adm:home"),
            ],
        ]
    )


def admin_settings_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    items = [
        ("💱 TON kursi (UZS)", "ton_uzs_rate"),
        ("📈 Ustama foiz (%)", "markup_percent"),
        ("⭐ 1 Star narxi (USD)", "stars_usd_price"),
        ("💵 USD kursi (UZS)", "usd_uzs_rate"),
        ("💳 Karta raqami", "card_number"),
        ("👤 Karta egasi", "card_holder"),
        ("🔻 Min. to'ldirish (UZS)", "min_topup_uzs"),
        ("🎁 Referal bonus (UZS)", "referral_bonus_uzs"),
    ]
    for label, key in items:
        builder.button(text=label, callback_data=f"adm:set:{key}")
    builder.adjust(2)
    builder.row(InlineKeyboardButton(text="🔙 Admin menyu", callback_data="adm:home"))
    return builder.as_markup()


def admin_topup_action_kb(topup_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"adm:topup_ok:{topup_id}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"adm:topup_no:{topup_id}"),
            ]
        ]
    )


def admin_order_action_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Bajarildi (Completed)", callback_data=f"adm:ord_ok:{order_id}"),
                InlineKeyboardButton(text="↩️ Bekor & Qaytarish", callback_data=f"adm:ord_refund:{order_id}"),
            ]
        ]
    )
