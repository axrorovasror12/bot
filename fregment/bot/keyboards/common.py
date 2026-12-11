from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder


def main_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="⭐ Telegram Stars"),
        KeyboardButton(text="💎 Telegram Premium"),
    )
    builder.row(
        KeyboardButton(text="🎁 Sovg'alar (Gifts)"),
        KeyboardButton(text="🏷 Username & +888 Raqam"),
    )
    builder.row(
        KeyboardButton(text="🎵 Musiqa (YouTube)"),
        KeyboardButton(text="💳 Hisobni to'ldirish"),
    )
    builder.row(
        KeyboardButton(text="👤 Profil & Buyurtmalar"),
        KeyboardButton(text="🎟 Promokod"),
    )
    builder.row(
        KeyboardButton(text="🆘 Yordam"),
    )
    if is_admin:
        builder.row(KeyboardButton(text="🛠 Admin Panel"))
    return builder.as_markup(resize_keyboard=True)


def cancel_kb(callback_data: str = "nav:cancel") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data=callback_data)]]
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="nav:home")]]
    )
