import numpy as np
import pandas as pd

from pvf import peaks


def synthetic_hourly(years=(2019, 2020, 2021, 2022, 2023), seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(f"{years[0]}-01-01", f"{years[-1]}-12-31 23:00", freq="h")
    doy = idx.dayofyear.values
    hour = idx.hour.values
    season = 50000 + 15000 * np.exp(-((doy - 210) / 40.0) ** 2)
    daily_shock = pd.Series(rng.normal(0, 2500, len(idx) // 24 + 2)).repeat(24).values[: len(idx)]
    shape = 1 + 0.18 * np.exp(-((hour - 17) / 3.0) ** 2)
    demand = (season + daily_shock) * shape
    forecast = demand * (1 + rng.normal(0, 0.02, len(idx)))
    return pd.DataFrame({"local_start": idx.strftime("%Y-%m-%d %H:00"),
                         "demand_mw": demand, "forecast_mw": forecast})


def test_one_cp_day_per_month():
    d = peaks.load_daily(synthetic_hourly())
    per_month = d.groupby("ym")["is_cp_day"].sum()
    assert (per_month == 1).all()


def test_features_use_only_past_actuals():
    d = peaks.load_daily(synthetic_hourly())
    # Changing today's actual peak must not change today's features.
    h = synthetic_hourly()
    day = "2022-07-15"
    m = h["local_start"].str.startswith(day)
    h.loc[m, "demand_mw"] *= 1.5
    d2 = peaks.load_daily(h)
    a = d[d["date"] == day][peaks.FEATURES].iloc[0]
    b = d2[d2["date"] == day][peaks.FEATURES].iloc[0]
    pd.testing.assert_series_equal(a, b)


def test_backtest_runs_and_perfect_catches_in_window_peaks(monkeypatch):
    from pvf import config
    monkeypatch.setattr(config, "TEST_YEARS", [2022, 2023])
    d = peaks.load_daily(synthetic_hourly())
    r = peaks.backtest(d, "4cp", 20)
    perf = r["years"]["perfect"]
    assert perf["peaks"] == 8
    assert perf["alerts"] == 8
    assert r["years"]["model"]["caught"] <= perf["peaks"]
    assert r["curves"]["model"][0]["caught_share"] == 0.0


def test_dollars():
    assert peaks.dollars(4, 4, 10, 40.74) == 407400.0
    assert peaks.dollars(2, 4, 10, 40.74) == 203700.0


def test_backtest_with_weather_only_in_later_years(monkeypatch):
    from pvf import config
    monkeypatch.setattr(config, "TEST_YEARS", [2022, 2023])
    h = synthetic_hourly()
    idx = pd.to_datetime(h["local_start"])
    w = pd.DataFrame({"local_time": h["local_start"], "dallas": 70 + (idx.dt.month - 6).abs() * -3.0})
    w = w[idx >= "2021-03-25"]
    d = peaks.load_daily(h, w)
    r = peaks.backtest(d, "4cp", 20)
    assert r["years"]["perfect"]["peaks"] == 8
