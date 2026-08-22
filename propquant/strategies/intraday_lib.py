"""Intraday day-session strategy candidates (1-minute bars).

All strategies:
- end each session flat (the runner enforces the cutoff as well),
- size positions by fixed dollar risk against the entry-to-stop
  distance, so risk per trade is comparable across vol regimes and
  instruments (the vol-normalization that makes 2019 data informative
  about 2026),
- keep cross-day state (ATR of session ranges, previous close) on self.

Nothing here reads bars beyond the current index within the day.
"""

from collections import deque

import numpy as np

from ..intraday import DayData, DayStrategy


class _AtrMixin:
    """14-session ATR of RTH ranges, updated after each day."""

    def __init__(self, atr_days: int = 14):
        self._ranges = deque(maxlen=atr_days)
        self._prev_close = None

    @property
    def atr(self) -> float | None:
        if len(self._ranges) < self._ranges.maxlen:
            return None
        return float(np.mean(self._ranges))

    def _update_day(self, day: DayData) -> None:
        hi, lo = float(day.high.max()), float(day.low.min())
        rng = hi - lo
        if self._prev_close is not None:
            rng = max(rng, abs(hi - self._prev_close),
                      abs(lo - self._prev_close))
        self._ranges.append(rng)
        self._prev_close = float(day.close[-1])


def _qty(risk_dollars: float, stop_points: float, point_value: float,
         max_contracts: int) -> float:
    if stop_points <= 0:
        return 0.0
    q = int(risk_dollars / (stop_points * point_value))
    return float(min(q, max_contracts))


class ORB(_AtrMixin, DayStrategy):
    """Opening-range breakout with stop-based sizing.

    Entry: close crosses beyond the first `open_minutes` range (long,
    short, or both), before `entry_cutoff_minute`. Stop: opposite side
    of the range, optionally tightened to `stop_atr` * ATR14. Optional
    profit target at `target_r` multiples of the risk. One position per
    day; optional reverse-on-stop. Exit at the flat cutoff regardless.
    """

    def __init__(self, point_value: float, open_minutes: int = 15,
                 risk_dollars: float = 400.0, max_contracts: int = 30,
                 direction: str = "both", stop_atr: float | None = None,
                 target_r: float | None = None, allow_reverse: bool = False,
                 entry_cutoff: int = 12 * 60,
                 session_open: int = 8 * 60 + 30,
                 min_range_atr: float | None = None,
                 max_range_atr: float | None = None,
                 breakeven_r: float | None = None,
                 exit_minute: int | None = None,
                 gap_mode: str | None = None,
                 trend_mode: str | None = None,
                 max_entries: int | None = None):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.open_minutes = open_minutes
        self.risk = risk_dollars
        self.max_contracts = max_contracts
        self.direction = direction
        self.stop_atr = stop_atr
        self.target_r = target_r
        self.allow_reverse = allow_reverse
        self.entry_cutoff = entry_cutoff
        self.session_open = session_open
        self.min_range_atr = min_range_atr
        self.max_range_atr = max_range_atr
        self.breakeven_r = breakeven_r    # move stop to entry after this R
        self.exit_minute = exit_minute    # force flat earlier than cutoff
        self.gap_mode = gap_mode          # "with"/"against" overnight gap
        self.trend_mode = trend_mode      # "with"/"against" EMA20 of closes
        self.max_entries = max_entries    # entries allowed per day (default
                                          # 1, or 2 with allow_reverse)
        self._ema20 = None

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        or_end = self.session_open + self.open_minutes
        in_or = day.minute < or_end
        if atr is None or not in_or.any() or in_or.all():
            self._update_day(day)
            return t
        orh = float(day.high[in_or].max())
        orl = float(day.low[in_or].min())
        rng = orh - orl
        ok = rng > 0
        if ok and self.min_range_atr is not None:
            ok = rng >= self.min_range_atr * atr
        if ok and self.max_range_atr is not None:
            ok = rng <= self.max_range_atr * atr
        if not ok:
            self._update_day(day)
            return t

        long_ok = self._dir_ok(1, day)
        short_ok = self._dir_ok(-1, day)

        pos = 0.0
        stop = tp = entry = risk_pts = 0.0
        entries = 0
        max_entries = self.max_entries if self.max_entries is not None \
            else (2 if self.allow_reverse else 1)
        start = int(np.argmax(~in_or))
        for i in range(start, n):
            if self.exit_minute is not None \
                    and day.minute[i] >= self.exit_minute:
                t[i:] = 0.0
                break
            c = float(day.close[i])
            if pos != 0.0 and self.breakeven_r is not None:
                sign = 1 if pos > 0 else -1
                if (c - entry) * sign >= self.breakeven_r * risk_pts:
                    # tighten the stop to breakeven, never loosen it
                    stop = max(stop, entry) if sign > 0 else min(stop, entry)
            if pos > 0 and (c <= stop or (self.target_r and c >= tp)):
                stopped_down = c <= stop
                pos = 0.0
                if (self.allow_reverse and stopped_down
                        and entries < max_entries and short_ok
                        and day.minute[i] < self.entry_cutoff):
                    pos, stop, tp, entry, risk_pts = \
                        self._enter(-1, c, orh, orl, atr)
                    entries += 1 if pos else 0
            elif pos < 0 and (c >= stop or (self.target_r and c <= tp)):
                stopped_up = c >= stop
                pos = 0.0
                if (self.allow_reverse and stopped_up
                        and entries < max_entries and long_ok
                        and day.minute[i] < self.entry_cutoff):
                    pos, stop, tp, entry, risk_pts = \
                        self._enter(1, c, orh, orl, atr)
                    entries += 1 if pos else 0
            elif pos == 0.0 and entries < max_entries \
                    and day.minute[i] < self.entry_cutoff:
                if c > orh and long_ok:
                    pos, stop, tp, entry, risk_pts = \
                        self._enter(1, c, orh, orl, atr)
                    entries += 1 if pos else 0
                elif c < orl and short_ok:
                    pos, stop, tp, entry, risk_pts = \
                        self._enter(-1, c, orh, orl, atr)
                    entries += 1 if pos else 0
            t[i] = pos
        self._update_day(day)
        return t

    def _dir_ok(self, sign: int, day: DayData) -> bool:
        want = "long" if sign > 0 else "short"
        if self.direction not in ("both", want):
            return False
        if self.gap_mode is not None and self._prev_close is not None:
            gap_sign = 1 if float(day.open[0]) > self._prev_close else -1
            if self.gap_mode == "with" and gap_sign != sign:
                return False
            if self.gap_mode == "against" and gap_sign == sign:
                return False
        if self.trend_mode is not None:
            if self._ema20 is None:
                return False
            trend_sign = 1 if float(day.open[0]) > self._ema20 else -1
            if self.trend_mode == "with" and trend_sign != sign:
                return False
            if self.trend_mode == "against" and trend_sign == sign:
                return False
        return True

    def _enter(self, sign: int, c: float, orh: float, orl: float,
               atr: float):
        stop = orl if sign > 0 else orh
        if self.stop_atr is not None:
            alt = c - sign * self.stop_atr * atr
            stop = max(stop, alt) if sign > 0 else min(stop, alt)
        risk_pts = abs(c - stop)
        q = _qty(self.risk, risk_pts, self.pv, self.max_contracts)
        if q < 1:
            return 0.0, 0.0, 0.0, 0.0, 0.0
        tp = c + sign * (self.target_r or 0.0) * risk_pts
        return sign * q, stop, tp, c, risk_pts

    def _update_day(self, day: DayData) -> None:
        close = float(day.close[-1])
        self._ema20 = close if self._ema20 is None \
            else self._ema20 + (2.0 / 21.0) * (close - self._ema20)
        super()._update_day(day)


class VwapReversion(_AtrMixin, DayStrategy):
    """Fade stretches away from session VWAP.

    After `start_minute`, if price sits more than `entry_atr` * ATR14
    below (above) the running VWAP, go long (short); exit on VWAP touch,
    a stop `stop_atr` * ATR beyond entry, or the flat cutoff.
    """

    def __init__(self, point_value: float, entry_atr: float = 0.5,
                 stop_atr: float = 0.5, risk_dollars: float = 400.0,
                 max_contracts: int = 30, start_minute: int = 10 * 60,
                 direction: str = "both"):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.entry_atr = entry_atr
        self.stop_atr = stop_atr
        self.risk = risk_dollars
        self.max_contracts = max_contracts
        self.start_minute = start_minute
        self.direction = direction

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        if atr is None:
            self._update_day(day)
            return t
        tp_price = (day.high + day.low + day.close) / 3.0
        cum_v = np.cumsum(day.volume)
        cum_pv = np.cumsum(tp_price * day.volume)
        vwap = np.where(cum_v > 0, cum_pv / np.maximum(cum_v, 1), tp_price)

        pos = 0.0
        stop = 0.0
        for i in range(n):
            c = float(day.close[i])
            v = float(vwap[i])
            if pos > 0 and (c >= v or c <= stop):
                pos = 0.0
            elif pos < 0 and (c <= v or c >= stop):
                pos = 0.0
            elif pos == 0.0 and day.minute[i] >= self.start_minute:
                dev = c - v
                if dev <= -self.entry_atr * atr \
                        and self.direction in ("both", "long"):
                    stop = c - self.stop_atr * atr
                    q = _qty(self.risk, c - stop, self.pv,
                             self.max_contracts)
                    pos = q if q >= 1 else 0.0
                elif dev >= self.entry_atr * atr \
                        and self.direction in ("both", "short"):
                    stop = c + self.stop_atr * atr
                    q = _qty(self.risk, stop - c, self.pv,
                             self.max_contracts)
                    pos = -q if q >= 1 else 0.0
            t[i] = pos
        self._update_day(day)
        return t


class MiddayMomentum(_AtrMixin, DayStrategy):
    """Hold the morning's direction from `decision_minute` to the close.

    Direction = sign of (price at decision - session open). Stop at
    `stop_atr` * ATR14 against the entry. Skips days where the morning
    move is smaller than `min_move_atr` * ATR (no signal).
    """

    def __init__(self, point_value: float, decision_minute: int = 12 * 60,
                 stop_atr: float = 0.5, min_move_atr: float = 0.2,
                 risk_dollars: float = 400.0, max_contracts: int = 30,
                 direction: str = "both"):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.decision_minute = decision_minute
        self.stop_atr = stop_atr
        self.min_move_atr = min_move_atr
        self.risk = risk_dollars
        self.max_contracts = max_contracts
        self.direction = direction

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        if atr is None:
            self._update_day(day)
            return t
        sess_open = float(day.open[0])
        pos = 0.0
        stop = 0.0
        for i in range(n):
            c = float(day.close[i])
            if pos > 0 and c <= stop:
                pos = 0.0
            elif pos < 0 and c >= stop:
                pos = 0.0
            elif pos == 0.0 and day.minute[i] == self.decision_minute:
                move = c - sess_open
                if abs(move) >= self.min_move_atr * atr:
                    sign = 1 if move > 0 else -1
                    if (sign > 0 and self.direction in ("both", "long")) or \
                       (sign < 0 and self.direction in ("both", "short")):
                        stop = c - sign * self.stop_atr * atr
                        q = _qty(self.risk, abs(c - stop), self.pv,
                                 self.max_contracts)
                        pos = sign * q if q >= 1 else 0.0
            t[i] = pos
        self._update_day(day)
        return t


class GapFade(_AtrMixin, DayStrategy):
    """Fade the opening gap toward the previous session close.

    If the session opens `min_gap_atr`..`max_gap_atr` ATRs away from the
    prior RTH close, trade toward the fill. Exit at the fill, a stop
    `stop_atr` * ATR beyond the open, or the flat cutoff.
    """

    def __init__(self, point_value: float, min_gap_atr: float = 0.3,
                 max_gap_atr: float = 1.5, stop_atr: float = 0.5,
                 risk_dollars: float = 400.0, max_contracts: int = 30):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.min_gap_atr = min_gap_atr
        self.max_gap_atr = max_gap_atr
        self.stop_atr = stop_atr
        self.risk = risk_dollars
        self.max_contracts = max_contracts

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        prev_close = self._prev_close
        if atr is None or prev_close is None:
            self._update_day(day)
            return t
        gap = float(day.open[0]) - prev_close
        if not (self.min_gap_atr * atr <= abs(gap) <= self.max_gap_atr * atr):
            self._update_day(day)
            return t
        sign = -1 if gap > 0 else 1     # trade toward the fill
        entry = float(day.open[0])
        stop = entry - sign * self.stop_atr * atr
        q = _qty(self.risk, abs(entry - stop), self.pv, self.max_contracts)
        if q < 1:
            self._update_day(day)
            return t
        pos = sign * q
        for i in range(n):
            c = float(day.close[i])
            if pos != 0.0:
                filled = (c - prev_close) * sign >= 0
                stopped = (c - stop) * sign <= 0
                if filled or stopped:
                    pos = 0.0
            t[i] = pos
        self._update_day(day)
        return t


class LunchDipReversion(_AtrMixin, DayStrategy):
    """Buy a weak morning in an uptrend, hold into the close.

    At `decision_minute`, if the session is down more than `min_dip_atr`
    * ATR14 from its open while the EMA20 of session closes is rising
    (price above EMA), go long with a stop `stop_atr` * ATR below entry.
    Exit at the flat cutoff. Long-only by design: the effect (intraday
    dip-buying in equity uptrends) is asymmetric.
    """

    def __init__(self, point_value: float, decision_minute: int = 12 * 60,
                 min_dip_atr: float = 0.3, stop_atr: float = 0.75,
                 risk_dollars: float = 300.0, max_contracts: int = 60):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.decision_minute = decision_minute
        self.min_dip_atr = min_dip_atr
        self.stop_atr = stop_atr
        self.risk = risk_dollars
        self.max_contracts = max_contracts
        self._ema20 = None

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        ema = self._ema20
        close = float(day.close[-1])
        self._ema20 = close if ema is None \
            else ema + (2.0 / 21.0) * (close - ema)
        if atr is None or ema is None or float(day.open[0]) <= ema:
            self._update_day(day)
            return t
        sess_open = float(day.open[0])
        pos = 0.0
        stop = 0.0
        for i in range(n):
            c = float(day.close[i])
            if pos > 0 and c <= stop:
                pos = 0.0
            elif pos == 0.0 and day.minute[i] == self.decision_minute:
                dip = sess_open - c
                if dip >= self.min_dip_atr * atr:
                    stop = c - self.stop_atr * atr
                    q = _qty(self.risk, c - stop, self.pv,
                             self.max_contracts)
                    pos = q if q >= 1 else 0.0
            t[i] = pos
        self._update_day(day)
        return t


class IntradayMomentum(_AtrMixin, DayStrategy):
    """Market intraday momentum (Gao, Han, Li & Zhou, JFE 2018).

    Published, peer-reviewed and replicated out-of-sample on SPY/ES: the
    FIRST half-hour return of the session predicts the LAST half-hour
    return, with the same sign. Economic story: informed/institutional
    order flow that starts the day is completed into the close.

    One trade per day held for the final `hold_minutes`, which makes it
    far more cost-efficient per unit of exposure than a breakout system
    that trades repeatedly. Position is flat at the cutoff, so it never
    holds overnight.

    Sizing is by dollar risk against an ATR-based stop so exposure is
    volatility-normalized across regimes.
    """

    def __init__(self, point_value: float, session_open: int = 8 * 60 + 30,
                 first_minutes: int = 30, entry_minute: int = 14 * 60 + 30,
                 exit_minute: int = 15 * 60, stop_atr: float = 1.0,
                 risk_dollars: float = 300.0, max_contracts: int = 200,
                 direction: str = "both", min_move_atr: float = 0.0):
        _AtrMixin.__init__(self)
        self.pv = point_value
        self.session_open = session_open
        self.first_minutes = first_minutes
        self.entry_minute = entry_minute
        self.exit_minute = exit_minute
        self.stop_atr = stop_atr
        self.risk = risk_dollars
        self.max_contracts = max_contracts
        self.direction = direction
        self.min_move_atr = min_move_atr

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        t = np.zeros(n)
        atr = self.atr
        first_end = self.session_open + self.first_minutes
        in_first = day.minute < first_end
        if atr is None or not in_first.any() or in_first.all():
            self._update_day(day)
            return t

        first_open = float(day.open[0])
        first_close = float(day.close[in_first][-1])
        move = first_close - first_open
        if move == 0.0 or abs(move) < self.min_move_atr * atr:
            self._update_day(day)
            return t
        sign = 1 if move > 0 else -1
        want = "long" if sign > 0 else "short"
        if self.direction not in ("both", want):
            self._update_day(day)
            return t

        pos = 0.0
        stop = 0.0
        entered = False
        for i in range(n):
            m = day.minute[i]
            c = float(day.close[i])
            if m >= self.exit_minute:
                pos = 0.0
            elif pos != 0.0 and (c - stop) * sign <= 0:
                pos = 0.0
            elif not entered and m >= self.entry_minute:
                # first bar at or after the entry time — an exact-minute
                # match would silently skip days with a missing bar
                entered = True
                stop = c - sign * self.stop_atr * atr
                q = _qty(self.risk, abs(c - stop), self.pv,
                         self.max_contracts)
                pos = sign * q if q >= 1 else 0.0
            t[i] = pos
        self._update_day(day)
        return t
