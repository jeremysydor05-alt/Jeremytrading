"""Opening-range breakout (intraday bars, RTH session).

Classic intraday momentum: if price breaks the first N minutes' range,
enter in the breakout direction with a stop at the opposite side of the
range; exit at session close (no overnight risk — important under
intraday trailing drawdown rules).

Implemented against minute bars. Position sizing is stop-based: risk a
fixed dollar amount between entry and stop.
"""

import pandas as pd

from ..engine import Strategy


class OpeningRangeBreakout(Strategy):
    def __init__(self, open_minutes: int = 30, risk_dollars: float = 200.0,
                 point_value: float = 5.0, max_contracts: int = 10,
                 session_open: str = "08:30", session_close: str = "15:00",
                 tz: str = "America/Chicago"):
        self.open_minutes = open_minutes
        self.risk = risk_dollars
        self.pv = point_value
        self.max_contracts = max_contracts
        self.session_open = session_open
        self.session_close = session_close
        self.tz = tz
        self._state_day = None
        self._hi = self._lo = None
        self._pos = 0.0
        self._stop = None

    def target_position(self, bars: pd.DataFrame, i: int) -> float:
        ts = bars.index[i].tz_convert(self.tz)
        t = ts.strftime("%H:%M")
        day = ts.date()
        if day != self._state_day:
            self._state_day = day
            self._hi = self._lo = None
            self._pos = 0.0
            self._stop = None

        if t < self.session_open or t >= self.session_close:
            self._pos = 0.0
            return 0.0

        row = bars.iloc[i]
        open_end = (pd.Timestamp(f"2000-01-01 {self.session_open}")
                    + pd.Timedelta(minutes=self.open_minutes)).strftime("%H:%M")
        if t < open_end:
            self._hi = row["high"] if self._hi is None else max(self._hi, row["high"])
            self._lo = row["low"] if self._lo is None else min(self._lo, row["low"])
            return 0.0
        if self._hi is None:
            return 0.0

        # stop-out management on an open position
        if self._pos > 0 and row["close"] <= self._stop:
            self._pos = 0.0
        elif self._pos < 0 and row["close"] >= self._stop:
            self._pos = 0.0

        if self._pos == 0.0:
            rng = self._hi - self._lo
            if rng <= 0:
                return 0.0
            qty = min(self.risk / (rng * self.pv), self.max_contracts)
            qty = float(int(qty))
            if qty < 1:
                return 0.0
            if row["close"] > self._hi:
                self._pos = qty
                self._stop = self._lo
            elif row["close"] < self._lo:
                self._pos = -qty
                self._stop = self._hi
        return self._pos
