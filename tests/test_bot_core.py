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
async def test_excel_service_syncs_accounts_and_stars(tmp_path) -> None:
    from openpyxl import load_workbook
    from bot.services import ExcelService

    db = Database(":memory:")
    conn = await db.connect()
    try:
        repo = Repository(conn)
        await repo.ensure_user(101, "ali", "Ali Valiyev")
        await repo.ensure_user(202, None, "Anonim User")
        await repo.credit_balance(101, 500_000)

        assert await repo.deduct_balance(101, 150_000) is True
        ord1 = await repo.create_order(
            user_id=101,
            order_type="stars",
            target="@ali",
            quantity=500,
            price_uzs=150_000,
            cost_ton="3.1",
            status="processing",
        )
        await repo.update_order(ord1, status="completed", tx_id="tx_abc")

        # Refunded order should appear in Stars Xaridlar log, but NOT in completed Stars totals
        ord2 = await repo.create_order(
            user_id=101,
            order_type="stars",
            target="@nobody",
            quantity=100,
            price_uzs=30_000,
            status="refunded",
        )
        assert ord2 > ord1

        ord3 = await repo.create_order(
            user_id=202,
            order_type="premium",
            target="@anonim",
            quantity=3,
            price_uzs=180_000,
            status="completed",
        )
        assert ord3 > ord2

        excel_path = tmp_path / "users_stars.xlsx"
        excel = ExcelService(repo, excel_path)
        written = await excel.sync()
        assert written == excel_path
        assert excel_path.exists()

        wb = load_workbook(excel_path)
        assert wb.sheetnames == ["Akkountlar", "Stars Xaridlar", "Barcha Buyurtmalar"]

        ws_acc = wb["Akkountlar"]
        # Row 1: header, Row 2: user 101, Row 3: user 202, Row 4: JAMI
        assert ws_acc.cell(row=2, column=2).value == 101
        assert ws_acc.cell(row=2, column=3).value == "@ali"
        assert ws_acc.cell(row=2, column=6).value == 500  # Olgan Stars (jami)
        assert ws_acc.cell(row=2, column=7).value == 150_000  # Stars uchun sarflagan (so'm)
        assert ws_acc.cell(row=4, column=2).value == "JAMI"
        assert ws_acc.cell(row=4, column=6).value == 500
        assert ws_acc.cell(row=4, column=7).value == 150_000

        ws_stars = wb["Stars Xaridlar"]
        # Header + 2 stars orders + JAMI row = 4 rows
        assert ws_stars.max_row == 4
        assert ws_stars.cell(row=2, column=1).value == ord2
        assert ws_stars.cell(row=3, column=1).value == ord1
        assert ws_stars.cell(row=3, column=6).value == 500
        assert ws_stars.cell(row=3, column=7).value == 150_000
        assert ws_stars.cell(row=3, column=8).value == 300.0
        assert ws_stars.cell(row=4, column=6).value == 500
        assert ws_stars.cell(row=4, column=7).value == 150_000

        ws_all = wb["Barcha Buyurtmalar"]
        assert ws_all.max_row == 4  # Header + 3 orders
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_admin_only_access_for_configured_admin() -> None:
    from types import SimpleNamespace
    from bot.handlers.admin import AdminOnlyMiddleware

    cfg = Settings(bot_token="test")
    assert cfg.admin_ids == [8871109645]

    mw = AdminOnlyMiddleware(cfg)
    called = False

    async def fake_handler(event, data):
        nonlocal called
        called = True
        return "ok"

    # Regular user is blocked
    res_user = await mw(fake_handler, object(), {"event_from_user": SimpleNamespace(id=999999)})
    assert res_user is None
    assert called is False

    # Admin 8871109645 is allowed
    res_admin = await mw(fake_handler, object(), {"event_from_user": SimpleNamespace(id=8871109645)})
    assert res_admin == "ok"
    assert called is True
