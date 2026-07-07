# monitor.py — Documentation

## Purpose

`monitor.py` is the core trading engine. It opens a real Chromium browser session, navigates to a Polymarket 15-minute binary market, and continuously monitors Up/Down prices to execute trades based on the configured strategy.

---

## How It Works

1. Launches a Chromium browser (non-headless to avoid bot detection)
2. Waits for the user to log in and navigate to a target market
3. Starts polling prices every `POLL_INTERVAL` seconds
4. Executes trades based on the active strategy
5. Monitors open positions and exits based on stop-loss or market resolution
6. Logs all activity to `results.txt`

---

## Strategies

### LATE_ENTRY

The default strategy. Designed to enter a position late in the market cycle when the outcome is nearly certain.

**Flow:**
1. Waits `LATE_ENTRY_START_MINUTE` minutes before considering any trade
2. Monitors Up and Down prices continuously
3. When a price reaches or exceeds `LATE_ENTRY_THRESHOLD` (e.g. 101¢ equivalent), it triggers a buy on that side
4. Skips entry if fewer than `NO_BUY_LAST_SECONDS` seconds remain
5. Monitors the position until market resolution or stop-loss trigger

**Key parameters:**
- `LATE_ENTRY_THRESHOLD` — minimum price to trigger entry
- `LATE_ENTRY_AMOUNT` — fixed investment amount per trade
- `LATE_ENTRY_START_MINUTE` — minutes to wait before first possible entry
- `NO_BUY_LAST_SECONDS` — safety buffer before market closes

---

### EARLY_HEDGE

An arbitrage strategy. Buys one side early, then hedges with the opposite side when the price ratio creates a guaranteed profit window.

**Flow:**
1. Buys Up or Down when price drops below `BUY_THRESHOLD` within the first `INITIAL_TRADE_WINDOW_MINUTES`
2. Calculates the required hedge amount on the opposite side using `calcular_cobertura_estimada()`
3. Executes the hedge trade when the price is in the valid range
4. Both positions together guarantee `TARGET_PROFIT` regardless of outcome

**Key parameters:**
- `BUY_THRESHOLD` — maximum price to enter the first position (e.g. 0.48 = 48¢)
- `TARGET_PROFIT` — desired profit margin (e.g. 0.01 = 1%)
- `INITIAL_INVESTMENT` — amount for the first trade
- `INITIAL_TRADE_WINDOW_MINUTES` — window for the initial entry

---

## Freeze Detection

Polymarket occasionally stops updating prices without throwing an error. The bot detects this automatically.

- Tracks consecutive reads where Up and Down prices do not change
- After `FREEZE_THRESHOLD_READS` identical readings → marks as frozen
- After `FREEZE_REFRESH_THRESHOLD` readings → refreshes the page automatically
- Ignores Scream signals detected immediately after a freeze (likely stale data)

---

## Scream Detection

A "Scream" is a sudden large price movement in one direction. The bot detects these and can either follow or fade them based on `SCREAM_MODE`.

- `FOLLOW` — buys in the direction of the Scream
- `FADE` — buys against the Scream (contrarian)

Each side accumulates a score (`scream_scores`) and trades are only triggered when the score difference exceeds `SCREAM_SCORE_DIFF_THRESHOLD`.

---

## Trade Execution

All real trades go through `ejecutar_compra_real()`:

1. Selects the correct side button (Up or Down)
2. Fills in the amount input field
3. Clicks the trade confirmation button
4. Handles popup dialogs (Next / Finish buttons)
5. Returns `True` on success, `False` on failure (triggers retry)

Sells go through `ejecutar_venta_total()`:
1. Switches to the Sell tab
2. Clicks Max to sell the full position
3. Confirms the transaction

---

## Logging

All trades are written to `results.txt` in real time:

```
BUY  | TIME: 14:32:01 | SIDE: UP   | PRICE: 0.97 | TIME_LEFT: 2:15
SELL | TIME: 14:34:45 | SIDE: UP   | PRICE: 0.99 | PROFIT: +$1.20
LOSS | TIME: 14:34:45 | SIDE: UP   | PRICE: 0.02
STOP | TIME: 14:33:10 | SIDE: DOWN | PRICE: 0.15
```

---

## Key Functions

| Function | Description |
|---|---|
| `main()` | Entry point. Initializes browser and runs the main polling loop |
| `ejecutar_compra_real()` | Executes a real buy trade on the platform |
| `ejecutar_venta_total()` | Sells the full position on a given side |
| `forzar_preparacion()` | Pre-fills the trade form without submitting |
| `calcular_cobertura_estimada()` | Calculates hedge amount for EARLY_HEDGE strategy |
| `read_cash_balance()` | Reads current cash balance from the UI |
| `read_polymarket_day_time()` | Reads market time remaining from the UI |
| `construir_url_evento()` | Builds the URL for the current 15-minute market |
| `obtener_timestamp_evento_actual()` | Returns the timestamp of the current market interval |
| `safe_get()` | Loads a URL with retry logic on network failure |

---

## Dependencies

```
selenium
webdriver-manager
```

---

## Notes

- The bot runs with a **visible browser** (`headless: False`) because Polymarket actively detects and blocks headless sessions
- The browser context is reused across market intervals to maintain the login session
- All XPaths are defined as constants at the top of the file for easy maintenance
