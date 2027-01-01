# QuantForge Pro V3.2 — actual-data research terminal

A local, private algorithmic-trading research and virtual execution platform for Indian equities. **Paper trading only. No broker order endpoints.** No evidence of profitability is implied by the software tests.

## What changed from V3.1

- Default workspace is the real-data terminal (`/advanced`). `/demo` is the separate original synthetic research workspace. No silent switch from provider data to generated prices.
- Browse the official Upstox NSE and BSE beginning-of-day equity-segment instrument masters. Search symbol, company, ISIN, or key; filter exchange; paginate; add up to 10 instruments to a local browser watchlist. The master includes other equity-segment securities; not every listing is an ordinary company share. Refresh cached instrument records at least daily; a stale cache is labelled explicitly.
- Direct Upstox V3 transport: authorize through REST, establish a TLS-verified WebSocket with the returned single-use URL, send a binary LTPC subscription, decode documented protobuf fields, and retry transient failures. Displays stage, frame count, last frame time, exchange last trade time, market segment status and error hints. Does not use the old SDK streamer.
- Selected-stock V3 REST price snapshots and historical daily candle imports. Quote retrieval time is not exchange trade time. Historical data is stored privately in SQLite. Actual-only strategy, ML and portfolio analysis rejects synthetic and local CSV datasets server-side when requested.
- Upstox `/v2/news` retrieves articles for selected instruments from the last seven days, with headings, summaries, publication times, links, pagination and optional two-minute refresh. Sentiment is the existing explainable word-score applied to actual headlines and summaries; not FinBERT or a proven news trading signal.
- Preserves six strategies, chronological backtesting, machine learning baseline, portfolio risk, session archives, simulated fills, kill switch, exports and isolated demo verification.

## Windows installation (Python 3.12)

1. Stop previous QuantForge servers (`Ctrl+C`). Extract this full ZIP into a separate folder, open the inner `QuantForge_Pro` folder in VS Code.
2. In the VS Code PowerShell terminal:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The previous optional SDK is no longer necessary. The main requirements now contain `protobuf` and `websockets`. Do not install an unrelated SDK just to connect the feed.

3. Optional: after both old and new servers are stopped, copy your existing `quantforge.db` from V3.1 into the new project directory to keep datasets and reports. Back it up first. Never add it to Git.
4. Run `notepad .env` in the project folder. Inside Notepad, add the following, replacing the placeholder privately with a **valid replacement** read-only Analytics Token. Rotate any token you previously exposed. Do not paste a token into the terminal or chat.

```dotenv
UPSTOX_ACCESS_TOKEN=YOUR_PRIVATE_REPLACEMENT_TOKEN
UPSTOX_INSTRUMENT_KEYS=NSE_EQ|INE848E01016
```

The second variable is an optional initial watchlist seed. Choose additional stocks on the website. Save and close Notepad.

5. Start the application:

```powershell
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8003
```

Visit <http://127.0.0.1:8003/advanced>. `setup.cmd` and `start.cmd` are equivalent convenience scripts. Keep the terminal running. If port 8003 is busy, stop the old instance or use `--port 8004` and change the browser URL.

## Actual-data workflow

1. **Market scanner**: wait for the official catalogue to download, search `NHPC`, `RELIANCE`, `INFY`, or any listed instrument. Add stocks (up to 10), then click Fetch selected quotes. A REST snapshot may be stale outside market hours.
2. **System health**: Test private Upstox REST, then Test V3 authorization. Authorization does not verify the socket itself. The URL and token remain server-side.
3. **Live execution**: select Private Upstox WebSocket (default), choose an SMA strategy and virtual capital, and start a new session. Look for `CONNECTED`, received frames, the appropriate segment's `NORMAL_OPEN`, and current exchange trade timestamps. Stop the session before changing the subscribed watchlist. No synthetic fallback on error.
4. **Data manager**: use a search result's History button, choose completed dates before today, import at least 105 daily candles (two years is a useful example). Under Research data mode choose Actual Upstox history only (default). Select an imported dataset in Strategy research or ML intelligence. Portfolio risk requires 2–10 datasets with overlapping dates. Local CSV provenance is unverified; choose that mode explicitly. Demo data is a separate choice.
5. **News analysis**: use selected stocks and Fetch stock news. Enable auto-refresh while viewing the page if desired. Empty results remain empty, and failed requests display errors rather than invented news.
6. **Session reports**: export saved private virtual sessions as CSV or JSON. Stop feed ends collection, not an automatic liquidation. Kill switch blocks entries and simulates liquidation only on the next eligible fresh ticks.

## WebSocket troubleshooting

| State | Meaning / action |
| --- | --- |
| AUTHORIZING | Requesting one-time URL from Upstox. |
| CONNECTING | Authorization succeeded, socket handshake in progress. |
| CONNECTED, zero frames | Socket open but no decoded provider payload yet. Check again; connection alone is not proof of live prices. |
| CONNECTED, NORMAL_CLOSE, stale tick | Market closed / last available snapshot, not live trading. No fresh fills. |
| HTTP 401 | Replace invalid/expired/revoked token; restart. |
| HTTP 403 | Check account activation and token permission. |
| HTTP 429 | Rate limit; stop other sessions and retry later. |
| RECONNECTING | Bounded exponential backoff; new authorization for each attempt. |
| FEED ERROR | See the exact safe diagnostic on the live page; stop and restart after correcting the issue. |

Only fresh trade timestamps, a normal exchange session, and adequate closed observed minute bars permit simulated execution. Tick-derived bars are not exchange-certified OHLCV; no official volume is reconstructed from LTPC. Normal cash-market execution is conservatively gated to weekdays and the regular 09:15–15:30 IST session; exchange-reported status is also required. This intentionally excludes special sessions and auctions. Different securities can trade infrequently; no guarantee of a continuous tick stream. Warmup restarts after disconnects/gaps. Limit 10 concurrent selected instruments in this app; catalogue browse is not limited to ten. Whole-share sizing and modelled fees/slippage are simplified; real securities may have lot-size or settlement restrictions. No orders are submitted.

## Test results and limitations

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

41 backend tests passed in the development environment. These include a real loopback WebSocket with binary provider-format fixture frames (not an external Upstox session), catalogue caching and search, selected quotes, real-news response parsing, actual-mode provenance checks, error handling, risk controls, and prior regression tests. JavaScript syntax and DOM identifier consistency were checked. The isolated nine-check demo acceptance test is included. Live external Upstox calls could not be verified: the development environment could not reach the public catalogue and browser localhost navigation was blocked by policy. The Windows environment and actual news, catalogue, and market-hours WebSocket must be verified locally using your account. No claims of live profitability, all-stock simultaneous streaming, production readiness, or successful real-world fills.

## Security and publication

Localhost only; do not deploy private market data or expose mutable APIs on the public internet. Use only authorized data. Keep `.env`, `private/`, databases, private datasets, downloaded news, reports, and `.venv/` out of GitHub. The synthetic CSV and demo are intentional public-safe fixtures. For GitHub, update the clean source repository, not your runtime data folder. Review `git status`, `git diff --cached --stat`, and Git history before pushing. Rotate exposed credentials. Docker and CI files are included for development; cloud production and security audits are out of scope.

## Official provider references

- [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/)
- [Instrument catalogue](https://upstox.com/developer/api-documentation/instruments/)
- [V3 WebSocket authorization](https://upstox.com/developer/api-documentation/get-market-data-feed-authorize-v3/)
- [V3 feed format](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/)
- [V3 historical candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/)
- [News API](https://upstox.com/developer/api-documentation/get-news/)
