# sweep-catcher: resting bids and asks well away from the mid

**Family:** market-making | **Status:** testing | **Strategy code:** `mm-binance-pull` (params only)

## Hypothesis
Large marketable orders sometimes walk several cents through a thin Up/Down book (seen in the shock-maker fills: 292
shares sold from 0.84 to 0.77). A quote several cents from the mid is filled only by such sweeps. If most sweeps are
size, not information, the price comes back and the quote earns the distance. Informed moves that follow Binance are
avoided by the Binance pull (takers are held 0.2 s or more, a cancel takes about 40 ms).
Against it: a sweep right before a real move is the most informed flow there is; market making at the touch lost to
flow that Binance did not announce.

## Pre-registration (2026-11-30, before any run)
- `mm-binance-pull` with its default params except `half_spread`: 0.03, 0.05, 0.08 (three variants; the touch
  version at 0.01 is the known baseline). 10 shares, order latency 55 ms.
- BTC, ETH, SOL; 5m + 15m; train days 2026-11-24 and 11-27 only.
- Metric: markout (spread + 10 s adverse) and settlement P&L per share with 15-minute-block CIs, fills per day.
  Worth a validation look only if the markout is > 0 with a CI excluding 0 on both train days and >= 100 fills.
