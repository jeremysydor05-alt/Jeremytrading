"""Robert Shiller's monthly S&P series (1871-2024) -- the long-run test bed.

16 years of futures data cannot test a strategy whose trades last one to
three years; there are only a handful of non-overlapping trades in the
sample. Shiller's series gives ~1,845 months (153 years), which is the
difference between an anecdote and an estimate.

Total return is reconstructed the standard way from the price index and
the annualised dividend:  (P_t + D_t/12) / P_{t-1}.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

XLS = Path(__file__).resolve().parent.parent / "data" / "shiller.xls"


def load_shiller(path: Path = XLS) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name="Data", header=7)
    d = d[["Date", "P", "D", "CPI", "Rate GS10"]].copy()
    d.columns = ["date", "P", "D", "CPI", "GS10"]
    d = d[pd.to_numeric(d["date"], errors="coerce").notna()]
    d["date"] = d["date"].astype(float)
    yr = np.floor(d["date"] + 1e-9).astype(int)
    mo = (np.round((d["date"] - yr) * 100)).astype(int)
    d.index = pd.PeriodIndex(
        [pd.Period(year=int(y), month=int(m), freq="M") for y, m in zip(yr, mo)],
        freq="M")
    for c in ["P", "D", "CPI", "GS10"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[d["P"].notna()]

    # nominal total return: price change + one month of the annualised dividend
    d["tr"] = (d["P"] + d["D"].ffill() / 12.0) / d["P"].shift(1) - 1.0
    d["logtr"] = np.log1p(d["tr"])
    d["real_logtr"] = d["logtr"] - np.log(d["CPI"] / d["CPI"].shift(1))
    return d.dropna(subset=["logtr"])
