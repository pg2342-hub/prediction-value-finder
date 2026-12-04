"""Run the peak-call backtest for 4CP and proposed 12CP and write runs/value/results.json."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvf import config, peaks  # noqa: E402

BUDGETS = {"4cp": 20, "12cp": 48}  # alert days per year the site accepts


def main():
    hourly = pd.read_csv(ROOT / "data/grid/ercot_hourly.csv")
    wpath = ROOT / "data/grid/weather_dayahead.csv"
    weather = pd.read_csv(wpath) if wpath.exists() else None
    daily = peaks.load_daily(hourly, weather)
    out = {"site_flex_mw": config.SITE_FLEX_MW,
           "rate_default": config.RATE_PER_KW_YEAR_DEFAULT, "rate_high": config.RATE_PER_KW_YEAR_HIGH,
           "window_half_hours": config.WINDOW_HALF_HOURS,
           "data_span": [daily["date"].min().strftime("%Y-%m-%d"), daily["date"].max().strftime("%Y-%m-%d")],
           "weather": weather is not None, "rules": {}}
    for rule, budget in BUDGETS.items():
        r = peaks.backtest(daily, rule, budget)
        for pol, s in r["years"].items():
            s["dollars_per_year"] = round(peaks.dollars(s["caught"], s["peaks"], config.SITE_FLEX_MW,
                                                        config.RATE_PER_KW_YEAR_DEFAULT))
        out["rules"][rule] = r
        y = r["years"]
        print(f"{rule}: peaks {y['perfect']['peaks']} | forecast rule caught {y['forecast_rule']['caught']} "
              f"with {y['forecast_rule']['alerts']} alerts | model caught {y['model']['caught']} "
              f"with {y['model']['alerts']} alerts")
    dest = ROOT / "runs/value/results.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
