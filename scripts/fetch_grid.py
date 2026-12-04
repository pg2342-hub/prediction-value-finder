"""Download ERCOT hourly demand and ERCOT's own day-ahead demand forecast
(EIA-930 six-month BALANCE files), plus day-ahead GFS temperature forecasts
for four Texas cities (Open-Meteo Previous Runs API).

Writes data/grid/ercot_hourly.csv and data/grid/weather_dayahead.csv.
"""
import io
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pvf import config  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "grid"
EIA_URL = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_BALANCE_{y}_{h}.csv"
UA = {"User-Agent": "prediction-value-finder research script"}


def _num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(), errors="coerce")


def _col(df, *needles, avoid=()):
    for c in df.columns:
        lc = c.lower()
        if all(n in lc for n in needles) and not any(a in lc for a in avoid):
            return c
    return None


def fetch_eia_files():
    frames = []
    for y in config.GRID_YEARS:
        for h in ("Jan_Jun", "Jul_Dec"):
            url = EIA_URL.format(y=y, h=h)
            r = requests.get(url, headers=UA, timeout=300)
            if r.status_code != 200:
                print(f"skip {url}: HTTP {r.status_code}")
                continue
            df = pd.read_csv(io.StringIO(r.text), low_memory=False)
            ba = _col(df, "balancing authority")
            df = df[df[ba] == config.BA]
            utc = _col(df, "utc time")
            fc = _col(df, "demand forecast")
            dem_adj = _col(df, "demand (mw)", "adjusted")
            dem_raw = _col(df, "demand (mw)", avoid=("forecast", "adjusted", "imputed"))
            out = pd.DataFrame({
                "utc_end": pd.to_datetime(df[utc], utc=True, errors="coerce"),
                "forecast_mw": _num(df[fc]),
                "demand_mw": _num(df[dem_adj] if dem_adj else df[dem_raw]),
            })
            frames.append(out)
            print(f"{url}: {len(out)} ERCO rows (demand column: {dem_adj or dem_raw})")
            time.sleep(1)
    return pd.concat(frames) if frames else None


def fetch_eia_api(key):
    rows, offset = [], 0
    while True:
        r = requests.get(
            "https://api.eia.gov/v2/electricity/rto/region-data/data/",
            params={
                "api_key": key, "frequency": "hourly", "data[0]": "value",
                "facets[respondent][]": config.BA, "facets[type][]": ["D", "DF"],
                "start": f"{config.GRID_YEARS[0]}-01-01T00", "offset": offset, "length": 5000,
                "sort[0][column]": "period", "sort[0][direction]": "asc",
            }, timeout=120)
        r.raise_for_status()
        data = r.json()["response"]["data"]
        rows += data
        if len(data) < 5000:
            break
        offset += 5000
    df = pd.DataFrame(rows)
    df["utc_end"] = pd.to_datetime(df["period"], utc=True) + pd.Timedelta(hours=1)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    wide = df.pivot_table(index="utc_end", columns="type", values="value").reset_index()
    return wide.rename(columns={"D": "demand_mw", "DF": "forecast_mw"})


def fetch_weather():
    end = pd.Timestamp.now("UTC").strftime("%Y-%m-%d")
    out = None
    for name, (lat, lon) in config.WEATHER_POINTS.items():
        r = requests.get(
            "https://previous-runs-api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lon, "hourly": "temperature_2m_previous_day1",
                    "models": "gfs_seamless", "start_date": config.WEATHER_START, "end_date": end,
                    "timezone": "America/Chicago", "temperature_unit": "fahrenheit"},
            timeout=300)
        r.raise_for_status()
        h = r.json()["hourly"]
        df = pd.DataFrame({"local_time": h["time"], name: h["temperature_2m_previous_day1"]})
        out = df if out is None else out.merge(df, on="local_time", how="outer")
        time.sleep(1)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("EIA_API_KEY")
    grid = fetch_eia_files()
    if grid is None and key:
        grid = fetch_eia_api(key)
    if grid is None:
        sys.exit("no grid data")
    grid = grid.dropna(subset=["utc_end"]).drop_duplicates("utc_end").sort_values("utc_end")
    # Hour beginning in Central time (ERCOT's local clock).
    grid["local_start"] = (grid["utc_end"] - pd.Timedelta(hours=1)).dt.tz_convert("America/Chicago")
    grid["local_start"] = grid["local_start"].dt.strftime("%Y-%m-%d %H:00")
    grid[["local_start", "demand_mw", "forecast_mw"]].to_csv(OUT / "ercot_hourly.csv", index=False)
    print(f"grid rows {len(grid)}, {grid['local_start'].min()} to {grid['local_start'].max()}")
    try:
        w = fetch_weather()
        w.to_csv(OUT / "weather_dayahead.csv", index=False)
        print(f"weather rows {len(w)}")
    except Exception as e:  # weather is optional; the model runs without it
        print(f"weather fetch failed: {e}")


if __name__ == "__main__":
    main()
