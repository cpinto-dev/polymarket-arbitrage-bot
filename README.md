# Polymarket Arbitrage & Trading Bot

A Python-based automation system for trading on [Polymarket](https://polymarket.com) prediction markets. Built with two independent scripts that work together: one for monitoring and executing trades, and one for automatically claiming profits.

---

## Overview

This project automates trading on Polymarket's 15-minute binary markets (Up/Down). It supports two configurable strategies and handles the full trading lifecycle — from entry to profit claiming.

---

## Scripts

### `monitor.py` — Trading Engine
Monitors real-time prices on Polymarket and executes trades based on the selected strategy. Logs all operations with timestamps.

### `claim.py` — Profit Claimer
Automatically detects and claims available profits. Includes a failsafe auto-sell mechanism if a position has been open for too long.

---

## Strategies

### Early Hedge
- Buys one side (Up or Down) when the price drops below a configured threshold
- Waits for the opposite side to reach a target price
- Executes a hedge trade to lock in profit regardless of outcome

### Late Entry
- Waits until the market is close to resolution
- Enters the winning side when price exceeds a configurable threshold (e.g. 95¢+)
- Designed to capture near-certain outcomes with minimal exposure time

---

## Features

- Real-time price monitoring at configurable polling intervals (default: 500ms)
- Two independent trading strategies selectable via config
- Dynamic stop-loss support
- Freeze detection: auto-refreshes page if prices stop updating
- Automated profit claiming with configurable check intervals
- Auto-sell failsafe after configurable hold time
- Detailed trade logging to `.txt` files with timestamps
- Runs on a real Chromium browser session (no headless — Polymarket detects bots)

---

## Tech Stack

| Technology | Purpose |
|---|---|
| Python 3 | Core language |
| Selenium | Browser automation |
| WebDriverManager | Automatic ChromeDriver management |
| ChromeDriver / Chromium | Browser session |

---

## Requirements

```bash
pip install selenium webdriver-manager
```

---

## Usage

### 1. Start the trading bot
```bash
python monitor.py
```
Open Polymarket in the browser that launches, log in, navigate to a 15-minute market, and press **ENTER** to start monitoring.

### 2. Start the profit claimer (optional, separate terminal)
```bash
python claim.py
```
Open Polymarket, log in, navigate to your active position, and press **ENTER** to start auto-claiming.

---

## Configuration

Key parameters are defined at the top of each script:

| Parameter | Default | Description |
|---|---|---|
| `STRATEGY_MODE` | `LATE_ENTRY` | Trading strategy (`LATE_ENTRY` or `EARLY_HEDGE`) |
| `LATE_ENTRY_THRESHOLD` | `101` | Price threshold to trigger late entry (in cents) |
| `LATE_ENTRY_AMOUNT` | `2` | Amount to invest per trade |
| `STOP_LOSS_PRICE` | `-1` | Stop-loss price (disabled by default) |
| `POLL_INTERVAL` | `0.5` | Price check frequency in seconds |
| `USE_REAL_FUNDS` | `True` | Set to `False` for paper trading |
| `SELL_WAIT_SECONDS` | `3600` | Auto-sell after this many seconds (claim.py) |
| `CHECK_INTERVAL` | `10` | Claim check frequency in seconds (claim.py) |

---

## Output Files

| File | Description |
|---|---|
| `results.txt` | Trade log: entries, exits, P&L per round |
| `logventas.txt` | Detailed sell log with timestamps |

---

## Disclaimer

This project is for educational purposes. Trading on prediction markets involves financial risk. Use at your own discretion.
