"""Run configuration: what to replay, with which strategy, delays, fill model and capital.

`RunConfig.from_dict` takes the dict of a YAML config file; `to_dict` gives it back (round-trips).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

ALL_COINS = ["btc", "eth", "sol", "xrp", "bnb", "doge", "hype", "zec"]
DAY_KINDS = ("train", "validation", "sealed")


@dataclass
class RunConfig:
    strategy: str  # a registry name (kebab-case)
    params: dict = field(default_factory=dict)
    coins: list[str] = field(default_factory=lambda: list(ALL_COINS))
    timeframes: list[str] = field(default_factory=lambda: ["5m", "15m", "1h"])
    days: list[str] | None = None  # ISO dates; None = every available day of `day_kinds`
    day_kinds: list[str] = field(default_factory=lambda: ["train", "validation"])
    order_latency_ms: int = 200  # orders and cancels
    latency_jitter_ms: int = 0  # + U(0, jitter), seeded
    fill_report_latency_ms: int = 126  # exchange event -> strategy's on_order
    # "fixed": every order and cancel takes order_latency_ms (+ jitter). "measured": an order or cancel sent while
    # Binance has just moved takes a delay drawn (seeded) from the real ones in `latency_post_samples_ms` /
    # `latency_cancel_samples_ms`; in calm moments it stays order_latency_ms. See BACKTESTER.md ("Measured latency").
    latency_model: str = "fixed"
    # "Just moved": |Binance mid now / mid 1, 2 or 5 s ago - 1| >= this many basis points. 0: every order draws.
    latency_shock_bp: float = 0.0
    # Use this quantile (0..1) of the samples instead of a random draw: for the p50/p75/p90 sensitivity curve.
    latency_quantile: float | None = None
    # Send -> acknowledged, ms, of the 41 real post-only orders sent right after BTC shocks (shock-maker real test,
    # 2026-12-01, BTC 5m/15m, Amsterdam), and send -> done of their 40 cancels 2 s later. Engine regime: the CLOB
    # before NEX. Refit on new real orders; never mix regimes.
    latency_post_samples_ms: list[int] = field(default_factory=lambda: [
        75, 94, 140, 145, 200, 244, 261, 300, 305, 384, 484, 507, 531, 541, 544, 616, 622, 637, 682, 728, 747, 982,
        989, 1067, 1313, 1466, 1723, 1760, 1885, 2130, 2176, 2503, 2601, 3381, 3386, 3389, 3407, 3488, 3698, 4241,
        5189])
    latency_cancel_samples_ms: list[int] = field(default_factory=lambda: [
        30, 37, 37, 38, 39, 39, 46, 50, 55, 58, 60, 75, 83, 94, 102, 122, 151, 153, 225, 254, 268, 306, 347, 367,
        621, 627, 906, 968, 977, 1008, 1040, 1083, 1196, 1366, 1420, 1874, 2191, 2732, 2747, 3461])
    cancel_model: str = "behind"
    impact_reset_ms: int = 5000
    # Polymarket's taker delay: a marketable order on a delayed market is held this long, then re-validated and
    # matched against the book of that later time (cancels of a held order are rejected). Makers are not delayed.
    taker_delay_ms: int = 250
    # Markets with the delay, as "coin-timeframe". Provisional (2026-11-26): the recorder does not capture
    # clob-markets `itode` yet; BTC 5m is confirmed, ETH 5m and BTC 15m reported.
    # itode was true on every coin's 5m, 15m and 1h markets and false on 4h/1d (clob-markets, checked 2026-11-27)
    taker_delay_markets: list[str] = field(default_factory=lambda: [
        f"{c}-{tf}" for c in ("btc", "eth", "sol", "xrp", "doge", "bnb", "hype", "zec") for tf in ("5m", "15m", "1h")])
    capital: float = 5000.0
    capital_mode: str = "per_coin"  # or "global": one replay, one shared balance
    redeem_delay_s: int = 60
    max_gap_ms_pm: int = 5000
    max_gap_ms_bn: int = 1000
    bn_step_ms: int = 10
    seed: int = 0
    min_usd_per_day: float = 10.0  # pass criterion, recorded with the run
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.capital_mode not in ("per_coin", "global"):
            raise ValueError(f"capital_mode must be per_coin or global, not {self.capital_mode!r}")
        if self.cancel_model not in ("behind", "proportional"):
            raise ValueError(f"cancel_model must be behind or proportional, not {self.cancel_model!r}")
        if self.latency_model not in ("fixed", "measured"):
            raise ValueError(f"latency_model must be fixed or measured, not {self.latency_model!r}")
        if self.latency_quantile is not None and not 0 <= self.latency_quantile <= 1:
            raise ValueError("latency_quantile must be between 0 and 1")
        if self.latency_model == "measured" and not (self.latency_post_samples_ms and self.latency_cancel_samples_ms):
            raise ValueError("latency_model measured needs latency_post_samples_ms and latency_cancel_samples_ms")
        if bad := [k for k in self.day_kinds if k not in DAY_KINDS]:
            raise ValueError(f"unknown day kinds {bad}")
        for name in ("order_latency_ms", "latency_jitter_ms", "fill_report_latency_ms", "redeem_delay_s",
                     "taker_delay_ms"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.bn_step_ms <= 0 or 1000 % self.bn_step_ms:
            raise ValueError("bn_step_ms must divide one second")
        if not self.coins:
            raise ValueError("no coins")
        if bad := [m for m in self.taker_delay_markets if not isinstance(m, str) or m.count("-") != 1]:
            raise ValueError(f"taker_delay_markets entries are coin-timeframe (btc-5m), not {bad}")

    def taker_delay_for(self, coin: str, timeframe: str, flagged: bool = False) -> int:
        """The taker hold (ms) of a market: `taker_delay_ms` if it is flagged (MarketInfo.taker_delay) or matches
        `taker_delay_markets`, else 0."""
        if self.taker_delay_ms and (flagged or f"{coin}-{timeframe}" in self.taker_delay_markets):
            return int(self.taker_delay_ms)
        return 0

    @classmethod
    def from_dict(cls, d: dict) -> RunConfig:
        known = {f.name for f in fields(cls)}
        if unknown := sorted(set(d) - known):
            raise ValueError(f"unknown config keys {unknown}")
        d = dict(d)
        if d.get("days") is not None:
            d["days"] = [str(x) for x in d["days"]]  # YAML parses bare dates as date objects
        return cls(**d)

    def to_dict(self) -> dict:
        return asdict(self)
