 # 🚀 Fragment Pro Market — Telegram Bot

Telegram **Stars**, **Premium**, **Gifts (Bot API + Fragment NFT)**, **Usernames** va **+888 Anonim Raqamlar** oldi-sotdisi uchun Pro darajadagi tayyor Telegram bot (`aiogram 3` + `pyfragment` + `SQLite`).

> **Muhim eslatma (`pip install fragment` haqida):**
> PyPI dagi oddiy `fragment` (`0.0.2`) paketi Telegram Fragment bilan bog'liq **emas** (u eski static site generator). Telegram Fragment.com bilan rasmiy/avtomatik ishlash uchun **`pyfragment`** (`pip install pyfragment`) kutubxonasi ishlatiladi — ushbu loyiha aynan `pyfragment` bilan to'liq integratsiya qilingan.

---

## ✨ Asosiy imkoniyatlar

- ⭐ **Telegram Stars (Avtomatik):** 50 dan 10 000 000 gacha Stars — jonli Fragment narxi + ustama, qabul qiluvchini oldindan tekshirish, tezkor yetkazib berish va xatolikda avtomatik refund.
- 💎 **Telegram Premium (Avtomatik):** 3, 6, 12 oylik tariflar, foydalanuvchi allaqachon Premium ekanini oldindan tekshirish (`AlreadySubscribedError`) va avtomatik sovg'a qilish.
- 🎁 **Sovg'alar (Gifts):**
  - **Tezkor Telegram Gifts** (`Bot API sendGift`): Bot balansidagi Stars hisobidan avtomatik sovg'a yuborish.
  - **Fragment NFT Gifts**: Fragment.com katalogini jonli qidirish, narxlash va buyurtma berish.
- 🏷 **Usernames & 📱 +888 Raqamlar:** Fragment.com da sotuvdagi va auksiondagi lotlarni jonli qidirish, TON/UZS narx hisoblash va admin orqali xarid buyurtmasi yaratish.
- 💳 **Balans va P2P To'lov tizimi:** Karta rekvizitlari, chek yuklash, admin tomonidan bir bosishda tasdiqlash/rad etish.
- 💰 **Barcha xizmatlar narxlari (`💰 Narxlar` / `/prices`):** Stars, Premium, Gifts, Username va +888 raqamlar narxlarini bir joyda jonli ko'rish.
- 📊 **Avtomatik Excel (`.xlsx`) hisoboti:** Botga kirgan barcha akkountlar, jami olgan yulduzlari va har bir Stars xaridi (`nechta yulduz`, `qancha narxga`) avtomatik `data/users_stars.xlsx` fayliga yozib boriladi hamda `/admin` -> **Excel (XLSX) yuklash** orqali yuklab olinadi.
- 🎟 **Promokodlar va Referal tizimi:** Cheklangan limitli promokodlar va do'st taklif qilganlik uchun bonus.
- 🛠 **Pro Admin Panel (`/admin`):**
  - Jonli statistika (foydalanuvchilar, bugungi/jami savdo, kutilayotgan cheklar va buyurtmalar)
  - Fragment TON/USDT hamyon balansini tekshirish
  - Kurs, ustama foiz (%), karta raqami va bonuslarni bot ichidan o'zgartirish
  - Foydalanuvchi balansini boshqarish va ommaviy xabar tarqatish (broadcast)
  - `TransferIntent` jurnal yozuvi — tranzaksiya imzolangandan keyin uzilish bo'lsa ham hash saqlanib qoladi.

---

## ⚙️ O'rnatish va ishga tushirish

### 1. Virtual muhit va kutubxonalar

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. `.env` faylini sozlash

`.env.example` dan `.env` nusxa oling va to'ldiring:

```powershell
Copy-Item .env.example .env
```

Kerakli kalitlar:
- `BOT_TOKEN` — `@BotFather` dan olingan bot tokeni.
- `ADMIN_IDS` — Telegram ID raqamingiz (vergul bilan ajratilgan, masalan: `123456789`).
- `FRAGMENT_SEED` — **Alohida bot uchun ajratilgan** 24 so'zli TON hamyon seed iborasi (hech qachon asosiy shaxsiy hamyoningizni ulamang!).
- `FRAGMENT_API_KEY` — [tonconsole.com](https://tonconsole.com) (`tonapi`) yoki `@tonapibot` (`toncenter`) API kaliti.
- `FRAGMENT_COOKIES` — Fragment.com saytiga kirilgan brauzer cookie'lari JSON ko'rinishida:
  `{"stel_token": "...", "stel_ton_token": "...", "stel_ssid": "...", "stel_dt": "..."}`

### 3. Botni ishga tushirish

```powershell
python main.py
```

### 4. Testlarni tekshirish

```powershell
pytest -v
```
# bot
# bot
# bot
