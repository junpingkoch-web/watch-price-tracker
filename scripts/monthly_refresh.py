#!/usr/bin/env python3
"""Monthly ECB FX check & watch review report for watch-price-tracker.

Fetches official European Central Bank (ECB) daily euro reference rates
(https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml), compares
USD/CHF against the last recorded rate in data.js, and outputs a Markdown
checklist for all tracked watches. Does NOT fabricate secondary-market
watch transaction prices.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
DATA_PATH = Path("data.js")
REPORT_PATH = Path("monthly_report.md")


def fetch_ecb_rates() -> tuple[str, dict[str, float]]:
    req = urllib.request.Request(ECB_URL, headers={"User-Agent": "monthly-data-refresh/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    cube_time = None
    rates: dict[str, float] = {}
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "Cube" and "time" in elem.attrib:
            cube_time = elem.attrib["time"]
        elif tag == "Cube" and "currency" in elem.attrib and "rate" in elem.attrib:
            rates[elem.attrib["currency"]] = float(elem.attrib["rate"])
    if not cube_time or not {"USD", "CHF", "CNY"}.issubset(rates):
        raise ValueError(f"Incomplete ECB feed (time={cube_time}, keys={len(rates)})")
    return cube_time, rates


def parse_data_js(text: str) -> dict:
    m = re.search(r"window\.WATCH_PRICE_DATA\s*=\s*(\{.*\});?\s*$", text, re.S)
    if not m:
        raise RuntimeError("Could not parse window.WATCH_PRICE_DATA in data.js")
    raw = m.group(1)
    return json.loads(raw)


def main() -> int:
    today = date.today().isoformat()
    ecb_date, rates = fetch_ecb_rates()

    eur_usd = rates["USD"]
    eur_chf = rates["CHF"]
    eur_cny = rates["CNY"]
    usd_chf = eur_chf / eur_usd

    raw = DATA_PATH.read_text(encoding="utf-8")
    data = parse_data_js(raw)
    updated_at = data.get("updatedAt", "unknown")
    watches = data.get("watches", [])

    # Extract last noted USD/CHF cross-rate from header comments
    fx_matches = re.findall(r"(?:cross-rate|USD→CHF@|spot|USD/CHF)\s*~?([0-9]+\.[0-9]{3,4})", raw)
    prev_usd_chf_note = fx_matches[-1] if fx_matches else "0.8682"
    try:
        prev_val = float(prev_usd_chf_note)
        delta_pct = (usd_chf - prev_val) / prev_val * 100.0
        delta_str = f"{delta_pct:+.2f}%"
    except ValueError:
        delta_str = "n/a"

    rows = []
    for w in watches:
        hist = w.get("history", [])
        latest = hist[-1] if hist else {"date": "—", "price": 0}
        brand_en = w.get("brand", {}).get("en", "")
        model_en = w.get("model", {}).get("en", "")
        ref = w.get("ref", "")
        rows.append(f"| {brand_en} {model_en} | `{ref}` | `{latest['date']}` | {latest['price']:,} CHF | [ ] Checked |")

    report = f"""## watch-price-tracker — Monthly Market-Data Review ({today[:7]})

**Last `data.js` update:** `{updated_at}` · **Tracked references:** `{len(watches)}`
**ECB Reference Date:** `{ecb_date}` ([official XML feed]({ECB_URL}))

### Live ECB Exchange Rates
| Pair | Latest ECB (`{ecb_date}`) | Notes |
| --- | ---: | --- |
| `EUR/USD` | `{eur_usd:.4f}` | Official ECB daily reference |
| `EUR/CHF` | `{eur_chf:.4f}` | Official ECB daily reference |
| `EUR/CNY` | `{eur_cny:.4f}` | Official ECB daily reference |
| **`USD/CHF`** | **`{usd_chf:.4f}`** | vs. last noted `{prev_usd_chf_note}` (**{delta_str}**) |

### Review Checklist (Add `{today[:7]}` Data Point)
- [ ] Cross-check public secondary-market estimates (WatchCharts / Chrono24 / dealer & auction medians) using `USD/CHF ≈ {usd_chf:.4f}` (round to nearest 5 CHF).
- [ ] Flag any reference moving **> 15–20%** for manual sanity check instead of silently overwriting.
- [ ] Preserve `note` source-disclosure wording and verified reference numbers (`5711/1A-010`, `WSSA0029`).
- [ ] Update `updatedAt` in `data.js` to the review date once checked.

| Watch | Ref | Latest Date | Latest CHF | Status |
| --- | --- | --- | ---: | --- |
""" + "\n".join(rows) + "\n\n> Note: Secondary-market prices are never fabricated automatically; this monthly issue supplies live ECB FX conversion benchmarks and the complete reference checklist.\n"

    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"ecb_date={ecb_date}\n")
            f.write(f"month={today[:7]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
