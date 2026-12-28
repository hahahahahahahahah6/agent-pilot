#!/usr/bin/env python3
"""Build data.json for Agent Pilot from local data sources.

Sources (all optional, pass the ones you have):
  --probe       relay probe results JSON: {"probed_at": ..., "targets": [...]}
  --market      market/intel JSON: {"updated": ..., "token": {...}, "intel": [...]}
  --price-log   markdown price-watch log with dated sections and lowest prices
  --config      manual subscription config JSON (see config.example.json)

Output data.json is meant to stay local (it may contain personal data);
the repository ships data.example.json instead. Pure standard library.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_probe(raw):
    """Normalize relay probe results into verification rows."""
    rows = []
    for t in raw.get("targets", []):
        verdict = t.get("verdict") or "未实测"
        if "失败" in verdict:
            status = "failed"
        elif "真" in verdict and "未" not in verdict:
            status = "verified"
        else:
            status = "unverified"
        rows.append({
            "name": t.get("name", "unknown"),
            "site": t.get("site", ""),
            "site_status": t.get("site_status"),
            "latency_ms": t.get("site_latency_ms"),
            "price_note": t.get("price_note", ""),
            "verdict": verdict,
            "status": status,
        })
    return {"probed_at": raw.get("probed_at"), "routes": rows}


def parse_market(raw):
    return {
        "updated": raw.get("updated"),
        "token": raw.get("token", {}),
        "account": raw.get("account", {}),
        "relay": raw.get("relay", {}),
        "intel": raw.get("intel", []),
    }


SECTION_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2})", re.M)
LOWEST_RE = re.compile(r"lowb\.cc[^。\n]*?最低 ¥([\d.]+)")


def parse_price_log(text):
    """Extract (date, lowest day-account price) points from a markdown log."""
    points = []
    sections = SECTION_RE.split(text)
    # split gives [pre, date, body, date, body, ...]
    for i in range(1, len(sections) - 1, 2):
        date, body = sections[i], sections[i + 1]
        m = LOWEST_RE.search(body)
        if m:
            points.append({"date": date, "lowest_cny": float(m.group(1))})
    # keep the last point per date, sorted by date
    by_date = {p["date"]: p for p in points}
    return [by_date[d] for d in sorted(by_date)]


def parse_config(raw):
    subs = []
    for s in raw.get("subscriptions", []):
        subs.append({
            "name": s.get("name", "Subscription"),
            "plan": s.get("plan", ""),
            "pct_remaining": s.get("pct_remaining"),
            "reset_at": s.get("reset_at"),  # ISO 8601 with offset, or null
            "note": s.get("note", ""),
        })
    return subs


def build(probe=None, market=None, price_log_text=None, config=None):
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": [],
    }
    if probe is not None:
        data["verify"] = parse_probe(probe)
        data["sources"].append({"name": "relay-probe",
                                "updated_at": data["verify"]["probed_at"]})
    if market is not None:
        data["market"] = parse_market(market)
        data["sources"].append({"name": "market-intel",
                                "updated_at": data["market"]["updated"]})
    if price_log_text is not None:
        data["price_history"] = parse_price_log(price_log_text)
        if data["price_history"]:
            data["sources"].append({
                "name": "price-watch-log",
                "updated_at": data["price_history"][-1]["date"]})
    if config is not None:
        data["subscriptions"] = parse_config(config)
        data["sources"].append({"name": "manual-config", "updated_at": None})
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--probe", help="relay probe results JSON")
    ap.add_argument("--market", help="market/intel JSON")
    ap.add_argument("--price-log", help="markdown price-watch log")
    ap.add_argument("--config", help="manual subscription config JSON")
    ap.add_argument("--out", default="data.json", help="output path")
    args = ap.parse_args(argv)

    def maybe_json(path):
        return load_json(path) if path else None

    price_text = None
    if args.price_log:
        price_text = Path(args.price_log).read_text(encoding="utf-8")

    data = build(probe=maybe_json(args.probe),
                 market=maybe_json(args.market),
                 price_log_text=price_text,
                 config=maybe_json(args.config))
    Path(args.out).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    names = ", ".join(s["name"] for s in data["sources"]) or "none"
    print(f"wrote {args.out} (sources: {names})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
