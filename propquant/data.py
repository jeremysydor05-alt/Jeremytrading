"""Data loading and continuous-contract construction.

Raw per-contract bars come from Databento (GLBX.MDP3). We build our own
back-adjusted continuous series so the roll methodology is transparent:

- Roll rule: volume roll — switch to the next contract on the first
  session where its volume exceeds the current front contract's.
- Adjustment: difference back-adjustment (add the roll-day price gap to
  all earlier history). Preserves point moves — which is what matters
  for futures P&L in dollars — at the cost of distorting far-past
  percentage returns. Signals that need percentages should be computed
  on the unadjusted `close_unadj` column.

Nothing here fabricates data. If the expected files are missing, loading
fails loudly.
"""

from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_contract_bars(symbol: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Load raw per-contract bars saved by scripts/download_data.py.

    Expects <data_dir>/<symbol>_contracts.parquet with columns:
    ts_event (UTC), contract (e.g. ESZ4), open, high, low, close, volume.
    """
    path = Path(data_dir) / f"{symbol}_contracts.parquet"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run scripts/download_data.py first "
            f"(requires network access to hist.databento.com).")
    df = pd.read_parquet(path)
    df["ts_event"] = pd.to_datetime(df["ts_event"], utc=True)
    return df.sort_values(["ts_event", "contract"]).reset_index(drop=True)


def build_continuous(per_contract: pd.DataFrame) -> pd.DataFrame:
    """Volume-roll, difference-back-adjusted continuous daily series.

    Returns a frame indexed by session date with columns open/high/low/
    close (back-adjusted), close_unadj, volume, contract, rolled (bool).
    """
    df = per_contract.copy()
    df["date"] = df["ts_event"].dt.date

    # pick front contract per day by the volume-roll rule
    rows = []
    current: str | None = None
    for date, g in df.groupby("date", sort=True):
        g = g.set_index("contract")
        if current is None or current not in g.index:
            current = g["volume"].idxmax()
        else:
            top = g["volume"].idxmax()
            if top != current and g.loc[top, "volume"] > g.loc[current, "volume"]:
                # only roll forward (later expiries), never backward
                ry = date.year
                if _expiry_key(top, ry) > _expiry_key(current, ry):
                    current = top
        r = g.loc[current]
        rows.append({"date": date, "contract": current,
                     "open": r["open"], "high": r["high"], "low": r["low"],
                     "close": r["close"], "volume": r["volume"]})
    cont = pd.DataFrame(rows).set_index("date")
    cont.index = pd.to_datetime(cont.index)

    # difference back-adjustment at each roll
    cont["rolled"] = cont["contract"].ne(cont["contract"].shift())
    cont.iloc[0, cont.columns.get_loc("rolled")] = False
    adj = 0.0
    adjustments = np.zeros(len(cont))
    by_day = {d: g.set_index("contract") for d, g in df.groupby("date")}
    for i in range(len(cont) - 1, 0, -1):
        adjustments[i - 1] = adjustments[i]
        if cont["rolled"].iloc[i]:
            day = cont.index[i].date()
            prev_day = cont.index[i - 1].date()
            new_c, old_c = cont["contract"].iloc[i], cont["contract"].iloc[i - 1]
            # gap measured on the last day both contracts traded
            g_prev = by_day.get(prev_day)
            if g_prev is not None and new_c in g_prev.index and old_c in g_prev.index:
                gap = float(g_prev.loc[new_c, "close"] - g_prev.loc[old_c, "close"])
            else:
                gap = float(cont["close"].iloc[i] - cont["close"].iloc[i - 1])
            adjustments[i - 1] += gap

    cont["close_unadj"] = cont["close"]
    for col in ("open", "high", "low", "close"):
        cont[col] = cont[col] + adjustments
    return cont


def _expiry_key(contract: str, ref_year: int | None = None) -> tuple:
    """Sortable (year, month) key from a CME contract code like ESZ4/ESZ24.

    Single-digit years are ambiguous across decades, so they are
    resolved relative to `ref_year` (the year the observation was made):
    the expiry is the candidate within [ref_year - 1, ref_year + 8].
    """
    month_codes = "FGHJKMNQUVXZ"
    s = str(contract)
    i = len(s) - 1
    while i >= 0 and s[i].isdigit():
        i -= 1
    year = int(s[i + 1:]) if i + 1 < len(s) else -1
    if 0 <= year < 10:
        if ref_year is None:
            import datetime
            ref_year = datetime.date.today().year
        year += (ref_year // 10) * 10
        if year < ref_year - 1:
            year += 10
    elif 10 <= year < 100:
        year += 2000 if year < 70 else 1900
    month = month_codes.find(s[i]) if i >= 0 else -1
    return (year, month)
