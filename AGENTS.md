# Repository guidance for coding agents

## Project shape

This is a Python 3.14 Telegram bot built with Telethon. It fetches Iran free-market prices from NerkhAra, sends prices and charts, produces a seven-day estimate, and stores one-shot price alerts and historical data in SQLite.

- `app/main.py`: dependency wiring, MTProto proxy configuration, client lifecycle, and alert monitor startup.
- `app/config.py`: environment configuration. Never print or commit `.env` values.
- `app/bot/`: Telegram message handling, buttons, messages, and scheduled alert delivery.
- `app/currency/`: provider integration, service interfaces, formatting, history cache, chart rendering, forecasts, and alert persistence.
- `scripts/get_mtproxy.py`: networked proxy discovery; on explicit interactive confirmation it edits `.env`.
- `Dockerfile`, `compose.yaml`: container deployment and persistent `/data` volume.

Task-specific workflows live in [`skills/add-bot-feature/SKILL.md`](skills/add-bot-feature/SKILL.md) and [`skills/market-data-and-storage/SKILL.md`](skills/market-data-and-storage/SKILL.md). Read the relevant one for that type of change; these skills supplement this repository-wide guidance.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the current architecture assessment and the intended direction for Clean Code, Clean Architecture, and design patterns.

## Working rules

- Keep Telegram interaction logic in `app/bot/`, provider and market-data logic in `app/currency/`, and runtime wiring in `app/main.py`.
- Preserve the provider's four supported symbols and their mapping to API identifiers. Prices are displayed in toman although NerkhAra identifies its API unit as `IRT`; keep conversion and unit assumptions explicit.
- Preserve source attribution, update timestamps, stale-data handling, and the distinction between Tehran-local history dates and UTC provider timestamps.
- Treat forecast output as an estimate. Preserve the walk-forward comparison against the hold-last-price baseline and the user-facing uncertainty language when changing forecasting behavior.
- SQLite database paths are configurable and persistent. `SQLiteHistoryCache` and `SQLiteAlertStore` currently use the same configured database file. Make schema changes additive or provide a deliberate migration path; do not delete user data as part of routine changes.
- Alert delivery should only use fresh prices, should enforce per-user ownership for listing/cancellation, and should remain one-shot. Keep long or blocking work off the asyncio event loop where appropriate (chart rendering already uses `asyncio.to_thread`).
- Keep credentials, proxy secrets, session files, and runtime databases out of source control and logs. Do not inspect `.env` contents unless the task specifically requires handling them; never include secret values in output.
- Keep dependency changes in `pyproject.toml` and `uv.lock` consistent. The supported Python version is 3.14; Docker uses the same version.
- Prefer small changes that fit existing interfaces. Avoid adding a new framework or service without a concrete need.
- Apply Clean Code principles pragmatically: use names that reveal intent, keep functions focused, validate at boundaries, and avoid duplicated business rules. Prefer explicit data contracts over loosely shaped dictionaries when a stable contract is useful.
- Keep dependencies pointing inward. Telegram/Telethon and HTTP/SQLite details belong at the edges; business rules should be callable without Telegram events or a live database where practical. Put object construction in the composition root (`app/main.py`) and pass dependencies in.
- Add a design pattern only when it addresses a real variation, dependency, or complexity. Prefer the simplest implementation that keeps a clear seam; do not add interfaces, factories, managers, or layers solely to label the code as Clean Architecture.
- When touching legacy code, improve the relevant boundary incrementally. Do not perform broad architectural rewrites unrelated to the requested behavior.

## Local commands

- Install locked dependencies: `uv sync --frozen`.
- Run locally: `uv run python -m app.main` (requires valid environment configuration).
- Run in Docker: `docker compose up --build -d`.
- There is currently no checked-in automated test suite. Do not claim tests passed unless tests are added or a requested verification command is run. For changes, use focused static inspection or a narrowly scoped manual check where feasible.

## Before finishing

Summarize changed files, behavior, and any operational or data compatibility considerations. Mention verification performed and any remaining limitation. Do not expose secrets or runtime database contents.
