from __future__ import annotations

from typing import Any

import aiosqlite

from bot.config import Settings


class Repository:
    """Data access layer for users, orders, top-ups, promo codes, and dynamic settings."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.conn = conn

    # ------------------------------------------------------------------
    # Dynamic settings
    # ------------------------------------------------------------------
    async def seed_default_settings(self, cfg: Settings) -> None:
        defaults = {
            "ton_uzs_rate": str(cfg.default_ton_uzs_rate),
            "markup_percent": str(cfg.default_markup_percent),
            "stars_usd_price": str(cfg.default_stars_usd_price),
            "usd_uzs_rate": str(cfg.default_usd_uzs_rate),
            "card_number": cfg.default_card_number,
            "card_holder": cfg.default_card_holder,
            "min_topup_uzs": str(cfg.default_min_topup_uzs),
            "referral_bonus_uzs": str(cfg.default_referral_bonus_uzs),
        }
        await self.conn.executemany(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            list(defaults.items()),
        )
        await self.conn.commit()

    async def get_setting(self, key: str, default: str = "") -> str:
        async with self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row else default

    async def get_all_settings(self) -> dict[str, str]:
        async with self.conn.execute("SELECT key, value FROM settings") as cur:
            rows = await cur.fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.conn.commit()

    # ------------------------------------------------------------------
    # Users & Balances
    # ------------------------------------------------------------------
    async def ensure_user(
        self,
        tg_id: int,
        username: str | None,
        full_name: str,
        referrer_id: int | None = None,
        referral_bonus_uzs: int = 0,
    ) -> tuple[dict[str, Any], bool]:
        """Insert user if missing, or update metadata. Returns (user_dict, is_new)."""
        existing = await self.get_user(tg_id)
        if existing is not None:
            await self.conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE tg_id = ?",
                (username, full_name, tg_id),
            )
            await self.conn.commit()
            existing["username"] = username
            existing["full_name"] = full_name
            return existing, False

        valid_referrer: int | None = None
        if referrer_id and referrer_id != tg_id:
            ref_user = await self.get_user(referrer_id)
            if ref_user is not None:
                valid_referrer = referrer_id

        await self.conn.execute(
            "INSERT INTO users (tg_id, username, full_name, referrer_id) VALUES (?, ?, ?, ?)",
            (tg_id, username, full_name, valid_referrer),
        )
        if valid_referrer is not None:
            await self.conn.execute(
                "UPDATE users SET referral_count = referral_count + 1, "
                "balance_uzs = balance_uzs + ? WHERE tg_id = ?",
                (max(0, referral_bonus_uzs), valid_referrer),
            )
        await self.conn.commit()
        user = await self.get_user(tg_id)
        assert user is not None
        return user, True

    async def get_user(self, tg_id: int) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        clean = username.lstrip("@").lower()
        async with self.conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = ?", (clean,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_all_user_ids(self) -> list[int]:
        async with self.conn.execute("SELECT tg_id FROM users WHERE is_banned = 0") as cur:
            rows = await cur.fetchall()
        return [int(r["tg_id"]) for r in rows]

    async def set_user_banned(self, tg_id: int, banned: bool) -> None:
        await self.conn.execute(
            "UPDATE users SET is_banned = ? WHERE tg_id = ?",
            (1 if banned else 0, tg_id),
        )
        await self.conn.commit()

    async def deduct_balance(self, tg_id: int, amount_uzs: int) -> bool:
        """Atomically deduct funds if user has enough balance. Returns True on success."""
        if amount_uzs <= 0:
            return False
        cur = await self.conn.execute(
            "UPDATE users SET balance_uzs = balance_uzs - ?, "
            "total_spent_uzs = total_spent_uzs + ? "
            "WHERE tg_id = ? AND balance_uzs >= ? AND is_banned = 0",
            (amount_uzs, amount_uzs, tg_id, amount_uzs),
        )
        await self.conn.commit()
        return cur.rowcount == 1

    async def credit_balance(self, tg_id: int, amount_uzs: int, revert_spent: bool = False) -> bool:
        """Credit funds back to user (deposit or refund)."""
        if amount_uzs <= 0:
            return False
        if revert_spent:
            cur = await self.conn.execute(
                "UPDATE users SET balance_uzs = balance_uzs + ?, "
                "total_spent_uzs = MAX(0, total_spent_uzs - ?) WHERE tg_id = ?",
                (amount_uzs, amount_uzs, tg_id),
            )
        else:
            cur = await self.conn.execute(
                "UPDATE users SET balance_uzs = balance_uzs + ? WHERE tg_id = ?",
                (amount_uzs, tg_id),
            )
        await self.conn.commit()
        return cur.rowcount == 1

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------
    async def create_order(
        self,
        user_id: int,
        order_type: str,
        target: str,
        quantity: int,
        price_uzs: int,
        cost_ton: str | None = None,
        status: str = "processing",
        details: str | None = None,
    ) -> int:
        cur = await self.conn.execute(
            "INSERT INTO orders (user_id, order_type, target, quantity, price_uzs, cost_ton, status, details) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, order_type, target, quantity, price_uzs, cost_ton, status, details),
        )
        await self.conn.commit()
        assert cur.lastrowid is not None
        return int(cur.lastrowid)

    async def update_order(
        self,
        order_id: int,
        *,
        status: str,
        tx_id: str | None = None,
        details: str | None = None,
    ) -> None:
        await self.conn.execute(
            "UPDATE orders SET status = ?, tx_id = COALESCE(?, tx_id), "
            "details = COALESCE(?, details), updated_at = datetime('now') WHERE id = ?",
            (status, tx_id, details, order_id),
        )
        await self.conn.commit()

    async def get_order(self, order_id: int) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_user_orders(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_pending_manual_orders(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT o.*, u.username, u.full_name FROM orders o "
            "JOIN users u ON u.tg_id = o.user_id "
            "WHERE o.status = 'pending' ORDER BY o.id ASC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_recent_orders(self, limit: int = 15) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT o.*, u.username, u.full_name FROM orders o "
            "JOIN users u ON u.tg_id = o.user_id "
            "ORDER BY o.id DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Top-ups
    # ------------------------------------------------------------------
    async def create_topup(
        self,
        user_id: int,
        amount_uzs: int,
        method: str,
        receipt_file_id: str | None = None,
    ) -> int:
        cur = await self.conn.execute(
            "INSERT INTO topups (user_id, amount_uzs, method, receipt_file_id, status) "
            "VALUES (?, ?, ?, ?, 'pending')",
            (user_id, amount_uzs, method, receipt_file_id),
        )
        await self.conn.commit()
        assert cur.lastrowid is not None
        return int(cur.lastrowid)

    async def get_topup(self, topup_id: int) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_pending_topups(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT t.*, u.username, u.full_name FROM topups t "
            "JOIN users u ON u.tg_id = t.user_id "
            "WHERE t.status = 'pending' ORDER BY t.id ASC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def approve_topup(self, topup_id: int, admin_id: int) -> dict[str, Any] | None:
        """Atomically approve pending topup and credit user balance."""
        cur = await self.conn.execute(
            "UPDATE topups SET status = 'approved', admin_id = ?, updated_at = datetime('now') "
            "WHERE id = ? AND status = 'pending'",
            (admin_id, topup_id),
        )
        if cur.rowcount != 1:
            await self.conn.commit()
            return None
        topup = await self.get_topup(topup_id)
        if topup:
            await self.conn.execute(
                "UPDATE users SET balance_uzs = balance_uzs + ? WHERE tg_id = ?",
                (int(topup["amount_uzs"]), int(topup["user_id"])),
            )
        await self.conn.commit()
        return topup

    async def reject_topup(self, topup_id: int, admin_id: int, note: str = "") -> dict[str, Any] | None:
        cur = await self.conn.execute(
            "UPDATE topups SET status = 'rejected', admin_id = ?, note = ?, updated_at = datetime('now') "
            "WHERE id = ? AND status = 'pending'",
            (admin_id, note, topup_id),
        )
        await self.conn.commit()
        if cur.rowcount != 1:
            return None
        return await self.get_topup(topup_id)

    # ------------------------------------------------------------------
    # Promo codes
    # ------------------------------------------------------------------
    async def create_promo_code(self, code: str, bonus_uzs: int, max_uses: int = 1) -> None:
        await self.conn.execute(
            "INSERT INTO promo_codes (code, bonus_uzs, max_uses, used_count, is_active) "
            "VALUES (?, ?, ?, 0, 1) "
            "ON CONFLICT(code) DO UPDATE SET bonus_uzs = excluded.bonus_uzs, "
            "max_uses = excluded.max_uses, is_active = 1",
            (code.strip().upper(), bonus_uzs, max_uses),
        )
        await self.conn.commit()

    async def redeem_promo_code(self, code: str, user_id: int) -> tuple[bool, str, int]:
        """Attempt to redeem a promo code. Returns (ok, message, bonus_uzs)."""
        norm = code.strip().upper()
        async with self.conn.execute("SELECT * FROM promo_codes WHERE code = ?", (norm,)) as cur:
            row = await cur.fetchone()
        if not row:
            return False, "Bunday promokod topilmadi.", 0
        promo = dict(row)
        if not promo["is_active"] or promo["used_count"] >= promo["max_uses"]:
            return False, "Promokod muddati tugagan yoki limiti to'lgan.", 0

        async with self.conn.execute(
            "SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?",
            (norm, user_id),
        ) as cur:
            already = await cur.fetchone()
        if already:
            return False, "Siz ushbu promokoddan allaqachon foydalangansiz.", 0

        cur = await self.conn.execute(
            "UPDATE promo_codes SET used_count = used_count + 1 "
            "WHERE code = ? AND is_active = 1 AND used_count < max_uses",
            (norm,),
        )
        if cur.rowcount != 1:
            await self.conn.commit()
            return False, "Promokod limiti tugadi.", 0

        bonus = int(promo["bonus_uzs"])
        await self.conn.execute(
            "INSERT INTO promo_redemptions (code, user_id) VALUES (?, ?)",
            (norm, user_id),
        )
        await self.conn.execute(
            "UPDATE users SET balance_uzs = balance_uzs + ? WHERE tg_id = ?",
            (bonus, user_id),
        )
        await self.conn.commit()
        return True, "Promokod muvaffaqiyatli faollashtirildi!", bonus

    # ------------------------------------------------------------------
    # Transfer intents (on-chain crash safety)
    # ------------------------------------------------------------------
    async def save_transfer_intent(
        self,
        *,
        order_id: int | None,
        msg_hash: str,
        req_id: str | None,
        destination: str,
        amount_nano: int,
        payment_method: str,
        comment: str | None,
    ) -> None:
        await self.conn.execute(
            "INSERT INTO transfer_intents "
            "(order_id, msg_hash, req_id, destination, amount_nano, payment_method, comment) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (order_id, msg_hash, req_id, destination, amount_nano, payment_method, comment),
        )
        await self.conn.commit()

    # ------------------------------------------------------------------
    # Analytics & Excel Export Queries
    # ------------------------------------------------------------------
    async def get_accounts_excel_rows(self) -> list[dict[str, Any]]:
        """Return all users with aggregated Stars and order totals for Excel export."""
        sql = """
        SELECT
            u.tg_id,
            u.username,
            u.full_name,
            u.balance_uzs,
            u.total_spent_uzs,
            u.referrer_id,
            u.referral_count,
            u.is_banned,
            u.created_at,
            COALESCE(SUM(CASE WHEN o.order_type = 'stars' AND o.status = 'completed' THEN o.quantity ELSE 0 END), 0) AS total_stars_bought,
            COALESCE(SUM(CASE WHEN o.order_type = 'stars' AND o.status = 'completed' THEN o.price_uzs ELSE 0 END), 0) AS stars_spent_uzs,
            COALESCE(SUM(CASE WHEN o.status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_orders_count
        FROM users u
        LEFT JOIN orders o ON o.user_id = u.tg_id
        GROUP BY u.tg_id
        ORDER BY u.created_at ASC, u.tg_id ASC
        """
        async with self.conn.execute(sql) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_orders_excel_rows(self, order_type: str | None = None) -> list[dict[str, Any]]:
        """Return orders joined with buyer metadata for Excel export."""
        if order_type:
            sql = (
                "SELECT o.*, u.username AS buyer_username, u.full_name AS buyer_full_name "
                "FROM orders o JOIN users u ON u.tg_id = o.user_id "
                "WHERE o.order_type = ? ORDER BY o.id DESC"
            )
            params: tuple[Any, ...] = (order_type,)
        else:
            sql = (
                "SELECT o.*, u.username AS buyer_username, u.full_name AS buyer_full_name "
                "FROM orders o JOIN users u ON u.tg_id = o.user_id "
                "ORDER BY o.id DESC"
            )
            params = ()
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_stats(self) -> dict[str, Any]:
        stats: dict[str, Any] = {}
        queries = {
            "total_users": "SELECT COUNT(*) AS c FROM users",
            "total_balance_uzs": "SELECT COALESCE(SUM(balance_uzs), 0) AS c FROM users",
            "completed_orders": "SELECT COUNT(*) AS c FROM orders WHERE status = 'completed'",
            "pending_orders": "SELECT COUNT(*) AS c FROM orders WHERE status = 'pending'",
            "total_revenue_uzs": "SELECT COALESCE(SUM(price_uzs), 0) AS c FROM orders WHERE status = 'completed'",
            "today_revenue_uzs": (
                "SELECT COALESCE(SUM(price_uzs), 0) AS c FROM orders "
                "WHERE status = 'completed' AND date(created_at) = date('now')"
            ),
            "pending_topups": "SELECT COUNT(*) AS c FROM topups WHERE status = 'pending'",
            "approved_topups_uzs": "SELECT COALESCE(SUM(amount_uzs), 0) AS c FROM topups WHERE status = 'approved'",
        }
        for key, sql in queries.items():
            async with self.conn.execute(sql) as cur:
                row = await cur.fetchone()
                stats[key] = int(row["c"]) if row else 0
        return stats
