"""Build docs/index.html from the recorded runs (keeps the page design on rebuild).

    python scripts/build_demo.py          # build
    python scripts/build_demo.py --check  # CI: page exists, data embedded, no dashes
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "prediction-value-finder"
DASHES = re.compile("[–—]")


def clean(x):
    """Escape model text for the page and replace dashes the page style does not allow."""
    if isinstance(x, str):
        x = re.sub(r"(\d)\s*[–—]\s*(\d)", r"\1 to \2", x)
        x = re.sub(r"\s*[–—]\s*", ", ", x)
        return html.escape(x, quote=True)
    if isinstance(x, list):
        return [clean(v) for v in x]
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    return x


def bold(r):
    """Turn the readout's **lead-ins** into <b> after escaping."""
    r["text"] = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", r["text"])
    return r


def build():
    value = json.loads((ROOT / "runs/value/results.json").read_text())
    for r in value["rules"].values():
        r["days"] = [d for d in r["days"] if d["cp"]]
    rpath = ROOT / "runs/value/readout.json"
    readout = json.loads(rpath.read_text()) if rpath.exists() else None
    disc = json.loads((ROOT / "runs/discovery/results.json").read_text())
    companies = {t: c for t, c in disc["companies"].items() if c.get("decisions")}
    y = value["rules"]["4cp"]["years"]
    ny = len(value["rules"]["4cp"]["test_years"])
    flex = value["site_flex_mw"]
    fr, r12 = y["forecast_rule"], value["rules"]["12cp"]["years"]["forecast_rule"]
    s2 = (f"caught under 4CP in {ny} test years by a simple rule on ERCOT's own day-ahead forecast, with about "
          f"{fr['alerts'] / ny:.0f} alert days a year. The trained classifier did not beat it at the same number of alert days. For a site that can shed "
          f"{flex:g} MW that is about ${fr['dollars_per_year']:,.0f} a year avoided at the Oncor rate. Under the 12CP rule "
          f"the PUCT took up on December 3, the rule needs about {r12['alerts'] / ny:.0f} alert days to save "
          f"${r12['dollars_per_year']:,.0f}, and 12CP pricing assumes a site under the 75 MW minimum-bill threshold.")
    how = ("Discovery: the agent reads Items 1, 7 and 7A of each 10-K (trimmed by code), returns decisions as "
           f"structured JSON, and a second pass writes the brief. Both run on {disc['model']} through the Message "
           f"Batches API; the whole discovery run cost ${disc['usage']['cost_usd']:.2f}. Value: a day is a hit only "
           "if it holds the month's peak hour and that hour falls inside the cut window. Thresholds for both signals "
           "are set to the same alert budget using earlier years only, then applied to the test year.")
    data = {"value": value, "discovery": {**disc, "companies": clean(companies)},
            "readout": bold(clean(readout)) if readout else None, "subtitle": "Discovery agent plus a peak-call backtest",
            "s2text": html.escape(s2), "how": html.escape(how),
            "first_company": next((t for t in ("VST", "NRG") if t in companies), next(iter(companies)))}
    page = (ROOT / "docs/template.html").read_text()
    desc = (f"Discovery agent on five public 10-Ks, then a backtest on ERCOT data: it caught "
            f"{y['forecast_rule']['caught']} of {y['perfect']['peaks']} 4CP peaks on a rule using ERCOT's own forecast.")
    page = page.replace("__DESC__", html.escape(desc)).replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    out = ROOT / "docs/index.html"
    out.write_text(page)
    subprocess.run([sys.executable, str(ROOT / "scripts/demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("built", out)


def check():
    p = ROOT / "docs/index.html"
    if not p.exists():
        print("no page yet")
        return
    s = p.read_text()
    assert "__DATA__" not in s and "__DESC__" not in s, "placeholders left"
    visible = re.sub(r"<script.*?</script>", "", s, flags=re.S)
    assert not DASHES.search(visible), "dash in visible text"
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', s, re.S).group(1))
    assert not DASHES.search(json.dumps(data["discovery"], ensure_ascii=False)), "dash in discovery text"
    print("page ok")


if __name__ == "__main__":
    check() if "--check" in sys.argv else build()
