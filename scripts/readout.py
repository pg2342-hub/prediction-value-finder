"""Ask Claude for a short plain-language readout of the backtest for an energy
manager, then check that every number in it appears in the computed summary."""
import json
import re
import sys
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvf import peaks  # noqa: E402


def summary(res):
    s = {"site_flexible_load_mw": res["site_flex_mw"], "transmission_rate_per_kw_year": round(res["rate_default"], 2),
         "data_span": res["data_span"], "rules": {}}
    for rule, r in res["rules"].items():
        y = r["years"]
        s["rules"][rule] = {
            "label": r["label"], "test_years": r["test_years"], "alert_budget_days_per_year": r["budget_per_year"],
            "peaks_in_test_years": y["perfect"]["peaks"],
            "forecast_rule": {k: y["forecast_rule"][k] for k in ("caught", "alerts", "dollars_per_year")},
            "model": {k: y["model"][k] for k in ("caught", "alerts", "dollars_per_year")},
            "all_peaks_caught_dollars_per_year": round(peaks.dollars(1, 1, res["site_flex_mw"], res["rate_default"])),
            "alert_days_per_year": {k: round(y[k]["alerts"] / len(r["test_years"]), 1) for k in ("forecast_rule", "model")},
            "same_alert_days_for_both": r["equal_budget"],
        }
    return s


def main():
    res = json.loads((ROOT / "runs/value/results.json").read_text())
    s = summary(res)
    prompt = ("Write a readout of this backtest for a Texas site's energy manager in three short paragraphs "
              "(under 170 words total). 1) What the site decides each morning and what catching every peak is "
              "worth. 2) Under 4CP: how many peaks the rule on ERCOT's own forecast caught, on how many alert days "
              "a year, and what that is worth; whether the classifier did better (use same_alert_days_for_both for "
              "the fair comparison, and note the sample is small). 3) What changes under the proposed 12CP rule: "
              "peaks caught, alert days a year and dollars, compared with 4CP. Plain words, no jargon beyond 4CP "
              "and 12CP, no dashes, dollar amounts with a $ sign and commas. Use only numbers that appear in the "
              "data.\n\n" + json.dumps(s, indent=1))
    msg = anthropic.Anthropic().messages.create(
        model="claude-opus-5-5", max_tokens=4000, output_config={"effort": "medium"},
        messages=[{"role": "user", "content": prompt}])
    text = next(b.text for b in msg.content if b.type == "text").strip()
    flat = json.dumps(s)
    src = set(re.findall(r"\d+(?:\.\d+)?", flat.replace(",", "")))
    nums = [n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    unsupported = [n for n in nums if n not in src]
    cost = round((msg.usage.input_tokens * 4 + msg.usage.output_tokens * 20) / 1e6, 4)
    out = {"text": text, "unsupported_numbers": unsupported, "cost_usd": cost, "summary": s}
    (ROOT / "runs/value/readout.json").write_text(json.dumps(out, indent=1))
    print(text, "\nunsupported:", unsupported, "cost", cost)


if __name__ == "__main__":
    main()
