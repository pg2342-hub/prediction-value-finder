"""10-K text handling: section trimming and quote checks (all code, no model)."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

ITEM_RE = re.compile(r"^\s*item\s+(1a|1b|1c|1|2|3|4|5|6|7a|7|8|9a|9)\s*[\.:\-—–]?\s*(.*)$", re.I)
KEEP = {"1": "Business", "7": "Management's Discussion and Analysis", "7a": "Market Risk"}
MAX_CHARS = {"1": 70000, "7": 90000, "7a": 20000}


def html_to_lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style"]):
        t.decompose()
    for t in soup.find_all(["div", "p", "tr", "br", "li", "h1", "h2", "h3", "h4", "table"]):
        t.append("\n")
    text = soup.get_text(" ")
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return [ln for ln in lines if ln]


def split_items(lines: list[str]) -> dict[str, str]:
    """Return the longest body found for each Item heading (skips the table of contents)."""
    marks = []
    for i, ln in enumerate(lines):
        if len(ln) > 160:
            continue
        m = ITEM_RE.match(ln)
        if m:
            marks.append((i, m.group(1).lower()))
    best: dict[str, str] = {}
    for j, (i, item) in enumerate(marks):
        end = marks[j + 1][0] if j + 1 < len(marks) else len(lines)
        body = "\n".join(lines[i:end])
        if len(body) > len(best.get(item, "")):
            best[item] = body
    return best


def trimmed_sections(html: str) -> dict[str, str]:
    items = split_items(html_to_lines(html))
    return {k: items[k][: MAX_CHARS[k]] for k in KEEP if k in items}


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_found(quote: str, text: str) -> bool:
    q = norm(quote).strip(" .\"'")
    return len(q) >= 12 and q in norm(text)
