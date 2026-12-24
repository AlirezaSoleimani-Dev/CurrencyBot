"""MTProto proxy parsing, discovery, and Telegram-level connectivity checks."""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from telethon import TelegramClient, connection, functions
from telethon.sessions import StringSession

logger = logging.getLogger(__name__)

PROXY_FEEDS = {
    "tgproxypink": "https://raw.githubusercontent.com/tgproxypink/telegram-proxy-list/main/mtproto.txt",
    "suryadev": "https://raw.githubusercontent.com/suryadev-sm/free-mtproto-proxy-list/main/proxies.txt",
}
PROXY_LINK_RE = re.compile(r"(?:tg://proxy|https?://t\.me/proxy)\?[^\s\"'<>]+")


@dataclass(frozen=True)
class MTProxy:
    host: str
    port: int
    secret: str
    source: str = "configured"

    @classmethod
    def from_environment(
        cls,
        proxy_url: str | None,
        host: str | None,
        port: str | None,
        secret: str | None,
    ) -> MTProxy:
        if proxy_url:
            params = parse_qs(urlparse(proxy_url).query)
            host = params.get("server", [None])[0]
            port = params.get("port", [None])[0]
            secret = params.get("secret", [None])[0]
        if not all((host, port, secret)):
            raise RuntimeError(
                "Set MT_PROXY_URL or set MT_PROXY_HOST, MT_PROXY_PORT, "
                "and MT_PROXY_SECRET"
            )
        try:
            port_number = int(port)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("MTProto proxy port must be a number") from exc
        if not 1 <= port_number <= 65535:
            raise RuntimeError("MTProto proxy port must be between 1 and 65535")
        return cls(host=host, port=port_number, secret=secret)

    @property
    def key(self) -> tuple[str, int, str]:
        return self.host, self.port, self.secret

    def telethon_proxy(self) -> tuple[str, int, str]:
        return self.host, self.port, normalize_mtproxy_secret(self.secret)


def normalize_mtproxy_secret(secret: str) -> str:
    """Convert base64 dd-secrets to the hex form Telethon parses correctly."""
    secret = secret.strip()
    if secret[:2].lower() in ("dd", "ee"):
        return secret
    try:
        padding = "=" * (-len(secret) % 4)
        decoded = base64.b64decode(secret + padding, validate=True)
    except (ValueError, binascii.Error):
        return secret
    if len(decoded) == 17 and decoded[0] == 0xDD:
        return "dd" + decoded[1:].hex()
    return secret


async def probe_telegram_proxy(
    proxy: MTProxy, api_id: int, api_hash: str, timeout: float = 10.0
) -> bool:
    """Return true only when Telegram answers an MTProto ping through proxy."""
    client = TelegramClient(
        StringSession(),
        api_id,
        api_hash,
        connection=connection.ConnectionTcpMTProxyRandomizedIntermediate,
        proxy=proxy.telethon_proxy(),
        timeout=timeout,
        request_retries=0,
        connection_retries=0,
        auto_reconnect=False,
    )
    started = time.monotonic()
    try:
        async def connect_and_ping():
            await client.connect()
            await client(functions.PingRequest(ping_id=secrets.randbits(63)))

        await asyncio.wait_for(connect_and_ping(), timeout=timeout)
        return client.is_connected()
    except Exception as exc:
        logger.info(
            "MTProto proxy %s:%s did not answer Telegram ping (%s)",
            proxy.host,
            proxy.port,
            type(exc).__name__,
        )
        return False
    finally:
        try:
            await asyncio.wait_for(client.disconnect(), timeout=3)
        except Exception:
            pass
        logger.debug(
            "Telegram probe for %s:%s took %.1fs",
            proxy.host,
            proxy.port,
            time.monotonic() - started,
        )


class MTProxyRegistry:
    """Cache proxy candidates and the last working proxy in SQLite."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS proxy_candidates (
                    host TEXT NOT NULL,
                    port INTEGER NOT NULL,
                    secret TEXT NOT NULL,
                    source TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    PRIMARY KEY (host, port, secret)
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS active_proxy (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    host TEXT NOT NULL,
                    port INTEGER NOT NULL,
                    secret TEXT NOT NULL,
                    source TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )

    def _connect(self):
        return sqlite3.connect(self.database_path, timeout=10)

    async def remember_active(self, proxy: MTProxy) -> None:
        await asyncio.to_thread(self._remember_active, proxy)

    def _remember_active(self, proxy: MTProxy) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO active_proxy
                   (singleton, host, port, secret, source, updated_at)
                   VALUES (1, ?, ?, ?, ?, ?)
                   ON CONFLICT(singleton) DO UPDATE SET
                     host=excluded.host, port=excluded.port,
                     secret=excluded.secret, source=excluded.source,
                     updated_at=excluded.updated_at""",
                (
                    proxy.host,
                    proxy.port,
                    proxy.secret,
                    proxy.source,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )

    def _load_candidates(self) -> list[MTProxy]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            active = db.execute(
                "SELECT host, port, secret, source FROM active_proxy WHERE singleton=1"
            ).fetchone()
            rows = db.execute(
                """SELECT host, port, secret, source FROM proxy_candidates
                   ORDER BY last_seen DESC LIMIT 500"""
            ).fetchall()
        result = []
        if active:
            result.append(MTProxy(**dict(active)))
        result.extend(MTProxy(**dict(row)) for row in rows)
        unique = {}
        for candidate in result:
            unique.setdefault(candidate.key, candidate)
        return list(unique.values())

    async def find_first_working(
        self,
        api_id: int,
        api_hash: str,
        exclude: set[tuple[str, int, str]] | None = None,
    ) -> MTProxy | None:
        exclude = exclude or set()
        try:
            fresh_candidates = await asyncio.to_thread(self._fetch_candidates)
            if fresh_candidates:
                await asyncio.to_thread(self._cache_candidates, fresh_candidates)
                cached_candidates = await asyncio.to_thread(self._load_candidates)
                candidates = fresh_candidates + cached_candidates
            else:
                candidates = await asyncio.to_thread(self._load_candidates)
        except (requests.RequestException, RuntimeError, sqlite3.Error) as exc:
            logger.warning("Could not refresh MTProto candidate feeds: %s", exc)
            try:
                candidates = await asyncio.to_thread(self._load_candidates)
            except sqlite3.Error:
                logger.exception("Could not load cached MTProto candidates")
                return None

        unique_candidates = {}
        for candidate in candidates:
            unique_candidates.setdefault(candidate.key, candidate)

        available = [
            candidate
            for candidate in unique_candidates.values()
            if candidate.key not in exclude
        ]
        # A small batch avoids spending the full timeout on every dead server
        # while keeping candidate checks bounded instead of launching hundreds.
        for offset in range(0, len(available), 3):
            batch = available[offset : offset + 3]
            tasks = {
                asyncio.create_task(
                    probe_telegram_proxy(candidate, api_id, api_hash)
                ): candidate
                for candidate in batch
            }
            try:
                pending = set(tasks)
                while pending:
                    done, pending = await asyncio.wait(
                        pending, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in done:
                        if task.result():
                            candidate = tasks[task]
                            logger.info(
                                "Found a Telegram-connectable MTProto proxy at %s:%s (%s)",
                                candidate.host,
                                candidate.port,
                                candidate.source,
                            )
                            return candidate
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        return None

    @staticmethod
    def _fetch_candidates() -> list[MTProxy]:
        found: dict[tuple[str, int, str], MTProxy] = {}
        errors = []
        with requests.Session() as session:
            session.headers["User-Agent"] = "CurrencyBot-MTProxy-Failover/1.0"
            for source, url in PROXY_FEEDS.items():
                try:
                    response = session.get(url, timeout=15)
                    response.raise_for_status()
                except requests.RequestException as exc:
                    errors.append(f"{source}: {type(exc).__name__}")
                    continue
                for link in PROXY_LINK_RE.findall(response.text):
                    params = parse_qs(urlparse(link).query)
                    host = params.get("server", [""])[0].strip()
                    port_text = params.get("port", [""])[0]
                    secret = params.get("secret", [""])[0].strip()
                    if not host or not port_text.isdigit() or not secret:
                        continue
                    port = int(port_text)
                    if 1 <= port <= 65535:
                        candidate = MTProxy(host, port, secret, source)
                        found.setdefault(candidate.key, candidate)
        if not found and errors:
            raise RuntimeError("; ".join(errors))
        return list(found.values())

    def _cache_candidates(self, candidates: list[MTProxy]) -> None:
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as db:
            db.executemany(
                """INSERT INTO proxy_candidates
                   (host, port, secret, source, last_seen) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(host, port, secret) DO UPDATE SET
                     source=excluded.source, last_seen=excluded.last_seen""",
                [
                    (item.host, item.port, item.secret, item.source, stamp)
                    for item in candidates
                ],
            )
