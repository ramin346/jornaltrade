# Trade Journal
ربات فارسی ژورنال معاملاتی، نسخه اولیه. Python 3.11+، SQLite، polling.

## نصب روی Ubuntu
```bash
sudo apt update
sudo apt install -y python3 python3-venv git
git clone https://github.com/ramin346/jornaltrade.git
cd jornaltrade
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
nano .env
.venv/bin/python bot.py
```
توکن BotFather را در BOT_TOKEN قرار دهید. ابتدا OWNER_ID را خالی بگذارید و /start را در چت خصوصی ارسال کنید تا شناسه عددی خود را ببینید. سپس OWNER_ID را تنظیم و برنامه را دوباره اجرا کنید. هیچ توکن یا دیتابیسی را در GitHub قرار ندهید.

معاملات واقعی و بک‌تست جدا هستند. تاریخ ثبت به وقت تهران است؛ نتیجه خالص R را دستی وارد کنید (سود خالص تقسیم بر ریسک اولیه). تصاویر با شناسه فایل تلگرام ذخیره می‌شوند. گزارش اشتباهات آماری است، نه هوش مصنوعی. پیش‌نویس و حالت انتخابی با ری‌استارت پاک می‌شوند؛ معاملات ثبت‌شده باقی می‌مانند. از journal.db در زمان توقف برنامه بکاپ بگیرید.

## آپدیت
برنامه را متوقف کنید و اجرا کنید:
```bash
git pull --ff-only
.venv/bin/pip install -r requirements.txt
.venv/bin/python bot.py
```
