# Agent Pilot

**AI quota autopilot: never down, never fake, never overpaying.**

Agent Pilot is a single-page dashboard for people who run several AI
subscriptions and API relay routes at once. It shows what quota is left,
which relay routes are actually verified (and which are untested or failed),
what token prices are doing, and — the point — which route you should use
right now.

![Agent Pilot on mobile](docs/screenshot-mobile.png)

## Data honesty

Every module is fed by real records or shows "no data yet" — there are no
demo numbers anywhere. Every module carries a source badge with its data
timestamp:

| Module | Status |
|---|---|
| Verification radar | **Real** — fed by relay probe results (`--probe`) |
| Token market | **Real** — price-watch history + market intel (`--price-log`, `--market`) |
| Deal radar | **Real** — intel items from your market scan (`--market`) |
| Smart dispatch | **Computed** — recommends from verification results + quota config; never recommends an untested route |
| Quota wall | **Manual config** — subscription quotas have no official API, so you maintain `config.json`; countdowns are computed live |
| Workers | **Real** — status summaries parsed from supervision notes (`--workers`) |
| Usage ledger | **Real** — dated token usage log (`--codex-log`); subscription-covered usage has no per-token price, so no savings amount is invented |
| Arena | **Real routes** — two probe routes compared on status/latency/list price; votes are stored only in your browser |
| Share card | **Generated** — from the day's real verification/worker/usage data; empty items are omitted |
| Failover | **Decision demo** — walks your real verification list, explicitly does not switch real traffic or change routing config |

If `data.json` is missing, every module shows "no data yet / collecting"
instead of demo numbers. Stale data (>48h) is flagged. Unknown quota
percentages are shown as unknown, never guessed.

## Quick start

```bash
# 1. Configure your subscriptions (manual, no official API exists)
cp config.example.json config.json   # edit pct_remaining / reset_at

# 2. Generate data.json from whatever local sources you have
python3 scripts/update_data.py \
  --probe path/to/probe-results.json \
  --market path/to/market.json \
  --price-log path/to/price-watch-log.md \
  --config config.json \
  --workers path/to/supervision-note.md --workers-at "2026-01-01 01:03 PST" \
  --codex-log path/to/usage-log.md --today 2026-01-01 \
  --out data.json

# 3. Serve the folder (fetch needs http, not file://)
python3 -m http.server 8000
# open http://127.0.0.1:8000/
```

All sources are optional; pass only what you have. `data.json` and
`config.json` are gitignored — they may contain personal data and must not
be committed. See `data.example.json` for the schema.

## Data sources

- **Relay probe** (`--probe`): JSON with `probed_at` and `targets[]`
  (`name`, `site`, `site_status`, `site_latency_ms`, `price_note`,
  `verdict`). Verdicts containing 失败 map to `failed`, verdicts asserting a
  verified real model map to `verified`, everything else is `unverified`
  and is never recommended.
- **Market intel** (`--market`): JSON with `updated`, `token`, `account`,
  and `intel[]` (`title`, `body`, `date`, `tag`).
- **Price-watch log** (`--price-log`): markdown with dated `## YYYY-MM-DD`
  sections; the script extracts the lowest day-account price per day.
- **Subscription config** (`--config`): see `config.example.json`.
  `reset_at` is ISO 8601 with timezone offset, or `null`;
  `pct_remaining: null` means unknown and is displayed as unknown.
  `renewals[]` feeds the renewal alarms.
- **Supervision note** (`--workers`): markdown with `- name: status` lines;
  only status summaries are kept, paths and hashes are stripped.
- **Usage log** (`--codex-log`): markdown lines
  `- YYYY-MM-DD ... N tokens`; totals are computed per day/month.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Roadmap

- [x] Usage ledger from dated token records (no invented savings)
- [x] Worker status from supervision notes
- [ ] Savings amount once per-token cost records exist
- [ ] Subscription quota via local CLI usage logs (Claude Code / Codex)
- [ ] Real failover through a local routing proxy
- [ ] Crowdsourced verification probes
- [ ] Desktop tray / phone widget

## License

MIT
