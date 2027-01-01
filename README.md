# QuantForge Pro | Algorithmic Trading & Risk Intelligence

**Version 3.2 · Indian equity research · Paper trading only**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Local%20storage-003B57?logo=sqlite&logoColor=white)
![Paper trading](https://img.shields.io/badge/Trading-Paper%20only-DC4560)
![Automated tests](https://img.shields.io/badge/Local%20tests-41%20passed-248B55)

QuantForge Pro is a local quantitative-finance research and virtual trading terminal for Indian equity markets. It brings market-data engineering, strategy evaluation, machine learning, portfolio risk analytics, financial news and simulated order execution together in a single FastAPI application.

The project supports actual Upstox market data for private research and a separately labelled synthetic demonstration mode. It never places broker orders, and software test results do not establish trading profitability.

**Developer:** Abhishek Hegde · [GitHub](https://github.com/Abhi-H06)

## System architecture

![QuantForge Pro V3.2 system architecture: live market feed, historical data pipeline, stock scanner, news, research engine, virtual execution and FastAPI browser terminal](docs/architecture.png)

[View the editable vector architecture (SVG)](docs/architecture.svg)

### Data flow

| Pipeline | Processing | Output |
| --- | --- | --- |
| Live market feed | V3 authorization → TLS WebSocket → binary LTPC subscription → Protobuf decoding → fresh-tick and exchange-status checks | Observed minute candles, rule-based signals and virtual fills |
| Historical research | Upstox daily candles → OHLCV validation → source tagging → SQLite | Six-strategy comparison, chronological backtesting, ML evaluation and portfolio analytics |
| Stock search and news | NSE/BSE instrument masters, selected-stock quote requests and news API | Searchable catalogue, watchlist, actual headlines, publication timestamps and lexical sentiment |
| Presentation and reporting | FastAPI routes → JavaScript browser workspace → local session archive | Charts, risk controls, diagnostics and CSV/JSON exports |

## Key capabilities

| Module | Features |
| --- | --- |
| Market scanner | Search provider NSE/BSE equity-segment instruments by symbol, company, ISIN or instrument key; filter and paginate results; select up to 10 instruments for a watchlist. |
| Live execution | Direct Upstox V3 authorization and WebSocket transport; diagnostics, bounded reconnection, observed minute bars and a long-only virtual trading ledger. |
| Strategy research | Six trading rules, chronological holdout comparison, independent evaluation windows, buy-and-hold reference, modelled fees and slippage. |
| ML intelligence | Logistic regression for next-day price direction, training-only scaling, chronological test data, majority-class baseline, confusion matrix and descriptive regime/anomaly diagnostics. |
| Portfolio risk | Equal-weight hypothetical portfolio, correlation, volatility, historical one-day 95% VaR, drawdown and illustrative stress shocks. |
| Financial news | Selected-stock Upstox news for the last seven days, source links, publication times, optional two-minute refresh and explainable lexical sentiment. |
| Data manager | Private daily Upstox history, validated local OHLCV CSV and isolated synthetic fixtures. Actual-only research rejects other dataset sources. |
| Session reports | SQLite session archives, CSV trades and JSON reports. A stopped or restarted session does not resume trading automatically. |
| System health | Token configuration, REST and authorization probes, socket status, received frames, market status, freshness and offline acceptance checks. |

## Quantitative strategies

| Strategy | Implemented rule (simplified) |
| --- | --- |
| SMA trend | Long entry when the fast simple moving average is above the slow average; exit when below. |
| EMA trend | Same trend logic using exponential moving averages. |
| RSI mean reversion | Entry below RSI 30; exit above RSI 65. |
| Channel breakout | Entry above the previous slow-period high; exit below the recent fast-period low. |
| MACD | Fast/slow EMA difference compared with its nine-bar EMA signal line. |
| Bollinger Bands | Entry below the lower two-standard-deviation band; exit at or above the moving average. |

Historical backtests generate signals from closed candles and simulate market fills at the next candle's open. Live-mode simulation uses closed observed minute bars and eligible ticks. Stops and targets in daily backtests are close-based; they are not assumed to fill at an intraday trigger price. All fills are simulated.

### Machine learning methodology

- **Inputs:** latest daily return, five-day return, twenty-day return, trailing twenty-day volatility and relative distance to the twenty-day mean.
- **Target:** whether the next daily close is higher than the current close.
- **Model:** `StandardScaler` + `LogisticRegression` in a scikit-learn pipeline.
- **Evaluation:** chronological approximately 70/30 split, with the boundary-crossing training label excluded; compare accuracy with a training-majority baseline and inspect the confusion matrix.
- **Scope:** ML and news sentiment are research diagnostics, not automated execution signals. The holdout must not be repeatedly tuned against and then presented as unseen performance.

### Risk controls

- Long-only simulated orders; whole-share position sizing and available-cash checks.
- Per-instrument allocation, stop-risk budget and an 80% portfolio exposure cap in the streaming simulator.
- Modelled transaction fees and slippage, stop-loss/target rules, drawdown kill switch and stale-tick rejection.
- Live-mode execution requires an open normal exchange segment, regular session hours, fresh exchange timestamps and sufficient warmup bars. Warmup resets after disconnects or minute gaps.
- The emergency halt blocks new entries and exits open virtual positions only when eligible fresh ticks arrive. Stopping the feed is not automatic liquidation.

## Technology stack

| Layer | Technology |
| --- | --- |
| Application | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Market integration | Upstox REST/V3, Requests, WebSockets, Protobuf |
| ML and statistics | Scikit-learn, Python statistics/math |
| Storage | SQLite |
| Frontend | HTML, CSS, native JavaScript |
| Testing and deployment configuration | unittest, GitHub Actions, Docker, Windows scripts |

## Installation — Windows / VS Code

### 1. Clone and install

```powershell
git clone https://github.com/Abhi-H06/-QuantForge-Pro.git
cd .\-QuantForge-Pro
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Alternatively, open the extracted project's inner `QuantForge_Pro` folder in VS Code. Run all commands in the folder containing `server.py` and `requirements.txt`. The main requirements already include the direct WebSocket transport dependencies; the older optional SDK is not required.

### 2. Optional: configure private Upstox access

Skip this step for the explicit synthetic demo and offline verification. For private actual-data research, create a local `.env` file:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Only copy the example if `.env` does not already exist. In the editor, privately insert your valid replacement read-only Analytics Token:

```dotenv
UPSTOX_ACCESS_TOKEN=YOUR_PRIVATE_REPLACEMENT_TOKEN
UPSTOX_INSTRUMENT_KEYS=NSE_EQ|INE848E01016
```

The instrument key is an optional initial watchlist seed; select more stocks through the browser. Save and close the editor. Never enter the secret token into chat, a screenshot, Git history or a public deployment. Revoke and replace previously exposed credentials.

### 3. Start the server

```powershell
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8003
```

Open [http://127.0.0.1:8003/advanced](http://127.0.0.1:8003/advanced). Keep the terminal running. If the port is busy, stop the old server or use another port and update the browser URL.

The included `setup.cmd` and `start.cmd` are Windows convenience scripts. The separate original synthetic workspace is available at [/demo](http://127.0.0.1:8003/demo).

## Usage workflow

1. **Market Scanner:** browse or search the official instrument catalogue, select stocks and fetch selected quotes. Up to ten instruments may be selected for streaming. A quote retrieval time is not an exchange trade time.
2. **System Health:** test private Upstox REST and V3 authorization. These probes do not establish a working live socket.
3. **Live Execution:** start a private paper session during an eligible trading session. Check `CONNECTED`, incoming frames, `NORMAL_OPEN` status and fresh exchange trade timestamps; allow warmup before evaluating signals. Stop the session before changing the subscribed watchlist.
4. **Data Manager:** import completed daily candles or an authorized CSV with `time,open,high,low,close,volume` columns, 105–5,000 unique dates. Keep the source mode explicit.
5. **Strategy Research / ML Intelligence:** select the imported provider dataset in actual-only mode, evaluate strategies or train the baseline classifier. Portfolio risk requires 2–10 distinct datasets and at least 30 overlapping dates.
6. **News Analysis:** fetch actual articles for selected stocks; optionally enable refresh while viewing the page. Empty results and request errors are displayed as such, never replaced by invented news.
7. **Session Reports:** review and export simulated orders and session snapshots locally.

### WebSocket diagnostics

| State | Interpretation / action |
| --- | --- |
| IDLE | No private streaming session has started. |
| AUTHORIZING / CONNECTING | Obtaining a one-time provider URL / opening a socket. |
| CONNECTED, zero frames | Transport opened, but incoming decoded market data has not yet been established. |
| CONNECTED, stale prices or NORMAL_CLOSE | Not eligible for live simulation. Confirm the exchange is open and exchange timestamps are fresh. |
| 401 / 403 | Check account status, token validity and permissions; restart with a replacement token when needed. |
| 429 | Provider rate limit; stop duplicate sessions and retry later. |
| RECONNECTING / FEED ERROR | Review safe diagnostic details; correct the underlying error before restarting. |

The current implementation intentionally gates execution to normal weekday cash-market hours (09:15–15:30 IST) plus provider segment status; special sessions and auctions are excluded. LTPC-derived bars are observed prices, not exchange-certified OHLCV, and official volume is not reconstructed.

## Project structure

```text
QuantForge-Pro/
├── backend/
│   ├── engine.py          # Strategy rules and historical simulator
│   ├── stream.py          # Live transport and virtual execution
│   ├── feed_protocol.py   # Binary subscription and Protobuf decoding
│   ├── provider.py        # Catalogue, authorization and news
│   ├── market.py          # Provider quote adapter
│   ├── research.py        # Strategy, ML, portfolio and sentiment analytics
│   └── verification.py    # Offline acceptance checks
├── static/                # HTML, CSS and JavaScript workspaces
├── tests/                 # Automated regression tests
├── examples/              # Synthetic demonstration CSV
├── docs/
│   ├── architecture.png   # High-resolution architecture diagram
│   └── architecture.svg   # Editable vector source
├── .github/workflows/     # CI test configuration
├── .env.example           # Blank credential template
├── .gitignore
├── Dockerfile
├── requirements.txt
├── setup.cmd
├── start.cmd
├── server.py              # FastAPI application and SQLite integration
└── README.md
```

## Testing and validation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Then run the app and open **System Health → Run Demo Verification**. No token is required for this synthetic acceptance test.

| Validation | Status |
| --- | --- |
| Automated suite | 41/41 passed in development and reported passed on the locally installed GitHub copy. |
| Offline acceptance checks | 9/9 passed on the user's local V3.2 dashboard, using synthetic fixtures. |
| Local WebSocket regression | Binary Protobuf frames exercised through a loopback connection. |
| Upstox actual-data integration | REST quotes and historical import observed in V1; actual V3.2 provider news and stock selection observed locally. |
| External V3.2 WebSocket and actual-market paper execution | Implemented; market-hours validation pending. |
| Profitability / production deployment | Not established; no real orders or production security audit. |

The test suite covers strategy execution, accounting, risk limits, data-source separation, catalogue search, news parsing, archival behaviour and error handling. Local fixtures and a loopback socket do not prove external feed availability. Full development-environment browser testing was limited by navigation policy. Docker/CI configurations are provided, not a production deployment claim.

## Data privacy and limitations

- This is a localhost-only educational research application, not investment advice or a live-money trading product.
- Keep `.env`, `.venv/`, `private/`, database files, actual market datasets, downloaded news and private session reports out of the public repository. Use a clean source checkout for publication. Only share authorized data; the supplied synthetic fixtures are intended for demos.
- Actual-data requests never silently fall back to generated prices. External data may be delayed, unavailable, limited by the provider or restricted to private use.
- Whole-share sizing, simulated costs and simplified execution are not a model of every broker charge, lot size, corporate action, exchange restriction or market impact. Historical strategy and ML results are not guarantees of future performance.
- The sentiment model is a small word-scoring baseline; it is not FinBERT and does not reliably interpret context, negation or sarcasm.

## Official API references

- [Upstox Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/)
- [Instruments](https://upstox.com/developer/api-documentation/instruments/)
- [V3 WebSocket authorization](https://upstox.com/developer/api-documentation/get-market-data-feed-authorize-v3/)
- [V3 market data feed](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/)
- [Historical candles V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/)
- [News API](https://upstox.com/developer/api-documentation/get-news/)

---

**QuantForge Pro · Abhishek Hegde** — built as a practical exploration of fintech engineering, quantitative research, data pipelines and financial risk management.
