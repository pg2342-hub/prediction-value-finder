from pvf import filings

HTML = """<html><body>
<p>Item 1. Business ..... 3</p><p>Item 7. Management's Discussion ..... 40</p>
<p>PART I</p><p>Item 1. Business</p><p>We sell power to 5 million customers in Texas.</p>
<p>Item 1A. Risk Factors</p><p>Weather matters.</p>
<p>Item 7. Management’s Discussion and Analysis</p><p>Fuel costs rose to $1,234 million in 2025.</p>
<p>Item 8. Financial Statements</p></body></html>"""


def test_sections_skip_table_of_contents():
    s = filings.trimmed_sections(HTML)
    assert "5 million customers" in s["1"]
    assert "$1,234 million" in s["7"]
    assert "Weather" not in s["1"]


def test_quote_check():
    text = "Fuel costs rose to $1,234 million in 2025, driven by gas prices."
    assert filings.quote_found("Fuel costs rose to $1,234 million in 2025", text)
    assert not filings.quote_found("Fuel costs fell to $1,234 million in 2025", text)
    assert not filings.quote_found("Fuel", text)
