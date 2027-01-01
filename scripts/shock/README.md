# BTC Shock Trader

Low-latency trading on Polymarket crypto Up/Down markets using the BTC Shock Lead-Lag strategy.

## Strategy

From the backtest report (section 4, Strategy A):

1. **Feed**: Subscribe to Binance BTCUSDT futures trades via WebSocket
2. **Trigger**: `|price(t) / price(t - 500ms) - 1| >= 0.0008` (8 bps within 500ms), 15s cooldown
3. **Market Filter**: Active `btc-updown-5m` with τ ∈ [15s, 285s], pre-shock ask ∈ [0.15, 0.85], spread ≤ 0.05
4. **Execution**: FOK taker BUY on shock-direction token (Up if positive, Down if negative), limit = ask + 0.06
5. **Hold to settlement** (no exit logic)

**Expected performance** (OOS, after 5% BTC taker fee):
- At 150ms latency: +32%/trade, 80% win rate
- At 250ms latency: +21%/trade
- At 500ms latency: +13%/trade

From AMS3, measured end-to-end latency is ~230-300ms, targeting the +19-21% range.

## Quick Start

### Local (Paper Mode)

```bash
# Install dependencies
npm install
npm run build

# Create config
cp scripts/shock/.env.example .env
# Edit .env as needed (defaults are fine for paper trading)

# Run
node dist/shock/index.js
```

### Deploy to DigitalOcean Droplet (AMS3)

```bash
# On the droplet as root
git clone <repo> /opt/polytrader/app
cd /opt/polytrader/app

# Run setup (creates user, installs deps, builds, installs systemd service)
sudo ./scripts/shock/setup.sh

# Edit configuration
sudo vim /opt/polytrader/.env

# Start the service
sudo systemctl enable --now polytrader-shock

# Monitor
sudo journalctl -u polytrader-shock -f
```

## Configuration

All configuration is via environment variables. See `.env.example` for the full list.

### Key Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `MODE` | `PAPER` | `PAPER` for simulated fills, `LIVE` for real orders |
| `STAKE_USD` | `5` | Fixed stake per trade |
| `ENABLE_BTC_5M` | `true` | Trade BTC 5m markets |
| `ENABLE_XRP_5M` | `false` | Trade XRP 5m markets (cross-coin, lower fees) |

### LIVE Mode

LIVE mode places real orders. Three variables are required:

```bash
MODE=LIVE
PM_PRIVATE_KEY=0x...      # Your wallet's private key
PM_FUNDER=0x...           # Your deposit/proxy wallet address (from Polymarket)
LIVE_CONFIRM=I_UNDERSTAND_REAL_MONEY
```

Risk controls in LIVE mode:
- `MAX_DAILY_LOSS_USD`: Halt after this much daily loss
- `MAX_TRADES_PER_HOUR`: Rate limit
- `MAX_CONCURRENT_POSITIONS`: Position limit
- `HALT` file: Create `$LOG_DIR/HALT` to stop new trades

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    BTC Shock Trader                         │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────┐    ┌──────────────┐    ┌───────────────┐  │
│  │   Binance   │───▶│    Shock     │───▶│   Executor    │  │
│  │  WS Feed    │    │   Detector   │    │ (Paper/Live)  │  │
│  └─────────────┘    └──────────────┘    └───────────────┘  │
│         │                  │                    │           │
│         │                  │                    ▼           │
│         │           ┌──────────────┐    ┌───────────────┐  │
│         │           │   Market     │    │   Position    │  │
│         └──────────▶│  Discovery   │    │   Tracker     │  │
│                     └──────────────┘    └───────────────┘  │
│                            │                    │           │
│                            ▼                    │           │
│                     ┌──────────────┐            │           │
│                     │    Book      │◀───────────┘           │
│                     │   Manager    │                        │
│                     └──────────────┘                        │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

Components:
- **Binance WS Feed**: Subscribes to `btcusdt@trade` for lowest latency
- **Shock Detector**: Maintains 500ms rolling window, triggers on 8bps moves
- **Market Discovery**: Pre-fetches upcoming 5m markets and token IDs
- **Book Manager**: Maintains live order book state via CLOB WebSocket
- **Executor**: Paper (simulated fills) or Live (real orders via polymarket-client)
- **Position Tracker**: Tracks open positions, resolves settlements

## Monitoring

### Status Line (every 60s)

```
[status] PAPER | signals=12 opps=8 trades=6 W/L=5/1 pnl=$2.34 | binance_p50=105ms
```

### Log Files

| File | Contents |
|------|----------|
| `paper_signals.jsonl` | All detected signals |
| `paper_trades.jsonl` | Paper fills and settlements |
| `live_orders.jsonl` | Live orders and results |
| `telemetry.jsonl` | Latency metrics |

### Daily Report

```bash
python3 scripts/shock/daily_report.py --date 2027-01-01 --telegram
```

### Manual Halt

```bash
touch /opt/polytrader/data/shock/HALT  # Stop new trades
rm /opt/polytrader/data/shock/HALT     # Resume
```

## Systemd Service

```bash
# Control
sudo systemctl start polytrader-shock
sudo systemctl stop polytrader-shock
sudo systemctl restart polytrader-shock

# Status
sudo systemctl status polytrader-shock
sudo journalctl -u polytrader-shock -f

# Enable on boot
sudo systemctl enable polytrader-shock
```

## Signing Details

Polymarket's CLOB v2 requires the deposit wallet flow (POLY_1271 signature type).
The trader uses the official `polymarket-client` Python SDK for order signing,
which handles this correctly. The old `py-clob-client` does not work.

Required credentials for LIVE mode:
- `PM_PRIVATE_KEY`: Your EOA wallet's private key
- `PM_FUNDER`: Your deposit wallet address (shown in Polymarket UI under "Deposit")

## Files

```
src/shock/
├── index.ts           # Main entry point
├── config.ts          # Configuration loader
├── types.ts           # Type definitions
├── shockDetector.ts   # 8bps-in-500ms trigger logic
├── marketDiscovery.ts # Pre-fetches upcoming markets
├── bookManager.ts     # Live order book state
├── paperExecutor.ts   # Simulated fills
├── liveExecutor.ts    # Real orders via Python subprocess
└── telemetry.ts       # Latency tracking and reporting

scripts/shock/
├── order_executor.py  # Python order placement (LIVE mode)
├── daily_report.py    # Generate daily summary
├── setup.sh           # Deployment script
├── .env.example       # Configuration template
└── README.md          # This file
```

## Limitations

- **No exit logic**: Positions are held to settlement. The backtest showed that
  exiting early doesn't improve returns.
- **Single-threaded**: One market per signal. Multiple concurrent signals are
  processed sequentially.
- **No maker mode**: Taker-only. The backtest showed maker fills are adversely
  selected on shock events.

## Safety

- PAPER mode is the default; LIVE requires explicit opt-in.
- LIVE mode has multiple risk controls (daily loss, position limit, rate limit).
- The `HALT` file provides a manual kill switch.
- No secrets are logged; only the first 8 characters of token IDs appear in logs.
- The deployment script does not touch the existing `polytrader-recorder` service.
