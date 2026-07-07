# claim.py — Documentation

## Purpose

`claim.py` is an auxiliary script that runs alongside `monitor.py`. It automatically detects and claims available profits on Polymarket after a market resolves, and includes a failsafe mechanism to force-sell positions that have been open too long.

---

## How It Works

1. Opens a Chromium browser session
2. Waits for the user to log in and navigate to an active position
3. Polls every `CHECK_INTERVAL` seconds looking for claimable profits
4. Automatically clicks Claim and confirms the transaction
5. In parallel, monitors for a Sell button and triggers an auto-sell if the position has been open longer than `SELL_WAIT_SECONDS`

---

## Main Loop

```
Every CHECK_INTERVAL seconds:
  1. Look for a Claim button → click it if found
  2. Look for a Sell button:
     - If found and timer not started → start countdown
     - If timer running → check if SELL_WAIT_SECONDS elapsed → execute sell
     - If Sell button disappears → reset countdown
  3. Refresh the page
  4. Wait CHECK_INTERVAL seconds and repeat
```

---

## Claim Flow

Handled by `intentar_claim()`:

1. Waits up to 3 seconds for a **Claim** button to appear
2. Clicks the Claim button
3. Waits for the **Claim proceeds** confirmation button
4. Clicks to confirm
5. Returns `True` if successful, `False` if no claim was available

If a claim is successfully executed, the auto-sell countdown is reset — the position is considered closed.

---

## Auto-Sell Failsafe

If a **Sell** button is detected on the page and remains visible for longer than `SELL_WAIT_SECONDS` (default: 60 minutes), the bot automatically executes a sell.

Handled by `ejecutar_sell()`:

1. Clicks the **Sell** button
2. Waits for the green confirmation button (`trading-button` with `data-color='green'`)
3. Clicks to confirm the sell
4. Returns `True` on success

This prevents capital from being stuck in a stalled position if `monitor.py` fails to close it.

---

## Configuration

| Parameter | Default | Description |
|---|---|---|
| `CHECK_INTERVAL` | `10` | Seconds between each claim check cycle |
| `SELL_WAIT_SECONDS` | `3600` | Seconds before triggering the auto-sell failsafe (60 min) |

---

## Key Functions

| Function | Description |
|---|---|
| `main()` | Entry point. Initializes browser and runs the main polling loop |
| `intentar_claim()` | Looks for and executes a Claim transaction |
| `ejecutar_sell()` | Executes a forced sell as a failsafe |
| `hay_boton_sell()` | Returns True if a Sell button is currently visible |

---

## XPaths Used

| Constant | Target Element |
|---|---|
| `XPATH_CLAIM_BUTTON` | Any button containing the text "Claim" |
| `XPATH_CLAIM_PROCEEDS` | The "Claim proceeds" confirmation button |
| `XPATH_SIMPLE_SELL_BUTTON` | The "Sell" button |
| `XPATH_CONFIRM_CASHOUT` | The green trading confirmation button |

---

## Usage

Run in a separate terminal while `monitor.py` is active:

```bash
python claim.py
```

Log in to Polymarket in the browser that opens, navigate to your active position, and press **ENTER** to start the auto-claim loop.

---

## Dependencies

```
selenium
webdriver-manager
```

---

## Notes

- Runs independently from `monitor.py` — does not share state or communicate with it
- Designed to be left running in the background during a trading session
- Page is refreshed after every check cycle to ensure UI state is current
- If the Sell button disappears before the countdown expires (e.g. market resolved normally), the countdown resets automatically
