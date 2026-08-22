#!/usr/bin/env python3
"""Assemble the ORB findings page: inject the sweep results into the template.

    PYTHONPATH=. python scripts/export_orb_web.py

Reads the sweep parquet written by run_orb_sweep.py, recomputes the paired
bootstrap and per-period tables (cheap, and keeps the page in sync with the
code rather than with a stale CSV), then substitutes the whole payload into
reports/orb_report_template.html to produce reports/orb_report.html.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from propquant.orb_sweep import (  # noqa: E402
    build_session_grid, per_session_runs, results_frame, slot_to_et, sweep,
)
from scripts.orb_validate import (  # noqa: E402
    CANDIDATES, MAX_LEN, MIN_LEN, et_to_slot, period_bounds,
)

DATA = ROOT / "data"
REPORTS = ROOT / "reports"
N_BOOT = 20000
# contract economics, for translating points into dollars
SPEC = {"ES": {"point_value": 50.0, "micro": "MES", "micro_value": 5.0, "tick": 0.25},
        "NQ": {"point_value": 20.0, "micro": "MNQ", "micro_value": 2.0, "tick": 0.25}}


def r2(x, nd=2):
    """Round for JSON, mapping NaN to None."""
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return round(float(x), nd)


def grid_from(res, col, nd=2):
    """[29 x 1380] nested list of a column, None where the combo is invalid."""
    g = np.full((MAX_LEN - MIN_LEN + 1, 1380), np.nan)
    g[res["length_min"].to_numpy() - MIN_LEN, res["start_slot"].to_numpy()] = \
        res[col].to_numpy()
    return [[r2(v, nd) for v in row] for row in g]


def build(root, rng):
    df = pd.read_parquet(DATA / f"{root}_1m.parquet")
    h, l, c, fv, nv, dates = build_session_grid(df)
    grids = (h, l, c, fv, nv)
    res = pd.read_parquet(DATA / f"orb_sweep_{root}.parquet")

    best = res.nlargest(1, "mean_pts").iloc[0]

    # marginal by start minute, weighted across all 29 lengths
    by_start = (res.groupby("start_slot")
                   .apply(lambda g: pd.Series({
                       "pts": np.average(g["mean_pts"], weights=g["n_bo"]),
                       "r": np.average(g["mean_r"], weights=g["n_bo"]),
                       "rng": np.average(g["mean_range_pts"], weights=g["n_setup"]),
                   }), include_groups=False)
                   .reindex(range(1380)))

    by_len = (res.groupby("length_min")
                 .apply(lambda g: pd.Series({
                     "pts": np.average(g["mean_pts"], weights=g["n_bo"]),
                     "r": np.average(g["mean_r"], weights=g["n_bo"]),
                     "rng": np.average(g["mean_range_pts"], weights=g["n_setup"]),
                 }), include_groups=False))

    # ---- start vs END of the range: which one actually drives the run? ----
    res = res.copy()
    res["end_slot"] = res["start_slot"] + res["length_min"]
    by_end = (res.groupby("end_slot")
                 .apply(lambda g: pd.Series({
                     "pts": np.average(g["mean_pts"], weights=g["n_bo"]),
                     "r": np.average(g["mean_r"], weights=g["n_bo"]),
                 }), include_groups=False)
                 .reindex(range(1380)))

    v, wt = res["mean_pts"].to_numpy(), res["n_bo"].to_numpy()
    gm = np.average(v, weights=wt)
    den = (wt * (v - gm) ** 2).sum()

    def explained(key):
        """Share of the weighted variance in mean run explained by one factor."""
        num = 0.0
        for _, idx in res.groupby(key).indices.items():
            ww = wt[idx]
            num += ww.sum() * (np.average(v[idx], weights=ww) - gm) ** 2
        return num / den

    drivers = {"start": r2(explained("start_slot"), 4),
               "end": r2(explained("end_slot"), 4),
               "length": r2(explained("length_min"), 4)}
    best_end = int(by_end["pts"].idxmax())
    best_end_info = {"slot": best_end, "et": slot_to_et(best_end),
                     "pts": r2(by_end["pts"].max())}

    # ---- per-period argmax (four independent 12-month spans) --------------
    periods = []
    for label, idx in period_bounds(dates):
        r = results_frame(sweep(h[idx], l[idx], c[idx], fv[idx], nv[idx],
                                MIN_LEN, MAX_LEN), MIN_LEN)
        top = r.nlargest(1, "mean_pts").iloc[0]
        r = r.sort_values("mean_pts", ascending=False).reset_index(drop=True)
        m = ((r["start_slot"] == best["start_slot"]) &
             (r["length_min"] == best["length_min"]))
        rank = int(r.index[m][0]) + 1 if m.any() else None
        periods.append({
            "label": label.replace("..", " → "),
            "best": top["window_et"], "len": int(top["length_min"]),
            "pts": r2(top["mean_pts"]), "rank": rank, "n": len(r),
            "pct": r2(100.0 * rank / len(r), 3) if rank else None,
        })

    # ---- paired bootstrap against the winner -----------------------------
    cands = CANDIDATES[root]
    combos = [(et_to_slot(a), L) for a, L in cands]
    runs = per_session_runs(*grids, combos)
    base = runs[0]
    paired = []
    for i, (a, L) in enumerate(cands):
        v = runs[i]
        ok = ~np.isnan(v) & ~np.isnan(base)
        d = (v - base)[ok]
        idx = rng.integers(0, len(d), size=(N_BOOT, len(d)))
        bs = d[idx].mean(axis=1)
        lo, hi = np.percentile(bs, [2.5, 97.5])
        vv = v[~np.isnan(v)]
        paired.append({
            "label": f"{a} + {L}m", "start": a, "len": L,
            "mean": r2(vv.mean()), "median": r2(np.median(vv)),
            "diff": r2(d.mean()), "lo": r2(lo), "hi": r2(hi),
            "sig": bool(not (lo <= 0 <= hi)), "is_base": i == 0,
        })

    # ---- leaders, with per-year means and a bootstrap CI ------------------
    lead_src = res.nlargest(12, "mean_pts")
    lcombos = list(zip(lead_src["start_slot"].astype(int),
                       lead_src["length_min"].astype(int)))
    lruns = per_session_runs(*grids, lcombos)
    years = pd.DatetimeIndex(dates).year.to_numpy()
    uy = sorted(set(years.tolist()))
    leaders = []
    for i, (_, row) in enumerate(lead_src.iterrows()):
        v = lruns[i]
        ok = ~np.isnan(v)
        vv = v[ok]
        bidx = rng.integers(0, len(vv), size=(N_BOOT, len(vv)))
        bs = vv[bidx].mean(axis=1)
        lo, hi = np.percentile(bs, [2.5, 97.5])
        leaders.append({
            "window": row["window_et"], "len": int(row["length_min"]),
            "mean": r2(row["mean_pts"]), "lo": r2(lo), "hi": r2(hi),
            "median": r2(np.median(vv)), "p90": r2(np.percentile(vv, 90)),
            "r": r2(row["mean_r"]), "rng": r2(row["mean_range_pts"]),
            "pct": r2(row["mean_pct"], 3), "n": int(ok.sum()),
            "years": {str(y): r2(v[ok & (years == y)].mean()) for y in uy},
        })

    top100 = res.nlargest(100, "mean_pts")
    hours = pd.Series([int(x.split(":")[0]) for x in top100["start_et"]])

    return {
        "root": root,
        "spec": SPEC[root],
        "sessions": int(len(dates)),
        "start": str(pd.Timestamp(dates[0]).date()),
        "end": str(pd.Timestamp(dates[-1]).date()),
        "combos": int(len(res)),
        "best": {
            "window": best["window_et"], "start": best["start_et"],
            "len": int(best["length_min"]), "pts": r2(best["mean_pts"]),
            "r": r2(best["mean_r"]), "pct": r2(best["mean_pct"], 3),
            "rng": r2(best["mean_range_pts"]), "n": int(best["n_bo"]),
            "se": r2(best["se_pts"]),
        },
        "gridPts": grid_from(res, "mean_pts"),
        "gridR": grid_from(res, "mean_r"),
        "byStart": {"pts": [r2(x) for x in by_start["pts"]],
                    "r": [r2(x) for x in by_start["r"]],
                    "rng": [r2(x) for x in by_start["rng"]]},
        "byLen": {"pts": [r2(x) for x in by_len["pts"]],
                  "r": [r2(x) for x in by_len["r"]],
                  "rng": [r2(x) for x in by_len["rng"]]},
        "byEnd": {"pts": [r2(x) for x in by_end["pts"]],
                  "r": [r2(x) for x in by_end["r"]]},
        "drivers": drivers,
        "bestEnd": best_end_info,
        "periods": periods,
        "paired": paired,
        "leaders": leaders,
        "years": [str(y) for y in uy],
        "top100hours": {str(k): int(v) for k, v in hours.value_counts().sort_index().items()},
        "top100len": [int(top100["length_min"].min()), int(top100["length_min"].max()),
                      int(top100["length_min"].median())],
    }


def main():
    rng = np.random.default_rng(99)
    payload = {"instruments": {r: build(r, rng) for r in ("ES", "NQ")},
               "slotLabels": [slot_to_et(s) for s in range(1380)]}

    blob = json.dumps(payload, separators=(",", ":"))
    out_js = REPORTS / "orb_data.json"
    out_js.write_text(blob)
    print(f"wrote {out_js}  ({len(blob) / 1e6:.2f} MB)")

    tpl = REPORTS / "orb_report_template.html"
    if tpl.exists():
        html = tpl.read_text().replace("/*__ORB_DATA__*/null", blob)
        out = REPORTS / "orb_report.html"
        out.write_text(html)
        print(f"wrote {out}  ({out.stat().st_size / 1e6:.2f} MB)")
    else:
        print(f"(no template at {tpl} yet -- data written only)")


if __name__ == "__main__":
    main()
