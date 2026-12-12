# Freqtrade Render — PhoenixPrecisionV7_B — Bybit USDT Perpetual Dry-run

This package runs the unchanged `PhoenixPrecisionV7_B` strategy on **Bybit USDT linear perpetual futures**. Bybit is used for candles, orderbook data, market prices, and (when live trading is deliberately enabled in a future package) order execution. Binance is not configured.

## Safety and current mode

- Startup forces `dry_run=true` and refuses to start if the selected profile is not dry-run. No real orders are submitted by this package.
- $1,000 simulated wallet, USDT stake currency, isolated futures, 5-minute timeframe, maximum 3 open trades, and 0.0005 configured fee are retained.
- The strategy source is copied byte-for-byte from the original file. SHA-256: `1004ea8ea6d7b038ca66810c3e8573b4e1f9711184a988b157fc4f571a82db21`.
- The strategy's existing 10x leverage callback is unchanged. Actual exchange leverage availability is market- and account-dependent.
- Four static pair profiles are included. `active_15` is the default.

## Bybit data and rate-limit settings

- Exchange: `bybit`; market type: USDT linear perpetual futures; margin: isolated.
- Freqtrade-tested Bybit WebSocket capability is enabled for both OHLCV candles and orderbook (`enable_ws.ohlcv=true`, `enable_ws.orderbook=true`).
- CCXT rate limiting remains enabled for both sync and async clients. No custom aggressive request rate is configured.
- Bybit WebSockets reduce repeated polling for supported streams, but initial candle history, market metadata, and fallback/recovery requests may still use REST. No exchange can be guaranteed never to rate-limit a shared hosting IP.
- Bybit documents a default HTTP IP limit of 600 requests per 5 seconds and separate per-UID endpoint limits. The application is not designed to run near that ceiling.

## Pair profiles

Set `PAIR_PROFILE` to `active_15` (default), `backtest_3`, `backtest_10`, or `backtest_8`. The active 15 symbols are retained in their existing order:

1. SOL/USDT:USDT
2. DOGE/USDT:USDT
3. NEAR/USDT:USDT
4. SUI/USDT:USDT
5. AVAX/USDT:USDT
6. ADA/USDT:USDT
7. ETH/USDT:USDT
8. UNI/USDT:USDT
9. BNB/USDT:USDT
10. APT/USDT:USDT
11. OP/USDT:USDT
12. XRP/USDT:USDT
13. FIL/USDT:USDT
14. ETC/USDT:USDT
15. INJ/USDT:USDT

Freqtrade validates the configured markets against Bybit when it starts. If Bybit has delisted, restricted, or otherwise does not expose any configured contract to this account/region, startup will identify the unavailable pair; do not silently replace it.

## Render setup

1. Keep the existing Render service, plan, persistent disk, and API secrets. Do not delete the disk or database.
2. Extract this ZIP and copy the **contents inside `freqtrade-render/`** into the root of the same GitHub repository, replacing the previous package files.
3. Keep the existing Render Docker settings: Dockerfile path `./Dockerfile`, context `.`, and no overriding start command. Keep the disk mounted at `/var/data`.
4. Keep `PAIR_PROFILE=active_15`, `FREQTRADE__DRY_RUN=true`, and `FREQTRADE__DB_URL=sqlite:////var/data/tradesv3.dryrun.sqlite`.
5. Keep the four existing secrets: `FREQTRADE_API_USERNAME`, `FREQTRADE_API_PASSWORD`, `FREQTRADE_JWT_SECRET`, and `FREQTRADE_WS_TOKEN`.
6. No PowerShell command or laptop-side process is required. GitHub upload and Render deployment are the only deployment steps.

## Bybit API keys

- For the current dry-run mode, public Bybit market data works without API credentials; `BYBIT_API_KEY` and `BYBIT_API_SECRET` are optional and should be left blank for now.
- This package intentionally remains dry-run. Do not switch `FREQTRADE__DRY_RUN` to false.
- If a separate live-trading package is approved later, create a dedicated Bybit API key with only the required derivatives permissions (read/write, Contract Orders, Contract Positions), and preferably restrict it to the Render service's stable outbound IP if one is available. Never paste API secrets into chat or commit them to GitHub.
- Bybit Futures in Freqtrade supports isolated futures and sets One-way position mode on live startup. Use a dedicated Bybit subaccount for the bot; do not mix manual positions with bot-managed positions.

## Persistent database and monitoring

- SQLite remains at `/var/data/tradesv3.dryrun.sqlite`; the ZIP contains no database and does not overwrite the existing disk.
- Open `/memory` on the Render service to view sampled process-tree RAM, peak RAM, uptime, and process count. Render Metrics remains authoritative for container memory.

## Optional strategy modules

The strategy optionally imports `core.meta_labeler`, `ml.kalman_filter`, and `ml.hmm_regime`. They are not included in the original Render package; the strategy catches import failures and uses fallback behavior. If the laptop backtest had these modules, exact backtest parity is not established until their exact tested files are supplied.

## Verification

Run `scripts/verify-package.sh` after extraction. It checks the original strategy SHA-256, all four profile invariants, Bybit exchange selection, both WebSocket streams, JSON validity, Python syntax, and shell syntax. A real Docker build and live Bybit connection still need to be confirmed by Render deployment logs.
