import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = frozenset(
    int(admin_id.strip())
    for admin_id in os.getenv("ADMIN_IDS", "").split(",")
    if admin_id.strip()
)

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing from .env")

TIMEZONE = "Asia/Phnom_Penh"