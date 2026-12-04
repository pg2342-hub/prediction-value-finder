"""Discovery agent: read each 10-K's Business, MD&A and Market Risk sections and
list the recurring decisions where a better prediction from the company's own
tables changes its P&L, then write a one-page use-case brief for the top pick.

Both passes run through the Message Batches API (half price). Code checks every
quote against the filing text; a decision whose quotes are not in the filing is
dropped before ranking, and the result records how many were dropped.
"""
import json
import re
import sys
import time
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvf import filings  # noqa: E402

MODEL = "claude-opus-5-5"
OUT = ROOT / "runs/discovery"

SYSTEM = """You are a deployment strategist for a company that sells a tabular prediction model: it takes a customer's own tables (rows of past events with their outcomes) and predicts classifications, numbers or time series. Your job before any build is to find the recurring business decisions where a better prediction changes the profit and loss statement, and to write that down so an engineer and the customer's operator agree on what success means.

You only know what the filing says. Every quote you give must be copied exactly, word for word, from the filing text provided (a sentence or clause of 12 to 60 words). Do not stitch quotes together or paraphrase inside quotation marks. A dollar figure you rely on must appear in a quote. If the filing gives no number for a decision, say so in dollars_at_stake rather than estimating one."""

DECISION = {
    "type": "object", "additionalProperties": False,
    "required": ["id", "decision", "prediction", "task", "owner", "data_table", "evidence_quote",
                 "dollars_quote", "dollars_at_stake", "better_prediction_changes", "data_readiness",
                 "readiness_reason", "value_score", "readiness_score", "pilot_speed_score"],
    "properties": {
        "id": {"type": "string"},
        "decision": {"type": "string"},
        "prediction": {"type": "string"},
        "task": {"type": "string", "enum": ["classification", "regression", "time series"]},
        "owner": {"type": "string"},
        "data_table": {"type": "string"},
        "evidence_quote": {"type": "string"},
        "dollars_quote": {"type": "string"},
        "dollars_at_stake": {"type": "string"},
        "better_prediction_changes": {"type": "string"},
        "data_readiness": {"type": "string", "enum": ["ready", "needs joining", "needs collection"]},
        "readiness_reason": {"type": "string"},
        "value_score": {"type": "integer"},
        "readiness_score": {"type": "integer"},
        "pilot_speed_score": {"type": "integer"},
    },
}
DISCOVERY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["business_in_one_line", "decisions", "top_pick", "top_pick_reason"],
    "properties": {
        "business_in_one_line": {"type": "string"},
        "decisions": {"type": "array", "items": DECISION},
        "top_pick": {"type": "string"},
        "top_pick_reason": {"type": "string"},
    },
}
BRIEF_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "decision", "what_we_predict", "training_table", "why_it_matters_quote",
                 "value_logic", "assumptions", "pilot_scope", "pilot_weeks", "success_metric",
                 "go_no_go", "risks", "first_questions"],
    "properties": {
        "title": {"type": "string"},
        "decision": {"type": "string"},
        "what_we_predict": {"type": "string"},
        "training_table": {"type": "string"},
        "why_it_matters_quote": {"type": "string"},
        "value_logic": {"type": "string"},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "pilot_scope": {"type": "string"},
        "pilot_weeks": {"type": "integer"},
        "success_metric": {"type": "string"},
        "go_no_go": {"type": "string"},
        "risks": {"type": "array", "items": {"type": "string"}},
        "first_questions": {"type": "array", "items": {"type": "string"}},
    },
}


def filing_block(f):
    parts = [f"Company: {f['name']} ({f['ticker']}). Form 10-K filed {f['filed']} for the period ending {f['period']}."]
    for k, title in filings.KEEP.items():
        if k in f["text"]:
            parts.append(f"=== Item {k.upper()} ({title}) ===\n{f['text'][k]}")
    return "\n\n".join(parts)


def run_batch(client, reqs, label):
    b = client.messages.batches.create(requests=reqs)
    print(f"{label}: batch {b.id}")
    while True:
        b = client.messages.batches.retrieve(b.id)
        if b.processing_status == "ended":
            break
        time.sleep(30)
    out, usage = {}, {"input_tokens": 0, "output_tokens": 0}
    for r in client.messages.batches.results(b.id):
        if r.result.type != "succeeded":
            print(f"{r.custom_id}: {r.result.type}")
            continue
        msg = r.result.message
        usage["input_tokens"] += msg.usage.input_tokens
        usage["output_tokens"] += msg.usage.output_tokens
        if msg.stop_reason == "refusal":
            print(f"{r.custom_id}: refusal")
            continue
        text = next(x.text for x in msg.content if x.type == "text")
        out[r.custom_id] = json.loads(text)
    return out, usage


def params(user, schema):
    return MessageCreateParamsNonStreaming(
        model=MODEL, max_tokens=16000, system=SYSTEM,
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": user}],
    )


NUM_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s*(?:%|percent|million|billion|thousand)?", re.I)


def numbers_unsupported(text, sources):
    """Numbers in the brief's value logic that appear in neither the filing nor the stated assumptions."""
    src = filings.norm(" ".join(sources))
    bad = []
    for m in NUM_RE.findall(text):
        core = re.sub(r"[^\d.]", "", m).strip(".")
        if len(core.replace(".", "")) < 2:
            continue
        if core not in re.sub(r"[,$]", "", src):
            bad.append(m.strip())
    return bad


def main():
    client = anthropic.Anthropic()
    OUT.mkdir(parents=True, exist_ok=True)
    index = json.loads((ROOT / "data/filings/index.json").read_text())
    files = {e["ticker"]: json.loads((ROOT / f"data/filings/{e['ticker']}.json").read_text()) for e in index}

    ask = ("List the four to six most valuable recurring decisions in this company where a better prediction "
           "from its own tables would change its P&L. Score each 1 to 5 on value, data readiness and speed to a "
           "first pilot. Then pick the one to start with.")
    disc, u1 = run_batch(client, [Request(custom_id=t, params=params(filing_block(f) + "\n\n" + ask, DISCOVERY_SCHEMA))
                                  for t, f in files.items()], "discovery")

    results = {}
    for t, d in disc.items():
        full = " ".join(files[t]["text"].values())
        kept, dropped = [], []
        for dec in d["decisions"]:
            ok_e = filings.quote_found(dec["evidence_quote"], full)
            ok_d = filings.quote_found(dec["dollars_quote"], full)
            dec["quotes_verified"] = ok_e and ok_d
            (kept if dec["quotes_verified"] else dropped).append(dec)
        top = next((x for x in kept if x["id"] == d["top_pick"]), None)
        if top is None and kept:
            top = max(kept, key=lambda x: (x["value_score"] + x["readiness_score"] + x["pilot_speed_score"]))
        results[t] = {**{k: files[t][k] for k in ("ticker", "name", "lane", "filed", "period", "url")},
                      "business_in_one_line": d["business_in_one_line"], "decisions": kept,
                      "dropped_unverified": dropped, "top_pick": top["id"] if top else None,
                      "top_pick_reason": d["top_pick_reason"] if top and top["id"] == d["top_pick"] else
                      "Model's pick failed the quote check; highest-scoring verified decision used."}

    brief_reqs = []
    for t, r in results.items():
        top = next((x for x in r["decisions"] if x["id"] == r["top_pick"]), None)
        if not top:
            continue
        ask2 = ("Write a one-page use-case brief for this decision, for the customer's operator and the engineer "
                "who will build it. value_logic must use only numbers from the filing quotes or from the listed "
                "assumptions, and every assumption must be labeled as an assumption. Keep each field short.\n\n"
                f"Decision:\n{json.dumps(top, indent=1)}")
        brief_reqs.append(Request(custom_id=t, params=params(filing_block(files[t]) + "\n\n" + ask2, BRIEF_SCHEMA)))
    briefs, u2 = run_batch(client, brief_reqs, "briefs")

    for t, b in briefs.items():
        full = " ".join(files[t]["text"].values())
        b["quote_verified"] = filings.quote_found(b["why_it_matters_quote"], full)
        b["unsupported_numbers"] = numbers_unsupported(b["value_logic"], [full] + b["assumptions"])
        results[t]["brief"] = b

    # Opus 5.5 list price $4 / $20 per million tokens; batches are half price.
    usage = {k: u1[k] + u2[k] for k in u1}
    usage["cost_usd"] = round((usage["input_tokens"] * 4 + usage["output_tokens"] * 20) / 1e6 / 2, 2)
    (OUT / "results.json").write_text(json.dumps({"model": MODEL, "usage": usage, "companies": results}, indent=1))
    for t, r in results.items():
        print(t, "kept", len(r["decisions"]), "dropped", len(r["dropped_unverified"]), "top", r["top_pick"],
              "brief quote ok", r.get("brief", {}).get("quote_verified"),
              "unsupported", r.get("brief", {}).get("unsupported_numbers"))
    print("usage", usage)


if __name__ == "__main__":
    main()
