---
name: market-data-and-storage
description: Change NerkhAra integration, price/history normalization, SQLite caches, charts, forecasts, or alert persistence in CurrencyBot.
---

# Change market data or persistence

Use this when a change touches provider data, historical prices, forecasting, charts, or SQLite.

Keep the provider boundary explicit: `NerkhAraProvider` is an Adapter from NerkhAra's API into the application contract. It maps API identifiers and validates payload shape and units; consumers should not duplicate raw API parsing. Preserve the four supported symbols (`USD_IRR_FREE`, `GOLD_18K_IRR`, `EUR_IRR_FREE`, `GBP_IRR_FREE`) and their labels. Prices are shown in toman while the API reports `IRT`; make any unit assumptions or conversion explicit.

Handle malformed, missing, and stale upstream data intentionally. Stale latest prices must not trigger alerts. Keep provider update timestamps in UTC and interpret cached history dates in `Asia/Tehran`. History refresh/fallback currently retains 180 days and serializes refreshes per symbol; change these behaviors only when required by the requested feature.

Forecasts use chronological walk-forward evaluation against a hold-last-price baseline. Avoid future-data leakage and keep reported errors/ranges tied to held-out backtests. Chart rendering uses Matplotlib's non-interactive Agg backend and a lock; preserve safe concurrent rendering.

`SQLiteHistoryCache` and `SQLiteAlertStore` share the configured database file. They act as persistence adapters/repositories. Keep SQL and row mapping inside these classes, use parameterized SQL, preserve existing records, and provide deliberate schema migration logic for incompatible changes. Do not inspect or expose runtime database contents.

Keep core calculations and market-data rules independent of HTTP, Telethon, and SQLite. Introduce or strengthen a port (such as `CurrencyProvider` or a history repository protocol) when it creates a useful seam for substitution or isolated verification; avoid interfaces that have only one trivial caller and no meaningful boundary. Forecast algorithms can use a Strategy only if multiple interchangeable models or selection behavior are actually needed. Keep orchestration in a use case/service and construction in `app/main.py` when that separation makes dependencies clearer.

Useful entry points: `app/currency/api_client.py`, `history_cache.py`, `forecast.py`, `chart.py`, `alert_store.py`, and `app/bot/alert_monitor.py`. The repository currently has no checked-in automated test suite; report only checks actually performed.
