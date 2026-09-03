"""Continuous-contract construction tests."""

import pandas as pd
import pytest

from propquant.data import _expiry_key, build_continuous


def make_contracts():
    """Two contracts; volume migrates to the second mid-series with a
    5-point premium on the back contract."""
    rows = []
    dates = pd.bdate_range("2024-02-01", periods=8, tz="UTC")
    for i, d in enumerate(dates):
        px_front = 100.0 + i
        px_back = px_front + 5.0
        vol_front = 1000 if i < 4 else 100
        vol_back = 100 if i < 4 else 1000
        for code, px, vol in (("ESH4", px_front, vol_front),
                              ("ESM4", px_back, vol_back)):
            rows.append({"ts_event": d, "contract": code, "open": px,
                         "high": px + 1, "low": px - 1, "close": px,
                         "volume": vol})
    return pd.DataFrame(rows)


def test_volume_roll_and_back_adjustment():
    cont = build_continuous(make_contracts())
    assert list(cont["contract"].iloc[:4]) == ["ESH4"] * 4
    assert list(cont["contract"].iloc[4:]) == ["ESM4"] * 4
    assert cont["rolled"].sum() == 1
    # difference adjustment removes the 5-point roll gap: adjusted
    # closes must step +1 every day with no jump at the roll
    steps = cont["close"].diff().dropna()
    assert steps.eq(1.0).all()
    # unadjusted series keeps the raw jump
    raw_steps = cont["close_unadj"].diff().dropna()
    assert raw_steps.max() == pytest.approx(6.0)  # +1 drift +5 gap
    # latest prices are unadjusted (adjustment applied to the past)
    assert cont["close"].iloc[-1] == cont["close_unadj"].iloc[-1]


def test_expiry_key_ordering():
    # resolved relative to an observation year (here: late 2023/2024)
    assert _expiry_key("ESH4", 2023) < _expiry_key("ESM4", 2023)
    assert _expiry_key("ESZ3", 2023) < _expiry_key("ESH4", 2023)
    assert _expiry_key("ESZ24", 2024) == _expiry_key("ESZ4", 2024)
    # decade wrap: ESZ0 observed in 2019 is Dec 2020, not Dec 2010
    assert _expiry_key("ESZ0", 2019) == (2020, 11)
