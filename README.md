# prediction-value-finder

Demo page: https://pranavgudise.dev/prediction-value-finder/

From a public filing to a priced prediction decision, in two steps.

1. **Find the decision.** A discovery agent reads Items 1, 7 and 7A of five public 10-Ks (SEC EDGAR) and lists the recurring decisions where a better prediction from the company's own tables would change its P&L: what gets predicted, which table it would learn from, what is at stake in the filing's own numbers, and how ready the data is. It writes a one-page use-case brief for the decision to start with. Code checks every quote against the filing text and drops any decision whose quotes are not there.
2. **Price it.** For the energy lane, a backtest on real ERCOT data (EIA-930 hourly demand and ERCOT's own day-ahead forecast, plus day-ahead GFS temperature forecasts) asks how often a site would have caught the coincident peaks that set its transmission bill, at a fixed number of alert days a year. It compares a rule on ERCOT's forecast with a gradient-boosted classifier, under today's 4CP rule and the 12CP rule proposed in PUCT Project 58000, and converts caught peaks into dollars for a site with 10 MW of flexible load.

## Run

```
pip install -r requirements.txt
python scripts/fetch_grid.py      # EIA-930 + Open-Meteo
python scripts/run_value.py       # backtest, runs/value/results.json
python scripts/readout.py         # short readout (ANTHROPIC_API_KEY)
python scripts/fetch_filings.py   # SEC EDGAR (SEC_USER_AGENT)
python scripts/discover.py        # discovery agent via Message Batches (ANTHROPIC_API_KEY)
python scripts/build_demo.py      # docs/index.html
pytest -q
```

The `record` workflow runs all of it in GitHub Actions and publishes the page.

## Notes

- Hourly data stands in for the 15 minute (4CP) and 30 minute (12CP) settlement intervals.
- Thresholds for both signals are set to the same alert budget on earlier years only, then applied to each test year.
- The transmission rate defaults to Oncor's Rider TCRF transmission-voltage rate ($3.395 per kW-month); ERCOT's 2025 wholesale rate ($68.55 per kW-year) is the high case.
- 12CP is a proposal, not a final rule, as of this build.
