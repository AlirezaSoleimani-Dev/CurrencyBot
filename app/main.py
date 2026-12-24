import asyncio
import logging
import secrets
from pathlib import Path

from telethon import TelegramClient, connection, events, functions

from app.bot.alert_monitor import monitor_price_alerts
from app.bot.handlers import CurrencyBotHandlers
from app.config import Config
from app.core.logging_config import setup_logging
from app.currency.api_client import NerkhAraProvider
from app.currency.alert_store import SQLiteAlertStore
from app.currency.formatter import CurrencyFormatter
from app.currency.history_cache import SQLiteHistoryCache
from app.currency.service import CurrencyService
from app.mtproxy import MTProxy, MTProxyRegistry, probe_telegram_proxy

logger = logging.getLogger(__name__)


def create_telegram_client(proxy: MTProxy, handlers: CurrencyBotHandlers):
    client = TelegramClient(
        Config.TELEGRAM_SESSION,
        int(Config.TELEGRAM_API_ID),
        Config.TELEGRAM_API_HASH,
        connection=connection.ConnectionTcpMTProxyRandomizedIntermediate,
        proxy=proxy.telethon_proxy(),
    )
    client.add_event_handler(handlers.handle_message, events.NewMessage(incoming=True))
    return client


async def keep_telegram_connection_alive(client: TelegramClient) -> None:
    while True:
        await asyncio.sleep(Config.MT_PROXY_HEARTBEAT_INTERVAL)
        await asyncio.wait_for(
            client(functions.PingRequest(ping_id=secrets.randbits(63))),
            timeout=Config.MT_PROXY_HEARTBEAT_TIMEOUT,
        )
        if not client.is_connected():
            raise ConnectionError("Telegram client disconnected after heartbeat")
        logger.debug("Telegram MTProto heartbeat succeeded")


async def serve_until_connection_lost(
    client: TelegramClient,
    alert_store: SQLiteAlertStore,
    currency_service: CurrencyService,
) -> None:
    heartbeat_task = asyncio.create_task(
        keep_telegram_connection_alive(client), name="telegram-heartbeat"
    )
    alert_task = asyncio.create_task(
        monitor_price_alerts(client, alert_store, currency_service),
        name="price-alert-monitor",
    )
    disconnected_task = asyncio.create_task(
        client.run_until_disconnected(), name="telegram-disconnect-waiter"
    )
    tasks = (heartbeat_task, alert_task, disconnected_task)
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if heartbeat_task in done:
            heartbeat_task.result()
        if disconnected_task in done:
            disconnected_task.result()
        if alert_task in done:
            alert_task.result()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Telegram connection or background task stopped")
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.disconnect()


async def start_bot_client(
    client: TelegramClient,
    proxy: MTProxy,
    api_id: int,
    api_hash: str,
) -> bool:
    try:
        await client.start(bot_token=Config.TELEGRAM_BOT_TOKEN)
        return True
    except Exception as exc:
        await client.disconnect()
        if await probe_telegram_proxy(
            proxy,
            api_id,
            api_hash,
            timeout=Config.MT_PROXY_PROBE_TIMEOUT,
        ):
            raise
        logger.error(
            "Bot connection failed through MTProto proxy %s:%s (%s)",
            proxy.host,
            proxy.port,
            type(exc).__name__,
        )
        return False


async def main():
    setup_logging(Config.LOG_LEVEL)
    logger.info("Starting currency bot")

    required = {
        "TOKEN": Config.TELEGRAM_BOT_TOKEN,
        "TELEGRAM_API_ID": Config.TELEGRAM_API_ID,
        "TELEGRAM_API_HASH": Config.TELEGRAM_API_HASH,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "Missing required environment variables: " + ", ".join(missing)
        )
    timing_values = (
        Config.MT_PROXY_HEARTBEAT_INTERVAL,
        Config.MT_PROXY_HEARTBEAT_TIMEOUT,
        Config.MT_PROXY_PROBE_TIMEOUT,
        Config.MT_PROXY_RETRY_INTERVAL,
    )
    if any(value <= 0 for value in timing_values):
        raise RuntimeError("MT_PROXY timing values must all be positive seconds")

    api_id = int(Config.TELEGRAM_API_ID)
    api_hash = Config.TELEGRAM_API_HASH
    proxy = MTProxy.from_environment(
        Config.MT_PROXY_URL,
        Config.MT_PROXY_HOST,
        Config.MT_PROXY_PORT,
        Config.MT_PROXY_SECRET,
    )
    configured_proxy = proxy
    registry = MTProxyRegistry(
        Path(Config.HISTORY_CACHE_DB).with_name("proxy-candidates.sqlite3")
    )

    currency_provider = NerkhAraProvider()
    history_cache = SQLiteHistoryCache(Config.HISTORY_CACHE_DB, currency_provider)
    alert_store = SQLiteAlertStore(Config.HISTORY_CACHE_DB)
    currency_service = CurrencyService(currency_provider)
    handlers = CurrencyBotHandlers(
        currency_service=currency_service,
        currency_formatter=CurrencyFormatter(),
        history_cache=history_cache,
        alert_store=alert_store,
    )

    while True:
        if not await probe_telegram_proxy(
            proxy,
            api_id,
            api_hash,
            timeout=Config.MT_PROXY_PROBE_TIMEOUT,
        ):
            logger.warning(
                "Current MTProto proxy %s:%s is not responding to Telegram",
                proxy.host,
                proxy.port,
            )
            proxy = await registry.find_first_working(
                api_id,
                api_hash,
                exclude={proxy.key},
            )
            if proxy is None:
                proxy = configured_proxy
                logger.warning(
                    "No replacement MTProto proxy is available; retrying in %ss",
                    Config.MT_PROXY_RETRY_INTERVAL,
                )
                await asyncio.sleep(Config.MT_PROXY_RETRY_INTERVAL)
                continue

        client = create_telegram_client(proxy, handlers)
        if not await start_bot_client(client, proxy, api_id, api_hash):
            proxy = await registry.find_first_working(
                api_id,
                api_hash,
                exclude={proxy.key},
            )
            if proxy is None:
                proxy = configured_proxy
                await asyncio.sleep(Config.MT_PROXY_RETRY_INTERVAL)
            continue

        await registry.remember_active(proxy)
        logger.info(
            "Bot connected to Telegram through MTProto proxy %s:%s (%s)",
            proxy.host,
            proxy.port,
            proxy.source,
        )
        await serve_until_connection_lost(client, alert_store, currency_service)

        logger.warning(
            "Telegram connection through %s:%s was lost; searching for a replacement",
            proxy.host,
            proxy.port,
        )
        failed_proxy = proxy
        proxy = await registry.find_first_working(
            api_id,
            api_hash,
            exclude={failed_proxy.key},
        )
        if proxy is None:
            logger.warning(
                "No replacement MTProto proxy is available; retrying in %ss",
                Config.MT_PROXY_RETRY_INTERVAL,
            )
            proxy = failed_proxy
            await asyncio.sleep(Config.MT_PROXY_RETRY_INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
