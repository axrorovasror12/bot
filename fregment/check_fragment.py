from __future__ import annotations

import asyncio

from bot.config import load_settings
from bot.database import Database, Repository
from bot.services import FragmentService


async def main() -> None:
    cfg = load_settings()
    db = Database(cfg.db_path)
    conn = await db.connect()
    repo = Repository(conn)
    await repo.seed_default_settings(cfg)

    fragment = FragmentService(cfg, repo)
    await fragment.start()

    print("=== 1. Public Fragment Marketplace Test ===")
    try:
        u = await fragment.search_usernames(query="uzb")
        print(f"Usernames topildi: {len(u.items)} ta | Namuna: {u.items[:2]}")
        n = await fragment.search_numbers()
        print(f"+888 Raqamlar topildi: {len(n.items)} ta | Namuna: {n.items[:2]}")
        g = await fragment.search_gifts()
        print(f"NFT Gifts topildi: {len(g.items)} ta | Namuna: {g.items[:2]}")
    except Exception as exc:
        print(f"Public test xatosi: {exc}")

    print("\n=== 2. Authenticated FragmentClient Test ===")
    if not fragment.is_ready:
        print(f"Hozircha ulanmagan: {fragment.init_error}")
    else:
        try:
            wallet = await fragment.get_wallet()
            print(f"Hamyon: {wallet.address}")
            print(f"Holati: {wallet.state} | TON: {wallet.gram_balance} | USDT: {wallet.usdt_balance}")
            pkgs = await fragment.get_stars_packages()
            print(f"Stars paketlar: {len(pkgs)} ta")
            prem = await fragment.get_premium_packages()
            print(f"Premium paketlar: {len(prem)} ta")
        except Exception as exc:
            print(f"Auth test xatosi: {exc}")

    await fragment.close()
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
