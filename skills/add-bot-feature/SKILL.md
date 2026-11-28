---
name: add-bot-feature
description: Add or change a user-facing Telegram workflow in CurrencyBot, including commands, buttons, conversation state, and alert interactions.
---

# Add a Telegram bot feature

Use this for changes to how users interact with the bot.

Trace the full interaction before editing: entry command or button, user-specific state, validation, success response, cancellation and back navigation, and failure paths. Keep Telegram event handling in `app/bot/`; put reusable business rules in Telegram-independent functions or use cases and persistence behind store interfaces in `app/currency/`. Update `app/main.py` only when dependency wiring or lifecycle changes. Keep dependencies pointed inward so business decisions do not require Telethon event objects.

Scope in-memory conversation state by chat and sender. For persistent user actions, enforce ownership in the database operation, not only in the displayed button. Alert delivery must remain one-shot and must use fresh prices. Keep blocking or CPU-heavy work off the asyncio event loop; chart rendering currently runs through `asyncio.to_thread`.

Keep prices in toman, preserve source and timestamp context where applicable, and retain explicit uncertainty language for forecasts. If persistence changes, account for the fact that history and alerts use the same configured SQLite database. Preserve existing data and provide a deliberate migration for incompatible schema changes.

Use Clean Code practices that help this flow remain understandable: clear names, focused methods, explicit inputs/outputs, and one place for each business rule. Introduce a pattern only for a concrete need (for example, a Repository port if it decouples a use case from SQLite, or a State object if conversation state becomes difficult to manage). Avoid turning every handler method or data class into a new abstraction.

Useful entry points: `app/bot/handlers.py`, `app/bot/alert_monitor.py`, `app/currency/alert_store.py`, and `app/main.py`. The repository currently has no checked-in automated test suite; report only checks actually performed.
