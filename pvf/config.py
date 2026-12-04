"""Every assumption in one place, each with its source."""

# Companies for the discovery agent. Tickers resolve to CIKs through SEC's
# company_tickers.json at fetch time. Two sell power inside ERCOT; three come
# from other industries the tabular-prediction market sells into.
COMPANIES = [
    {"ticker": "VST", "lane": "power (ERCOT)"},
    {"ticker": "NRG", "lane": "power (ERCOT)"},
    {"ticker": "PGR", "lane": "insurance"},
    {"ticker": "MATX", "lane": "shipping"},
    {"ticker": "KR", "lane": "retail"},
]

# ERCOT balancing authority code in EIA-930.
BA = "ERCO"
GRID_YEARS = list(range(2019, 2027))

# Weather: Open-Meteo Previous Runs API, GFS 2 m temperature forecast made
# 24 hours ahead (temperature_2m_previous_day1). GFS archive starts 2021-03.
WEATHER_POINTS = {
    "dallas": (32.78, -96.80),
    "houston": (29.76, -95.37),
    "austin": (30.27, -97.74),
    "san_antonio": (29.42, -98.49),
}
WEATHER_START = "2021-03-25"

# Transmission charge per kW-year of coincident-peak demand. Default is the
# Oncor Rider TCRF transmission-voltage rate, $3.395 per kW-month (Verse,
# 2026-10-02, citing Oncor tariff 6.1.1.6.1). ERCOT's 2025 wholesale rate of
# $68.55 per kW-year (The Texas Dispatch, 2026-12-03) is shown as an upper case.
RATE_PER_KW_YEAR_DEFAULT = 3.395 * 12
RATE_PER_KW_YEAR_HIGH = 68.55

# Example site: a Texas plant or mid-size data center under the 75 MW
# large-load threshold in the proposed rule, able to shed part of its load.
SITE_FLEX_MW = 10.0

# Curtailment window around the forecast peak hour (hours each side).
WINDOW_HALF_HOURS = 2

# Rules. 4CP: one peak in each of June to September. Proposed 12CP: one peak
# in every month (30-minute intervals; hourly data is used as the proxy here).
RULES = {
    "4cp": {"months": [6, 7, 8, 9], "label": "4CP (current: June to September)"},
    "12cp": {"months": list(range(1, 13)), "label": "12CP (PUCT Project 58000: every month)"},
}

TEST_YEARS = [2022, 2023, 2024, 2025, 2026]
