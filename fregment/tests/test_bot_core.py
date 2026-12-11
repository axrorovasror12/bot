from __future__ import annotations

from decimal import Decimal
import pytest

from bot.config import Settings
from bot.database import Database, Repository
from bot.services.pricing_service import PricingService, format_uzs


@pytest.mark.asyncio
async def test_user_referral_and_atomic_balance() -> None:
    db = Database(":memory:")
    conn = await db.connect()
    try:
        repo = Repository(conn)
        cfg = Settings(bot_token="test", admin_ids=[1], default_referral_bonus_uzs=3000)
        await repo.seed_default_settings(cfg)

        inviter, is_new_1 = await repo.ensure_user(100, "inviter", "Inviter User")
        assert is_new_1 is True
        assert inviter["balance_uzs"] == 0

        invited, is_new_2 = await repo.ensure_user(
            200,
            "invited",
            "Invited User",
            referrer_id=100,
            referral_bonus_uzs=3000,
        )
        assert is_new_2 is True
        assert invited["referrer_id"] == 100

        inviter_after = await repo.get_user(100)
        assert inviter_after is not None
        assert inviter_after["balance_uzs"] == 3000
        assert inviter_after["referral_count"] == 1

        # Atomic deduction should fail if amount exceeds balance
        assert await repo.deduct_balance(100, 5000) is False
        assert await repo.deduct_balance(100, 2000) is True
        inviter_after = await repo.get_user(100)
        assert inviter_after is not None
        assert inviter_after["balance_uzs"] == 1000
        assert inviter_after["total_spent_uzs"] == 2000

        # Refund reverts spent and restores balance
        await repo.credit_balance(100, 2000, revert_spent=True)
        inviter_after = await repo.get_user(100)
        assert inviter_after is not None
        assert inviter_after["balance_uzs"] == 3000
        assert inviter_after["total_spent_uzs"] == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_topup_approval_and_promo_redemption() -> None:
    db = Database(":memory:")
    conn = await db.connect()
    try:
        repo = Repository(conn)
        await repo.ensure_user(555, "buyer", "Buyer")

        topup_id = await repo.create_topup(555, 100_000, "card", "file_123")
        approved = await repo.approve_topup(topup_id, admin_id=1)
        assert approved is not None
        # Second approval attempt must be rejected (idempotency)
        assert await repo.approve_topup(topup_id, admin_id=1) is None

        user = await repo.get_user(555)
        assert user is not None
        assert user["balance_uzs"] == 100_000

        await repo.create_promo_code("PRO2026", 5000, max_uses=2)
        ok, _, bonus = await repo.redeem_promo_code("pro2026", 555)
        assert ok is True
        assert bonus == 5000

        # Same user cannot redeem twice
        ok_again, _, _ = await repo.redeem_promo_code("PRO2026", 555)
        assert ok_again is False

        user = await repo.get_user(555)
        assert user is not None
        assert user["balance_uzs"] == 105_000
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_pricing_service_and_formatting() -> None:
    db = Database(":memory:")
    conn = await db.connect()
    try:
        repo = Repository(conn)
        cfg = Settings(
            bot_token="test",
            default_ton_uzs_rate=50_000.0,
            default_markup_percent=10.0,
        )
        await repo.seed_default_settings(cfg)
        pricing = PricingService(repo)

        quote = await pricing.quote_from_ton(Decimal("2.0"))
        # 2.0 * 50,000 * 1.10 = 110,000
        assert quote.price_uzs == 110_000
        assert format_uzs(quote.price_uzs) == "110 000 so'm"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_fragment_service_resolves_db_credentials() -> None:
    from bot.services import FragmentService

    db = Database(":memory:")
    conn = await db.connect()
    try:
        repo = Repository(conn)
        cfg = Settings(bot_token="test")
        await repo.seed_default_settings(cfg)
        await repo.set_setting("fragment_api_key", "test_key_123")
        await repo.set_setting("fragment_wallet_version", "V4R2")

        svc = FragmentService(cfg, repo)
        creds = await svc._resolve_credentials()
        assert creds["api_key"] == "test_key_123"
        assert creds["wallet_version"] == "V4R2"
        await svc.start()
        # Seed and cookies are still empty, so authenticated client remains unready with clear error
        assert svc.is_ready is False
        assert svc.init_error is not None
        await svc.close()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_menu_navigation_escapes_active_fsm_state() -> None:
    from datetime import datetime, timezone
    from pathlib import Path
    import tempfile
    from aiogram import Bot, Dispatcher
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage
    from aiogram.types import Chat, Message, Update, User
    from bot.handlers import register_routers
    from bot.services.music_service import DownloadedMedia, YouTubeTrack
    from bot.states import BuyStarsState

    class FakeMusicService:
        async def search(self, query: str, limit: int = 1):
            assert limit == 1
            return [
                YouTubeTrack(
                    video_id="vid1",
                    title=f"{query} Official",
                    channel="Singer",
                    duration_sec=190,
                    duration_text="3:10",
                    url="https://www.youtube.com/watch?v=vid1",
                )
            ]

        async def download_voice(self, url_or_id: str):
            td = Path(tempfile.mkdtemp(prefix="testvoice_"))
            fp = td / "a.ogg"
            fp.write_bytes(b"ogg")
            return DownloadedMedia(file_path=fp, temp_dir=td, title="Konsta Havo Official", duration=190)

        async def download_video(self, url_or_id: str):
            td = Path(tempfile.mkdtemp(prefix="testvid_"))
            fp = td / "a.mp4"
            fp.write_bytes(b"mp4")
            return DownloadedMedia(
                file_path=fp, temp_dir=td, title="Konsta Havo Official", duration=190, width=1280, height=720
            )

    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)
    cfg = Settings(bot_token="123:test", admin_ids=[1])
    register_routers(dp, cfg)

    bot = Bot("123:test")
    key = StorageKey(bot_id=123, chat_id=1, user_id=1)
    await storage.set_state(key, BuyStarsState.entering_username)

    called: list[str] = []
    sent_media: list[str] = []

    class FakeSentMsg:
        async def edit_text(self, text: str, **kwargs):
            called.append(text)
            return self

        async def delete(self):
            return True

    async def fake_answer(self: Message, text: str, **kwargs):
        called.append(text)
        return FakeSentMsg()

    async def fake_voice(self: Message, **kwargs):
        sent_media.append("voice")
        return self

    async def fake_video(self: Message, **kwargs):
        sent_media.append("video")
        return self

    orig_answer = Message.answer
    orig_voice = Message.answer_voice
    orig_video = Message.answer_video
    Message.answer = fake_answer  # type: ignore[method-assign]
    Message.answer_voice = fake_voice  # type: ignore[method-assign]
    Message.answer_video = fake_video  # type: ignore[method-assign]
    try:
        db = Database(":memory:")
        conn = await db.connect()
        repo = Repository(conn)
        await repo.seed_default_settings(cfg)
        from bot.services import FragmentService, GiftService, PricingService

        frag = FragmentService(cfg, repo)
        pricing = PricingService(repo)
        gifts = GiftService(bot)

        msg = Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=1, type="private"),
            from_user=User(id=1, is_bot=False, first_name="Tester"),
            text="💳 Hisobni to'ldirish",
        )
        await dp.feed_update(
            bot,
            Update(update_id=1, message=msg),
            cfg=cfg,
            repo=repo,
            fragment=frag,
            pricing=pricing,
            gift_service=gifts,
            music_service=FakeMusicService(),
        )
        assert any("Hisobni to'ldirish" in t for t in called)
        assert await storage.get_state(key) is None

        # Plain text with no active FSM state fetches top 1 match and sends voice + video
        called.clear()
        sent_media.clear()
        msg2 = Message(
            message_id=2,
            date=datetime.now(timezone.utc),
            chat=Chat(id=1, type="private"),
            from_user=User(id=1, is_bot=False, first_name="Tester"),
            text="Konsta Havo",
        )
        await dp.feed_update(
            bot,
            Update(update_id=2, message=msg2),
            cfg=cfg,
            repo=repo,
            fragment=frag,
            pricing=pricing,
            gift_service=gifts,
            music_service=FakeMusicService(),
        )
        assert sent_media == ["voice", "video"]

        await frag.close()
        await db.close()
    finally:
        Message.answer = orig_answer  # type: ignore[method-assign]
        Message.answer_voice = orig_voice  # type: ignore[method-assign]
        Message.answer_video = orig_video  # type: ignore[method-assign]
        await bot.session.close()


@pytest.mark.asyncio
async def test_music_search_and_format_helpers() -> None:
    from bot.handlers.music import _truncate_label
    from bot.services.music_service import YouTubeTrack, format_duration

    assert format_duration(217) == "3:37"
    assert format_duration(3665) == "1:01:05"
    assert format_duration(None) == "—"

    label = _truncate_label("Very Long Song Title " * 5, "3:37", max_len=40)
    assert len(label) <= 40
    assert label.endswith("(3:37)")

    track = YouTubeTrack(
        video_id="abc123",
        title="Test Song",
        channel="Test Channel",
        duration_sec=180,
        duration_text="3:00",
        url="https://www.youtube.com/watch?v=abc123",
    )
    restored = YouTubeTrack.from_dict(track.to_dict())
    assert restored == track
