import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = (9243330644:AAHpCbPOcug8lMPvMkZXZE4jsGp_QDtMfQw)
ADMIN_IDS_RAW = os.getenv("ADMIN_IDS", "").strip()
DB_PATH = os.getenv("DB_PATH", "shop.db")

ADMIN_IDS: set[int] = set()
for item in ADMIN_IDS_RAW.split(","):
    item = item.strip()
    if item.isdigit():
        ADMIN_IDS.add(int(item))

# URL CryptoPay API (?? ????????? mainnet; ??? ?????? ????? ?????? CRYPTOBOT_API_URL ? .env)
CRYPTOBOT_API_URL = os.getenv(
    "CRYPTOBOT_API_URL", "https://pay.crypt.bot/api"
).rstrip("/")
