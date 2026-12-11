from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class BuyStarsState(StatesGroup):
    entering_custom_amount = State()
    entering_username = State()
    confirming = State()


class BuyPremiumState(StatesGroup):
    entering_username = State()
    confirming = State()


class MarketplaceState(StatesGroup):
    entering_query = State()
    entering_gift_recipient = State()
    entering_gift_text = State()
    confirming_bot_gift = State()


class TopUpState(StatesGroup):
    entering_amount = State()
    uploading_receipt = State()


class PromoState(StatesGroup):
    entering_code = State()


class MusicState(StatesGroup):
    entering_query = State()


class AdminState(StatesGroup):
    editing_setting = State()
    editing_fragment_cred = State()
    broadcasting = State()
    finding_user = State()
    adjusting_balance = State()
    creating_promo = State()
