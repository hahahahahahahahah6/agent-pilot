#!/usr/bin/env python3
"""Build data.json for Agent Pilot from local data sources.

Sources (all optional, pass the ones you have):
  --probe       relay probe results JSON: {"probed_at": ..., "targets": [...]}
  --market      market/intel JSON: {"updated": ..., "token": {...}, "intel": [...]}
  --price-log   markdown price-watch log with dated sections and lowest prices
  --config      manual subscription config JSON (see config.example.json)
  --workers     supervision note (markdown) with per-worker status lines
  --codex-log   usage log markdown: "- YYYY-MM-DD ... N tokens" lines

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



WORKER_NAMES = ["lament GPT", "rebecca GPT", "haoli dot", "rebecca dot",
                "biz GPT", "biz dot"]


def _clean_summary(text):
    text = re.sub(r"ZIP[^,;；。]*", "", text)
    text = re.sub(r",?[\d,]+B\b", "", text)
    text = re.sub(r"SHA\s*[0-9a-f…]+", "", text)
    text = re.sub(r"[A-Za-z]:\\[^\s,;；。]*", "", text)
    text = re.sub(r"~/[^\s,;；。]*", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;；")
    return text[:110]


def parse_workers(text, observed_at=None):
    """Extract per-worker status from a supervision/hourly note.

    Only status summaries are kept; paths and hashes are stripped.
    """
    workers = []
    for name in WORKER_NAMES:
        m = re.search(r"^[-*]\s*" + re.escape(name) + r"[:：]\s*(.+)$",
                      text, re.M)
        if not m:
            continue
        body = m.group(1).strip()
        if "额度" in body:
            state, cls = "额度中", "limit"
        elif "typing=true" in body or "在干" in body or "DONE" in body:
            state, cls = "在干", "run"
        elif "空闲" in body:
            state, cls = "空闲", "idle"
        else:
            state, cls = "状态见记录", "idle"
        reset = re.search(r"(\d{1,2}:\d{2})\s*(?:\(页时\))?\s*重置", body)
        workers.append({
            "name": name, "state": state, "cls": cls,
            "task": _clean_summary(body),
            "meta": ("重置 " + reset.group(1)) if reset else "",
        })
    m = re.search(r"legion Claude[^。\n]*", text)
    if m:
        body = m.group(0)
        reset = re.search(r"(\d{1,2}:\d{2})\s*(?:PST\s*)?重置", body)
        workers.append({
            "name": "legion Claude",
            "state": "额度中" if "session limit" in body or "额度" in body else "状态见记录",
            "cls": "limit" if "session limit" in body or "额度" in body else "idle",
            "task": _clean_summary(body),
            "meta": ("重置 " + reset.group(1)) if reset else "",
        })
    return {"observed_at": observed_at, "workers": workers}


CODEX_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b.*?(\d[\d,]*) tokens", re.M)


def parse_codex_log(text, today=None):
    """Real token usage from a dated usage log. No cost is invented:
    subscription-covered usage has no per-token price here."""
    by_day = {}
    runs = {}
    for date, tokens in CODEX_RE.findall(text):
        by_day[date] = by_day.get(date, 0) + int(tokens.replace(",", ""))
        runs[date] = runs.get(date, 0) + 1
    if not by_day:
        return {"by_day": [], "today_tokens": None, "today_runs": 0,
                "month_tokens": None, "month_runs": 0, "last_date": None}
    last = max(by_day)
    today = today or last
    month = today[:7]
    return {
        "by_day": [{"date": d, "tokens": by_day[d], "runs": runs[d]}
                   for d in sorted(by_day)[-7:]],
        "today_tokens": by_day.get(today, 0),
        "today_runs": runs.get(today, 0),
        "month_tokens": sum(v for d, v in by_day.items()
                            if d.startswith(month)),
        "month_runs": sum(v for d, v in runs.items()
                          if d.startswith(month)),
        "last_date": last,
        "today": today,
    }

def build(probe=None, market=None, price_log_text=None, config=None,
          workers_text=None, workers_at=None, codex_text=None, today=None):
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
        data["renewals"] = config.get("renewals", [])
        data["sources"].append({"name": "manual-config", "updated_at": None})
    if workers_text is not None:
        data["workers"] = parse_workers(workers_text, workers_at)
        if data["workers"]["workers"]:
            data["sources"].append({"name": "supervision-note",
                                    "updated_at": workers_at})
    if codex_text is not None:
        codex = parse_codex_log(codex_text, today=today)
        data["ledger"] = {
            "codex": codex,
            "savings_cny": None,
            "note": "用量为订阅覆盖的真实 token 记录；无逐 token 价格，"
                    "不折算节省金额。",
        }
        if codex["last_date"]:
            data["sources"].append({"name": "codex-usage-log",
                                    "updated_at": codex["last_date"]})
    routes = (data.get("verify") or {}).get("routes", [])
    if routes:
        ranked = sorted(routes,
                        key=lambda r: r.get("latency_ms") or 10 ** 9)
        data["arena"] = {"routes": ranked[:2],
                         "probed_at": data["verify"].get("probed_at")}
    workers = (data.get("workers") or {}).get("workers", [])
    codex = (data.get("ledger") or {}).get("codex", {})
    data["share"] = {
        "verified": sum(1 for r in routes if r["status"] == "verified"),
        "failed": sum(1 for r in routes if r["status"] == "failed"),
        "unverified": sum(1 for r in routes if r["status"] == "unverified"),
        "workers_running": sum(1 for w in workers if w["cls"] == "run"),
        "workers_total": len(workers),
        "codex_today_tokens": codex.get("today_tokens"),
        "market_label": ((data.get("market") or {}).get("token") or {})
                        .get("label"),
    }
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--probe", help="relay probe results JSON")
    ap.add_argument("--market", help="market/intel JSON")
    ap.add_argument("--price-log", help="markdown price-watch log")
    ap.add_argument("--config", help="manual subscription config JSON")
    ap.add_argument("--workers", help="supervision note markdown")
    ap.add_argument("--workers-at", help="timestamp of the workers note")
    ap.add_argument("--codex-log", help="dated token usage log markdown")
    ap.add_argument("--today", help="YYYY-MM-DD for ledger today totals")
    ap.add_argument("--out", default="data.json", help="output path")
    args = ap.parse_args(argv)

    def maybe_json(path):
        return load_json(path) if path else None

    price_text = None
    if args.price_log:
        price_text = Path(args.price_log).read_text(encoding="utf-8")

    def maybe_text(path):
        return Path(path).read_text(encoding="utf-8") if path else None

    data = build(probe=maybe_json(args.probe),
                 market=maybe_json(args.market),
                 price_log_text=price_text,
                 config=maybe_json(args.config),
                 workers_text=maybe_text(args.workers),
                 workers_at=args.workers_at,
                 codex_text=maybe_text(args.codex_log),
                 today=args.today)
    Path(args.out).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    names = ", ".join(s["name"] for s in data["sources"]) or "none"
    print(f"wrote {args.out} (sources: {names})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
