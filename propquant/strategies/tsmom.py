"""Volatility-targeted time-series momentum (daily bars).

The most robust, most replicated effect in futures (Moskowitz-Ooi-
Pedersen 2012 and decades of CTA practice): assets that went up over the
past ~1-12 months tend to keep going, when position size is scaled
inversely to volatility.

Vol-scaling is also what makes the user's "law of large numbers" point
concrete: a signal on vol-normalized returns behaves comparably in 2010
and 2026 even though price levels and vol regimes differ.
"""

import numpy as np
import pandas as pd

from ..engine import Strategy


class TSMomentum(Strategy):
    def __init__(self, lookback_days: int = 100, vol_days: int = 40,
                 daily_risk_dollars: float = 300.0, point_value: float = 5.0,
                 max_contracts: int = 20, long_only: bool = False):
        self.lookback = lookback_days
        self.vol_days = vol_days
        self.daily_risk = daily_risk_dollars
        self.pv = point_value
        self.max_contracts = max_contracts
        self.long_only = long_only

    def target_position(self, bars: pd.DataFrame, i: int) -> float:
        if i < max(self.lookback, self.vol_days) + 1:
            return 0.0
        closes = bars["close"].iloc[: i + 1]
        sig = np.sign(closes.iloc[-1] - closes.iloc[-1 - self.lookback])
        if self.long_only and sig < 0:
            sig = 0.0
        # daily dollar vol per contract, from point changes
        chg = closes.diff().iloc[-self.vol_days:]
        dollar_vol = float(chg.std()) * self.pv
        if dollar_vol <= 0:
            return 0.0
        qty = self.daily_risk / dollar_vol
        return float(sig * min(round(qty), self.max_contracts))
