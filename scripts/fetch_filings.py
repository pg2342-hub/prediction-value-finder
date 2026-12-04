"""Download each company's latest 10-K from SEC EDGAR and keep Items 1, 7 and 7A.

SEC asks automated clients to send a descriptive User-Agent with contact
details; it is read from the SEC_USER_AGENT secret.
"""
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvf import config, filings  # noqa: E402

UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", "prediction-value-finder")}


def get(url):
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    time.sleep(0.3)  # stay well under SEC's 10 requests per second
    return r


def main():
    tickers = {v["ticker"]: v for v in get("https://www.sec.gov/files/company_tickers.json").json().values()}
    out_dir = ROOT / "data/filings"
    out_dir.mkdir(parents=True, exist_ok=True)
    index = []
    for c in config.COMPANIES:
        t = tickers[c["ticker"]]
        cik = int(t["cik_str"])
        sub = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
        rec = sub["filings"]["recent"]
        i = next(k for k, f in enumerate(rec["form"]) if f == "10-K")
        acc = rec["accessionNumber"][i].replace("-", "")
        doc = rec["primaryDocument"][i]
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
        secs = filings.trimmed_sections(get(url).text)
        entry = {"ticker": c["ticker"], "name": t["title"], "lane": c["lane"], "cik": cik,
                 "filed": rec["filingDate"][i], "period": rec["reportDate"][i], "url": url,
                 "sections": {k: len(v) for k, v in secs.items()}}
        (out_dir / f"{c['ticker']}.json").write_text(json.dumps({**entry, "text": secs}, indent=1))
        index.append(entry)
        print(entry)
    (out_dir / "index.json").write_text(json.dumps(index, indent=1))


if __name__ == "__main__":
    main()
