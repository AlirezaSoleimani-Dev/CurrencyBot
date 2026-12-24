import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    TELEGRAM_BOT_TOKEN = os.getenv("TOKEN")
    TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID")
    TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
    MT_PROXY_URL = os.getenv("MT_PROXY_URL")
    MT_PROXY_HOST = os.getenv("MT_PROXY_HOST")
    MT_PROXY_PORT = os.getenv("MT_PROXY_PORT")
    MT_PROXY_SECRET = os.getenv("MT_PROXY_SECRET")
    MT_PROXY_HEARTBEAT_INTERVAL = int(
        os.getenv("MT_PROXY_HEARTBEAT_INTERVAL", "60")
    )
    MT_PROXY_HEARTBEAT_TIMEOUT = int(
        os.getenv("MT_PROXY_HEARTBEAT_TIMEOUT", "20")
    )
    MT_PROXY_PROBE_TIMEOUT = int(os.getenv("MT_PROXY_PROBE_TIMEOUT", "10"))
    MT_PROXY_RETRY_INTERVAL = int(os.getenv("MT_PROXY_RETRY_INTERVAL", "30"))
    TELEGRAM_SESSION = os.getenv("TELEGRAM_SESSION", "currency_bot")
    HISTORY_CACHE_DB = os.getenv("HISTORY_CACHE_DB", "data/history.sqlite3")
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
