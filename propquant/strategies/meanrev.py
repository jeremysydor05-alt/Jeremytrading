"""Short-horizon equity-index mean reversion (daily bars).

Buy weakness / sell strength on a 2-5 day horizon in stock index
futures, conditioned on longer-term trend (only fade dips in an
uptrend). Well documented post-2000 in equity indexes; decays in other
asset classes — so it is only applied to ES/NQ/MES/MNQ.
"""

import numpy as np
import pandas as pd

from ..engine import Strategy


class IndexMeanReversion(Strategy):
    def __init__(self, rsi_days: int = 3, rsi_entry: float = 20.0,
                 rsi_exit: float = 60.0, trend_days: int = 200,
                 daily_risk_dollars: float = 300.0, point_value: float = 5.0,
                 max_contracts: int = 20, vol_days: int = 40):
        self.rsi_days = rsi_days
        self.rsi_entry = rsi_entry
        self.rsi_exit = rsi_exit
        self.trend_days = trend_days
        self.daily_risk = daily_risk_dollars
        self.pv = point_value
        self.max_contracts = max_contracts
        self.vol_days = vol_days
        self._pos = 0.0

    @staticmethod
    def _rsi(closes: pd.Series, n: int) -> float:
        chg = closes.diff().iloc[-n * 4:]
        up = chg.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
        dn = (-chg.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
        if up + dn == 0:
            return 50.0
        return float(100.0 * up / (up + dn))

    def target_position(self, bars: pd.DataFrame, i: int) -> float:
        if i < self.trend_days + 1:
            return 0.0
        closes = bars["close"].iloc[: i + 1]
        sma = closes.iloc[-self.trend_days:].mean()
        rsi = self._rsi(closes, self.rsi_days)
        chg = closes.diff().iloc[-self.vol_days:]
        dollar_vol = float(chg.std()) * self.pv
        if dollar_vol <= 0:
            return 0.0
        qty = min(round(self.daily_risk / dollar_vol), self.max_contracts)

        if self._pos == 0.0:
            if closes.iloc[-1] > sma and rsi < self.rsi_entry:
                self._pos = float(qty)
        else:
            if rsi > self.rsi_exit or closes.iloc[-1] < sma:
                self._pos = 0.0
        return self._pos
