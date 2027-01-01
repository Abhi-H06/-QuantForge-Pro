# QuantForge Pro V3.1 — local quantitative research terminal

A complete standalone release based on V3, with a unified data workspace, independent ML dataset selection and a non-destructive offline acceptance check. No real-money trading or broker order routes. Not a proven profitable strategy, production trading system or financial advice.

## Windows quick start

1. Stop the old server with Ctrl+C. Keep the old project as a backup. Extract this ZIP and open the inner `QuantForge_Pro` folder (the one containing `server.py`).
2. Double-click `setup.cmd`, then `start.cmd`, or run these commands from the VS Code PowerShell terminal:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-live.txt
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8003
```

3. Open http://127.0.0.1:8003/advanced. First select System health → Run demo verification. Expect 9 / 9 synthetic checks. It does not modify your active session, private datasets or broker account. The original research dashboard remains at http://127.0.0.1:8003/.
4. Live execution: select Synthetic accelerated feed, SMA, 100000 virtual capital, fast 5, slow 15, allocation 25%, risk 1%, stop 3%, target 7%, drawdown 10%. Click Start new session. Wait for 16 closed simulated minute bars (about 34 seconds in demo) before expecting eligible signals. Trades depend on signals and risk limits; the entry column reports sizing rejections. Stop feed freezes positions; Halt exits on fresh eligible ticks only, and cannot execute after the feed is stopped.
5. Test the Strategy research, ML intelligence, Portfolio risk and News analysis views. Stop the session and open Session reports; inspect the saved session and download CSV or JSON locally.

## Migrating your private data

Stop both servers before copying files. If desired, copy the existing `quantforge.db` from the previous project into the new inner folder before first launch. The schema adds a new archive table; original datasets and daily replay are preserved. V2 advanced sessions were in-memory and cannot be reconstructed from the database. Do not copy the old `.venv` or any exposed/revoked API token. The ZIP contains no token or private database.

## Private Upstox connection

Demo requires no account or token. For authorized private market data, create `.env` from `.env.example` (setup.cmd does this if missing):

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

In the editor, not PowerShell, set:

```dotenv
UPSTOX_ACCESS_TOKEN=YOUR_NEW_PRIVATE_TOKEN
UPSTOX_INSTRUMENT_KEYS=NSE_EQ|INE848E01016
```

Replace the placeholder privately. Revoke and replace any token previously shared. You can configure up to 10 verified NSE equity instrument keys separated by commas. Do not paste tokens into chat, console commands, screenshots or GitHub. Restart after changing the file. In System health click Refresh diagnostics and Test private Upstox REST. REST success is not WebSocket success. In Market scanner, Fetch configured quotes retrieves snapshots whose last-trade timestamps may be unknown. In Data Manager (sidebar), import authorized historical candles for private analysis. The default date range is approximately two years ending yesterday in India. Successful imports automatically select the new dataset in Strategy research and ML. You can also import an authorized daily CSV. Choose your desired datasets in each workspace. Select Private Upstox WebSocket in Live execution during a normal open market session; actual live connectivity, freshness and warmup must be verified locally. No synthetic fallback when live fails. SDK installation alone does not prove connection.

Official references:
- https://upstox.com/developer/api-documentation/analytics-token/
- https://upstox.com/developer/api-documentation/streamer-function/
- https://upstox.com/developer/api-documentation/v3/get-market-data-feed/
- https://upstox.com/developer/api-documentation/ltp-v3/
- https://upstox.com/developer/api-documentation/api-usage-policy/

## Workspaces

| View | Function |
|---|---|
| Live execution | Multi-asset paper engine, observed minute candles, active settings, risk sizing, fee/slippage accounting, freshness gates, kill switch |
| Market scanner | Filter active feed signals by strategy output and instrument; read-only configured Upstox quote snapshots |
| Strategy research | Six rules (SMA, EMA, RSI, breakout, MACD, Bollinger), held-out comparison and fixed-parameter chronological windows |
| ML intelligence | Logistic regression next-day direction baseline, chronological test, majority baseline and confusion matrix; descriptive regime/volatility/anomaly diagnostics |
| Portfolio risk | Equal-weight portfolio correlation, historical VaR, volatility, drawdown and illustrative stress shocks |
| News analysis | Manual headline lexicon sentiment, not a live news API or an order signal |
| Session reports | SQLite checkpoints, recent fill CSV, JSON snapshots and archived equity curve |
| System health | Local API, database, SDK presence, token presence, key format, feed/market status, fresh-symbol count and explicit REST probe |
| Data manager | Unified Upstox history and local daily CSV imports, dataset provenance and counts |
| Original dashboard | V1 daily synthetic replay, detailed individual backtest, risk view and daily CSV/Upstox historical imports |

## Architecture and storage

```
Synthetic ticks / Upstox private WebSocket -> observed minute bars
  -> signal engine -> paper ledger / shared risk limits -> dashboard
                                      | -> SQLite session archive
CSV / authorized Upstox daily candles -> validation -> SQLite -> research / ML
Upstox REST quotes -> separate read-only snapshot monitor
```

Python, FastAPI, SQLite, scikit-learn, native JavaScript and Canvas. No Node frontend build required. One local server process only. The archive keeps up to 100 sessions, each with up to 2,000 recent fills, 500 equity points and recent candles. It checkpoints around every 10 seconds while active and on start, stop, kill and graceful shutdown. A sudden crash may lose the latest checkpoint interval; archived state is never automatically resumed, and open positions are marked rather than force-liquidated. Export reports privately. Original single-asset daily replay still persists and restarts paused.

## Research assumptions and limitations

- Long-only, whole-share paper orders, no leverage, derivatives, broker order routing or real capital. The simulator uses estimated fees and adverse slippage, not real execution, liquidity or all taxes. Stop and drawdown limits do not guarantee loss bounds. Live marks can be stale; tick-derived bars are observed samples, not full exchange OHLC or volume. Gaps reset warmup. Real trading needs separate compliance, operational and security review; it is not enabled here.
- Backtests use completed bars and next-open fills. Pick parameters on development data only, not repeatedly on the holdout. Chronological windows use fixed parameters, not parameter-optimized walk-forward research. No VWAP without reliable volume. No verified predictive strategy; ML accuracy is not trading profit. Corporate action adjustment is not guaranteed. Portfolio calculations are hypothetical and exclude rebalancing costs. News scoring does not understand context or negation reliably.
- Use only licensed or authorized data. Do not expose this local app or your private market data publicly. Use synthetic data for portfolio demos. Never publish `.env`, database files, private CSVs, or session exports. No production authentication, security audit, or cloud deployment verification. The existing Docker recipe is for local demo/historical use only, without live SDK.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

29 automated backend tests passed in the build environment (Python 3.13), including CSV-to-research integration and isolated acceptance tests. The nine synthetic checks passed with 10 virtual fills over 80 simulated minutes before the halt test. Both frontend JS files passed syntax validation. A local HTTP server started and responded; browser navigation was blocked by administrator policy. Live Upstox account/SDK, Windows launchers, Docker/CI and full browser testing still require local verification. The attempted headless browser navigation was blocked by the environment administrator policy. The GitHub Actions workflow is provided but has not run on GitHub.

For a local Docker demo, if Docker is already installed:

```powershell
docker build -t quantforge-pro .
docker run --rm -p 127.0.0.1:8003:8000 -v quantforge-data:/data quantforge-pro
```

Open /advanced in your browser. Keep the port bound to localhost.

## Final acceptance on your Windows laptop

- Run the 29-test command above from the project directory.
- Start the server and run System health → Run demo verification; expect 9/9.
- In Data manager, import `examples/synthetic_daily.csv` to exercise the import path. Then run Strategy research and ML intelligence with the imported dataset.
- Start a synthetic session with Rs 100,000 virtual capital; after sufficient candles, check simulated fills and stop the feed. Open Session reports and download a private report.
- For private actual data, test REST and import historical candles with your replacement token. Run live WebSocket tests on an open trading day; wait for fresh ticks and the necessary closed bars.
- Do not claim live trading works until the feed has fresh ticks and simulated fills are observed. Never interpret test success as trading accuracy.
- For GitHub, start with this clean source ZIP and exclude every private dataset, token and local report.
