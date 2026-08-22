"""Contract specifications and trading-cost assumptions.

Costs are deliberately conservative. Slippage is charged per side on
every fill in addition to commission. If a strategy only survives with
optimistic costs, it does not survive.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    symbol: str            # Databento continuous root, e.g. "ES"
    name: str
    tick_size: float       # minimum price increment
    tick_value: float      # dollar value of one tick, per contract
    commission_rt: float   # round-trip commission + fees, per contract ($)
    slippage_ticks: float  # assumed slippage per side, in ticks
    session_tz: str = "America/Chicago"

    @property
    def point_value(self) -> float:
        return self.tick_value / self.tick_size

    def cost_per_round_trip(self) -> float:
        """Total friction for one round trip: commission + 2x slippage."""
        return self.commission_rt + 2.0 * self.slippage_ticks * self.tick_value


# Conservative retail-prop cost assumptions (Tradovate/NinjaTrader-tier
# commissions, 1 tick slippage per side on liquid outrights).
INSTRUMENTS: dict[str, Instrument] = {
    # E-mini S&P 500 — deepest, most stable futures market in the world.
    "ES": Instrument("ES", "E-mini S&P 500", 0.25, 12.50, 4.50, 1.0),
    # Micro E-mini S&P 500 — 1/10th size, essential for fine-grained risk
    # under a $2k-$5k trailing drawdown.
    "MES": Instrument("MES", "Micro E-mini S&P 500", 0.25, 1.25, 1.20, 1.0),
    "NQ": Instrument("NQ", "E-mini Nasdaq-100", 0.25, 5.00, 4.50, 1.5),
    "MNQ": Instrument("MNQ", "Micro E-mini Nasdaq-100", 0.25, 0.50, 1.20, 1.5),
    # Russell 2000 and Dow — the other two US equity index futures. Used
    # to test whether the opening-breakout effect is real market
    # structure or a Nasdaq-specific fluke. Micros are thinner than
    # MES/MNQ, so slippage is assumed higher.
    "RTY": Instrument("RTY", "E-mini Russell 2000", 0.10, 5.00, 4.50, 1.5),
    "M2K": Instrument("M2K", "Micro Russell 2000", 0.10, 0.50, 1.20, 2.0),
    "YM": Instrument("YM", "E-mini Dow", 1.00, 5.00, 4.50, 1.5),
    "MYM": Instrument("MYM", "Micro Dow", 1.00, 0.50, 1.20, 2.0),
    "CL": Instrument("CL", "Crude Oil WTI", 0.01, 10.00, 5.00, 1.5),
    "MCL": Instrument("MCL", "Micro Crude Oil", 0.01, 1.00, 1.50, 1.5),
    "GC": Instrument("GC", "Gold", 0.10, 10.00, 5.00, 1.5),
    "MGC": Instrument("MGC", "Micro Gold", 0.10, 1.00, 1.50, 1.5),
    "ZN": Instrument("ZN", "10-Year T-Note", 0.015625, 15.625, 4.00, 1.0),
    "6E": Instrument("6E", "Euro FX", 0.00005, 6.25, 4.50, 1.0),
}
