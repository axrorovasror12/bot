from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from bot.database.repository import Repository

logger = logging.getLogger(__name__)

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
_TOTAL_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
_TOTAL_FONT = Font(bold=True, size=11)


class ExcelService:
    """Syncs all bot accounts and Stars/marketplace purchases into a styled .xlsx workbook."""

    def __init__(self, repo: Repository, excel_path: str | Path) -> None:
        self.repo = repo
        self.excel_path = Path(excel_path)
        self._lock = asyncio.Lock()

    async def sync(self) -> Path | None:
        """Rebuild the workbook on disk from SQLite. Returns path on success, None if locked."""
        async with self._lock:
            accounts = await self.repo.get_accounts_excel_rows()
            stars_orders = await self.repo.get_orders_excel_rows(order_type="stars")
            all_orders = await self.repo.get_orders_excel_rows()
            return await asyncio.to_thread(
                self._write_workbook,
                self.excel_path,
                accounts,
                stars_orders,
                all_orders,
            )

    async def export_fresh_copy(self, dest_path: str | Path | None = None) -> Path:
        """Write a fresh .xlsx snapshot (safe even if main file is open in Excel) for admin download."""
        target = Path(dest_path) if dest_path else self.excel_path.with_name(f"{self.excel_path.stem}_export.xlsx")
        async with self._lock:
            accounts = await self.repo.get_accounts_excel_rows()
            stars_orders = await self.repo.get_orders_excel_rows(order_type="stars")
            all_orders = await self.repo.get_orders_excel_rows()
            written = await asyncio.to_thread(
                self._write_workbook,
                target,
                accounts,
                stars_orders,
                all_orders,
            )
            return written or target

    @staticmethod
    def _autosize_columns(ws: Any) -> None:
        for col in ws.columns:
            col_idx = col[0].column
            max_len = 0
            for cell in col:
                val = "" if cell.value is None else str(cell.value)
                max_len = max(max_len, len(val))
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 42)

    @classmethod
    def _write_workbook(
        cls,
        target: Path,
        accounts: list[dict[str, Any]],
        stars_orders: list[dict[str, Any]],
        all_orders: list[dict[str, Any]],
    ) -> Path | None:
        target.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()

        # ------------------------------------------------------------------
        # Sheet 1: Akkountlar (Barcha kirgan foydalanuvchilar + Stars jami)
        # ------------------------------------------------------------------
        ws_acc = wb.active
        ws_acc.title = "Akkountlar"
        acc_headers = [
            "№",
            "Telegram ID",
            "Username",
            "Ism Familiya",
            "Balans (so'm)",
            "Olgan Stars (jami)",
            "Stars uchun sarflagan (so'm)",
            "Jami sarflagan (so'm)",
            "Bajarilgan buyurtmalar",
            "Taklif qilgan ID",
            "Takliflar soni",
            "Holati",
            "Kirgan sana",
        ]
        ws_acc.append(acc_headers)
        for idx, row in enumerate(accounts, start=1):
            uname = f"@{row['username']}" if row.get("username") else "—"
            status = "Bloklangan" if row.get("is_banned") else "Faol"
            ws_acc.append(
                [
                    idx,
                    int(row["tg_id"]),
                    uname,
                    str(row.get("full_name") or ""),
                    int(row.get("balance_uzs") or 0),
                    int(row.get("total_stars_bought") or 0),
                    int(row.get("stars_spent_uzs") or 0),
                    int(row.get("total_spent_uzs") or 0),
                    int(row.get("completed_orders_count") or 0),
                    row.get("referrer_id") or "—",
                    int(row.get("referral_count") or 0),
                    status,
                    str(row.get("created_at") or ""),
                ]
            )

        # Summary row on Akkountlar
        total_balance = sum(int(r.get("balance_uzs") or 0) for r in accounts)
        total_stars = sum(int(r.get("total_stars_bought") or 0) for r in accounts)
        total_stars_uzs = sum(int(r.get("stars_spent_uzs") or 0) for r in accounts)
        total_spent = sum(int(r.get("total_spent_uzs") or 0) for r in accounts)
        total_orders = sum(int(r.get("completed_orders_count") or 0) for r in accounts)
        ws_acc.append(
            [
                "",
                "JAMI",
                f"{len(accounts)} ta akkount",
                "",
                total_balance,
                total_stars,
                total_stars_uzs,
                total_spent,
                total_orders,
                "",
                "",
                "",
                "",
            ]
        )
        cls._apply_header_and_formats(ws_acc, len(acc_headers), int_cols={5, 6, 7, 8, 9, 11}, has_total_row=True)
        cls._autosize_columns(ws_acc)

        # ------------------------------------------------------------------
        # Sheet 2: Stars Xaridlar (Har bir yulduz xaridi: nechta va necha pul)
        # ------------------------------------------------------------------
        ws_stars = wb.create_sheet("Stars Xaridlar")
        stars_headers = [
            "Buyurtma #",
            "Xaridor ID",
            "Xaridor Username",
            "Xaridor Ismi",
            "Qabul qiluvchi",
            "Nechta Stars (yulduz)",
            "Narxi (so'm)",
            "1 Star narxi (so'm)",
            "TON tannarxi",
            "Holati",
            "Tranzaksiya ID",
            "Sana va vaqt",
        ]
        ws_stars.append(stars_headers)
        completed_stars_qty = 0
        completed_stars_uzs = 0
        for row in stars_orders:
            qty = int(row.get("quantity") or 0)
            price = int(row.get("price_uzs") or 0)
            per_star = round(price / qty, 2) if qty > 0 else 0.0
            if row.get("status") == "completed":
                completed_stars_qty += qty
                completed_stars_uzs += price
            buyer_uname = f"@{row['buyer_username']}" if row.get("buyer_username") else "—"
            ws_stars.append(
                [
                    int(row["id"]),
                    int(row["user_id"]),
                    buyer_uname,
                    str(row.get("buyer_full_name") or ""),
                    str(row.get("target") or ""),
                    qty,
                    price,
                    per_star,
                    str(row.get("cost_ton") or "—"),
                    str(row.get("status") or ""),
                    str(row.get("tx_id") or "—"),
                    str(row.get("created_at") or ""),
                ]
            )

        ws_stars.append(
            [
                "",
                "JAMI",
                "(Faqat bajarilgan)",
                "",
                "",
                completed_stars_qty,
                completed_stars_uzs,
                "",
                "",
                "",
                "",
                "",
            ]
        )
        cls._apply_header_and_formats(ws_stars, len(stars_headers), int_cols={6, 7}, float_cols={8}, has_total_row=True)
        cls._autosize_columns(ws_stars)

        # ------------------------------------------------------------------
        # Sheet 3: Barcha Buyurtmalar (Stars, Premium, Gift, Username, Number)
        # ------------------------------------------------------------------
        ws_all = wb.create_sheet("Barcha Buyurtmalar")
        all_headers = [
            "Buyurtma #",
            "Turi",
            "Xaridor ID",
            "Xaridor Username",
            "Xaridor Ismi",
            "Maqsad / Lot",
            "Miqdor",
            "Narxi (so'm)",
            "TON tannarxi",
            "Holati",
            "Tranzaksiya ID",
            "Sana va vaqt",
        ]
        ws_all.append(all_headers)
        for row in all_orders:
            buyer_uname = f"@{row['buyer_username']}" if row.get("buyer_username") else "—"
            ws_all.append(
                [
                    int(row["id"]),
                    str(row.get("order_type") or "").upper(),
                    int(row["user_id"]),
                    buyer_uname,
                    str(row.get("buyer_full_name") or ""),
                    str(row.get("target") or ""),
                    int(row.get("quantity") or 0),
                    int(row.get("price_uzs") or 0),
                    str(row.get("cost_ton") or "—"),
                    str(row.get("status") or ""),
                    str(row.get("tx_id") or "—"),
                    str(row.get("created_at") or ""),
                ]
            )
        cls._apply_header_and_formats(ws_all, len(all_headers), int_cols={7, 8}, has_total_row=False)
        cls._autosize_columns(ws_all)

        tmp_path = target.with_name(f".{target.stem}.tmp.xlsx")
        try:
            wb.save(tmp_path)
            os.replace(tmp_path, target)
            return target
        except PermissionError:
            logger.warning("Excel fayli (%s) boshqa dasturda ochiq, vaqtincha yangilab bo'lmadi.", target)
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            return None

    @staticmethod
    def _apply_header_and_formats(
        ws: Any,
        num_cols: int,
        *,
        int_cols: set[int] | None = None,
        float_cols: set[int] | None = None,
        has_total_row: bool = False,
    ) -> None:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(num_cols)}1"
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = _HEADER_FILL
            cell.font = _HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 24

        int_cols = int_cols or set()
        float_cols = float_cols or set()
        for row_idx in range(2, ws.max_row + 1):
            is_total = has_total_row and row_idx == ws.max_row
            for col_idx in range(1, num_cols + 1):
                c = ws.cell(row=row_idx, column=col_idx)
                if col_idx in int_cols and isinstance(c.value, (int, float)):
                    c.number_format = "#,##0"
                elif col_idx in float_cols and isinstance(c.value, (int, float)):
                    c.number_format = "#,##0.00"
                if is_total:
                    c.fill = _TOTAL_FILL
                    c.font = _TOTAL_FONT
