"""Peak-call backtest on real ERCOT data.

Each morning a site decides whether to cut load around today's forecast peak
hour. A call "catches" a coincident peak when the day is the month's peak day
and the actual peak hour falls inside the cut window. Two signals are compared
at the same alert budget: ERCOT's own day-ahead forecast (a ratio rule) and a
gradient-boosted classifier that also sees recent actuals, calendar and
day-ahead weather forecasts. Thresholds are set on earlier years only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from . import config

FEATURES = [
    "fc_peak", "fc_ratio_30d", "fc_ratio_mtd", "fc_peak_hour", "day_of_month",
    "days_left", "dow", "month", "y_err", "y_peak_ratio", "t_max", "t_min",
]


def load_daily(hourly: pd.DataFrame, weather: pd.DataFrame | None = None) -> pd.DataFrame:
    h = hourly.copy()
    h["ts"] = pd.to_datetime(h["local_start"])
    h["date"] = h["ts"].dt.normalize()
    h["hour"] = h["ts"].dt.hour
    h = h.dropna(subset=["demand_mw", "forecast_mw"])
    h = h[(h["demand_mw"] > 10000) & (h["forecast_mw"] > 10000)]
    g = h.groupby("date")
    counts = g.size()
    act_idx = g["demand_mw"].idxmax()
    fc_idx = g["forecast_mw"].idxmax()
    d = pd.DataFrame({
        "hours": counts,
        "peak": g["demand_mw"].max(),
        "peak_hour": h.loc[act_idx.values, "hour"].values,
        "fc_peak": g["forecast_mw"].max(),
        "fc_peak_hour": h.loc[fc_idx.values, "hour"].values,
    })
    d = d[d["hours"] >= 20].copy()
    d.index.name = "date"
    d = d.reset_index()
    if weather is not None and len(weather):
        w = weather.copy()
        w["ts"] = pd.to_datetime(w["local_time"])
        w["date"] = w["ts"].dt.normalize()
        cols = [c for c in w.columns if c not in ("local_time", "ts", "date")]
        w["avg"] = w[cols].mean(axis=1)
        wd = w.groupby("date")["avg"].agg(t_max="max", t_min="min").reset_index()
        d = d.merge(wd, on="date", how="left")
    else:
        d["t_max"] = np.nan
        d["t_min"] = np.nan
    return add_features(d)


def add_features(d: pd.DataFrame) -> pd.DataFrame:
    d = d.sort_values("date").reset_index(drop=True)
    d["year"] = d["date"].dt.year
    d["month"] = d["date"].dt.month
    d["ym"] = d["date"].dt.to_period("M")
    d["day_of_month"] = d["date"].dt.day
    d["days_left"] = d["date"].dt.days_in_month - d["day_of_month"]
    d["dow"] = d["date"].dt.dayofweek
    # Everything below uses actuals through yesterday only.
    prev_peak = d["peak"].shift(1)
    d["y_err"] = (d["peak"].shift(1) - d["fc_peak"].shift(1)) / d["fc_peak"].shift(1)
    trail30 = prev_peak.rolling(30, min_periods=10).max()
    d["fc_ratio_30d"] = d["fc_peak"] / trail30
    d["y_peak_ratio"] = prev_peak / trail30
    mtd = d.groupby("ym")["peak"].transform(lambda s: s.shift(1).cummax())
    d["fc_ratio_mtd"] = (d["fc_peak"] / mtd).fillna(d["fc_ratio_30d"])
    # Label: today holds the month's peak hour (hourly proxy for the 15 or 30 minute interval).
    month_max = d.groupby("ym")["peak"].transform("max")
    d["is_cp_day"] = d["peak"] == month_max
    # A call only counts if the actual peak hour is inside the cut window.
    d["in_window"] = (d["peak_hour"] - d["fc_peak_hour"]).abs() <= config.WINDOW_HALF_HOURS
    # Keep complete months only.
    full = d.groupby("ym")["date"].transform("count") >= d["date"].dt.days_in_month - 1
    return d[full & d["fc_ratio_30d"].notna()].reset_index(drop=True)


def _threshold_for_budget(scores: np.ndarray, years: np.ndarray, budget_per_year: float) -> float:
    n_years = len(np.unique(years))
    k = int(round(budget_per_year * n_years))
    if k <= 0:
        return np.inf
    s = np.sort(scores)[::-1]
    return s[min(k, len(s)) - 1]


def usable_features(df: pd.DataFrame) -> list[str]:
    """Drop features with fewer than two distinct values in this training set
    (for example weather in years before the forecast archive starts)."""
    return [f for f in FEATURES if df[f].nunique(dropna=True) >= 2]


def _oof_proba(train: pd.DataFrame) -> np.ndarray:
    """Leave-one-year-out probabilities inside the training years."""
    out = np.zeros(len(train))
    for y in train["year"].unique():
        m = train["year"] == y
        if m.all():
            continue
        feats = usable_features(train.loc[~m])
        clf = _clf().fit(train.loc[~m, feats], train.loc[~m, "is_cp_day"])
        out[m.values] = clf.predict_proba(train.loc[m, feats])[:, 1]
    return out


def _clf():
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
                                          l2_regularization=1.0, random_state=0)


def score_policy(test: pd.DataFrame, alert: np.ndarray) -> dict:
    caught = test["is_cp_day"] & test["in_window"] & alert
    per_year = []
    for y, g in test.groupby("year"):
        m = (test["year"] == y).values
        per_year.append({
            "year": int(y),
            "peaks": int(g["is_cp_day"].sum()),
            "caught": int(caught[m].sum()),
            "alerts": int(alert[m].sum()),
        })
    return {
        "peaks": int(test["is_cp_day"].sum()),
        "caught": int(caught.sum()),
        "alerts": int(alert.sum()),
        "per_year": per_year,
    }


def backtest(daily: pd.DataFrame, rule: str, budget_per_year: float) -> dict:
    months = config.RULES[rule]["months"]
    d = daily[daily["month"].isin(months)].reset_index(drop=True)
    results = {"rule": rule, "label": config.RULES[rule]["label"], "budget_per_year": budget_per_year,
               "years": {}, "days": []}
    agg = {"forecast_rule": [], "model": [], "perfect": []}
    curve_scores = {"forecast_rule": [], "model": []}
    for ty in config.TEST_YEARS:
        train = d[d["year"] < ty]
        test = d[d["year"] == ty]
        if len(test) == 0 or train["year"].nunique() < 2:
            continue
        # Signal 1: ERCOT's forecast against the month's actual high so far
        # (the trailing 30-day high on the first day of a month).
        thr_f = _threshold_for_budget(train["fc_ratio_mtd"].values, train["year"].values, budget_per_year)
        alert_f = (test["fc_ratio_mtd"] >= thr_f).values
        # Signal 2: classifier; threshold set on out-of-fold training probabilities.
        feats = usable_features(train)
        oof = _oof_proba(train)
        thr_m = _threshold_for_budget(oof, train["year"].values, budget_per_year)
        clf = _clf().fit(train[feats], train["is_cp_day"])
        p = clf.predict_proba(test[feats])[:, 1]
        alert_m = p >= thr_m
        alert_p = test["is_cp_day"].values.copy()
        agg["forecast_rule"].append((test, alert_f))
        agg["model"].append((test, alert_m))
        agg["perfect"].append((test, alert_p))
        curve_scores["forecast_rule"].append(test.assign(score=test["fc_ratio_mtd"].values))
        curve_scores["model"].append(test.assign(score=p))
        for _, r in test.assign(p=p, alert_f=alert_f, alert_m=alert_m).iterrows():
            results["days"].append({
                "date": r["date"].strftime("%Y-%m-%d"), "peak": round(float(r["peak"])),
                "fc_peak": round(float(r["fc_peak"])), "peak_hour": int(r["peak_hour"]),
                "fc_peak_hour": int(r["fc_peak_hour"]), "cp": bool(r["is_cp_day"]),
                "in_window": bool(r["in_window"]), "p": round(float(r["p"]), 3),
                "ratio": round(float(r["fc_ratio_mtd"]), 4),
                "alert_f": bool(r["alert_f"]), "alert_m": bool(r["alert_m"]),
            })
    for k, parts in agg.items():
        test = pd.concat([t for t, _ in parts]).reset_index(drop=True)
        alert = np.concatenate([a for _, a in parts])
        results["years"][k] = score_policy(test, alert)
    results["curves"] = {k: _curve(pd.concat(v)) for k, v in curve_scores.items()}
    # Same number of alert days for both signals: rank every test day by each
    # signal's score and alert on the top budget x years days.
    results["equal_budget"] = {k: _at_budget(pd.concat(v), budget_per_year) for k, v in curve_scores.items()}
    results["test_years"] = sorted({r["year"] for r in results["years"]["perfect"]["per_year"]})
    return results


def _at_budget(t: pd.DataFrame, budget_per_year: float) -> dict:
    n_years = t["year"].nunique()
    k = int(round(budget_per_year * n_years))
    top = t.sort_values("score", ascending=False).head(k)
    caught = int((top["is_cp_day"] & top["in_window"]).sum())
    return {"alerts": k, "caught": caught, "peaks": int(t["is_cp_day"].sum())}


def _curve(t: pd.DataFrame) -> list[dict]:
    """Peaks caught against alert days per year, sweeping the threshold."""
    n_years = t["year"].nunique()
    t = t.sort_values("score", ascending=False).reset_index(drop=True)
    hit = (t["is_cp_day"] & t["in_window"]).cumsum()
    pts = []
    for k in range(0, len(t) + 1, max(1, len(t) // 200)):
        pts.append({"alerts_per_year": round(k / n_years, 2),
                    "caught_share": round(float(hit.iloc[k - 1]) / t["is_cp_day"].sum(), 4) if k else 0.0})
    return pts


def dollars(caught: int, peaks: int, flex_mw: float, rate_kw_year: float) -> float:
    """Yearly transmission dollars avoided: each caught peak removes the site's
    flexible load from one of the peaks that are averaged into the charge."""
    if peaks == 0:
        return 0.0
    per_year_share = caught / peaks
    return per_year_share * flex_mw * 1000 * rate_kw_year
