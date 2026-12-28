import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update_data as ud


class TestParseProbe(unittest.TestCase):
    def test_statuses(self):
        raw = {"probed_at": "2026-12-27T09:39:05-08:00", "targets": [
            {"name": "a", "site": "https://a.example", "site_status": 200,
             "site_latency_ms": 100, "price_note": "x", "verdict": "未实测（无 key）"},
            {"name": "b", "site_status": 200, "site_latency_ms": 200,
             "verdict": "实测失败"},
            {"name": "c", "site_status": 200, "site_latency_ms": 300,
             "verdict": "指纹验真通过，真模型"},
        ]}
        out = ud.parse_probe(raw)
        self.assertEqual([r["status"] for r in out["routes"]],
                         ["unverified", "failed", "verified"])
        self.assertEqual(out["probed_at"], "2026-12-27T09:39:05-08:00")

    def test_empty(self):
        self.assertEqual(ud.parse_probe({})["routes"], [])


class TestParsePriceLog(unittest.TestCase):
    LOG = """# log
## 2026-12-26 05:26 PST
- 最低：lowb.cc 已接码日抛成品号最低 ¥25.29（库存 3）。
## 2026-12-27 17:26 PST
- 最低：lowb.cc 已接码日抛成品号最低 ¥23.29（库存 29）。
## 2026-12-28 05:26 PST
- 本轮无数据。
"""

    def test_points(self):
        pts = ud.parse_price_log(self.LOG)
        self.assertEqual(pts, [
            {"date": "2026-12-26", "lowest_cny": 25.29},
            {"date": "2026-12-27", "lowest_cny": 23.29},
        ])


class TestBuild(unittest.TestCase):
    def test_sources_and_config(self):
        data = ud.build(
            market={"updated": "2026-12-27 17:04 PST",
                    "token": {"label": "x"}, "intel": []},
            config={"subscriptions": [
                {"name": "Claude", "plan": "Max", "pct_remaining": 18,
                 "reset_at": "2026-12-28T01:10:00-08:00", "note": "n"}]})
        self.assertEqual([s["name"] for s in data["sources"]],
                         ["market-intel", "manual-config"])
        self.assertEqual(data["subscriptions"][0]["pct_remaining"], 18)
        self.assertIn("generated_at", data)

    def test_cli_writes_file(self):
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "probe.json"
            probe.write_text(json.dumps({"probed_at": "t", "targets": []}))
            out = Path(td) / "data.json"
            self.assertEqual(ud.main(["--probe", str(probe),
                                      "--out", str(out)]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["verify"]["routes"], [])


class TestWorkersAndLedger(unittest.TestCase):
    NOTE = """- lament GPT: 额度12/28 3:16重置,不ping。
- haoli dot: 书坊段;typing=true。
- legion Claude单线:session limit 01:10 PST重置未到。
"""

    def test_workers(self):
        out = ud.parse_workers(self.NOTE, "2026-12-28 01:03 PST")
        by = {w["name"]: w for w in out["workers"]}
        self.assertEqual(by["lament GPT"]["cls"], "limit")
        self.assertEqual(by["lament GPT"]["meta"], "重置 3:16")
        self.assertEqual(by["haoli dot"]["cls"], "run")
        self.assertEqual(by["legion Claude"]["meta"], "重置 01:10")

    def test_codex_log(self):
        log = "- 2026-12-27 a build: 10,000 tokens\n- 2026-12-28 b build: 25,371 tokens\n"
        out = ud.parse_codex_log(log, today="2026-12-28")
        self.assertEqual(out["today_tokens"], 25371)
        self.assertEqual(out["month_tokens"], 35371)
        self.assertEqual(out["month_runs"], 2)

    def test_build_share_and_arena(self):
        data = ud.build(
            probe={"probed_at": "t", "targets": [
                {"name": "a", "site_latency_ms": 100, "verdict": "实测失败"},
                {"name": "b", "site_latency_ms": 200, "verdict": "未实测"}]},
            workers_text=self.NOTE, workers_at="t",
            codex_text="- 2026-12-28 b: 100 tokens", today="2026-12-28")
        self.assertEqual(data["share"]["failed"], 1)
        self.assertEqual(data["share"]["workers_running"], 1)
        self.assertEqual([r["name"] for r in data["arena"]["routes"]],
                         ["a", "b"])
        self.assertIsNone(data["ledger"]["savings_cny"])


if __name__ == "__main__":
    unittest.main()
