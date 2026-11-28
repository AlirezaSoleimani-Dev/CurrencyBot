# Architecture and design guidance

## Current structure

The application is a small asynchronous Telegram bot with an external market-data provider and local SQLite persistence.

- `app/main.py` is the composition root: it loads configuration, constructs the provider, caches, stores, service, handlers, and Telegram client, then manages task lifecycle.
- `app/bot/` is the delivery/presentation layer. `CurrencyBotHandlers` routes Telegram messages and currently contains chart, forecast, and alert interaction orchestration. `monitor_price_alerts` is a background application workflow that also delivers through Telethon.
- `app/currency/` contains provider adaptation, price formatting, history caching, forecasting, chart rendering, and SQLite persistence.
- `NerkhAraProvider` implements `CurrencyProvider`, providing an existing port/adapter seam for current prices. It also exposes history fetching, while `SQLiteHistoryCache` is coupled to its concrete class.
- `SQLiteAlertStore` and `SQLiteHistoryCache` encapsulate SQL and are repository-like adapters. `CurrencyService` is currently a thin pass-through to the provider.

The current design is layered, but it is not a strict Clean Architecture implementation. In particular, `handlers.py` has a broad set of responsibilities and depends on concrete services and stores; some user-facing workflows and message construction live in the handler. Several cross-layer contracts are plain dictionaries. `models.py` is currently empty. These are opportunities for gradual improvement, not reasons to rewrite the project before a feature needs it.

## Desired dependency direction

Keep the dependency direction moving toward the center:

1. **Delivery layer:** Telethon events, buttons, and message/file sending. Translate Telegram input into application calls and translate results into Telegram responses.
2. **Application layer:** use cases that coordinate price lookup, chart/forecast requests, and alert creation/listing/cancellation. They accept explicit values and depend on small ports, not Telegram event objects or SQL.
3. **Domain logic:** currency/alert rules and forecast calculations, independent of Telethon, HTTP clients, environment variables, and SQLite.
4. **Infrastructure:** NerkhAra HTTP integration, SQLite implementations, chart rendering library details, and Telethon client construction.

Dependencies are supplied from the outside. `app/main.py` should remain the composition root and wire concrete adapters to application-facing interfaces. Do not move code into new layers unless that improves an actual dependency boundary or makes a cohesive workflow easier to reason about.

## Practical Clean Code rules

- Keep each function focused on one decision or transformation. Extract helpers when they name a meaningful step, not just to shorten a method.
- Make inputs, outputs, and units clear. Replace repeated or stable dictionary shapes with dataclasses or typed structures when this reduces ambiguity across multiple callers; do not model every local value.
- Validate untrusted input at the boundary: Telegram text, environment configuration, provider JSON, and database rows. Keep domain invariants explicit and avoid duplicating them across handlers and persistence code.
- Keep I/O at the edges. Forecasting and parsing/formatting rules should be runnable with ordinary values and should not make network, Telegram, or database calls.
- Handle expected failures deliberately and log unexpected failures with useful context. Do not swallow cancellation of async tasks.
- Keep user-facing strings, units, attribution, stale state, and time zones consistent across price, chart, forecast, and alert flows.
- Prefer cohesive classes with clear responsibilities over one class per file/function. A small project does not need enterprise-scale layering.

## Patterns that fit when justified

Use the pattern when its problem exists; no pattern is mandatory by name.

- **Adapter:** use for external systems. `NerkhAraProvider` already adapts NerkhAra's response to the application-facing price contract. Keep provider-specific identifiers and payload details inside it.
- **Repository / port and adapter:** use when application rules should not depend on SQLite or when storage needs another implementation. The existing SQLite store/cache classes already encapsulate much of this role; add a protocol at the application boundary when it provides a real decoupling or verification benefit.
- **Strategy:** useful if forecast algorithms become genuinely interchangeable or selection rules grow. The current single forecast function does not need a strategy hierarchy.
- **State machine:** useful if multi-step Telegram conversations gain enough transitions that the handler's state dictionary becomes error-prone. The current small alert setup can remain simple while transitions are few; any state must be isolated by chat and sender.
- **Dependency injection / composition root:** already used in `main.py` by constructing dependencies and passing them into handlers and services. Keep construction centralized rather than using global service locators.
- **Factory:** introduce only if object creation has meaningful branching or configuration complexity. Do not add a factory around a single constructor call.

## Incremental improvement path

For a feature that touches a crowded boundary, extract only the behavior needed by that feature. A useful direction is to move workflow decisions out of `CurrencyBotHandlers` into Telegram-independent use cases, define small typed contracts where data currently crosses several layers as dictionaries, and type storage dependencies against narrow protocols rather than concrete implementations. Preserve current behavior and SQLite data during such changes. Do not combine unrelated refactors with feature work.

## Constraints to preserve

- Four supported provider symbols and their API mappings; displayed values are in toman while the API unit is `IRT`.
- Source attribution, freshness/staleness, UTC provider timestamps, and Tehran-local history dates.
- Forecast walk-forward evaluation against the hold-last-price baseline and explicit user-facing uncertainty.
- Fresh-only, one-shot alerts with user ownership checks.
- A shared configurable SQLite database file for history and alerts, with deliberate additive schema changes or migrations.
- Async task cancellation, and offloading CPU-heavy chart rendering from the event loop.
- Secrets, Telethon session data, and runtime database contents remain private.
