"""All fixtures here are synthetic, including the mock provider/ZIP responses."""
import contextlib
import csv
import io
import json
import math
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import backtest as bt
import factor_lab as lab
import offline_data as data


class Accounting(unittest.TestCase):
    def test_self_financing_and_sell_side(self):
        target, traded = bt.rebalance([.6, .4], 1, .01)
        self.assertAlmostEqual(target, .499)
        self.assertAlmostEqual(traded[0], -.101)
        self.assertAlmostEqual(traded[1], .099)
        self.assertAlmostEqual(sum(traded) + .01 * sum(map(abs, traded)), 0)
        self.assertEqual(bt.rebalance([.5, .5], 1, .001), (.5, [0, 0]))

    def test_two_month_oracle_and_costs(self):
        panel = {"A": {"t0": 1, "t1": 1.2, "t2": 1.2},
                 "B": {"t0": 1, "t1": .8, "t2": 1.6},
                 "X": {"t0": 2, "t1": 1, "t2": 2}}
        periods = [["t0", "t1"], ["t1", "t2"]]
        rows, ledger = bt.simulate(panel, periods, dict(benchmark="X", kind="synthetic"),
                                   .003, .007)
        self.assertAlmostEqual(rows[0]["nav"]["net"], 1 / 1.01)
        self.assertAlmostEqual(rows[1]["traded_fraction"], .2)
        self.assertAlmostEqual(rows[1]["commission"], .2 * .003 / 1.01)
        self.assertAlmostEqual(rows[1]["slippage"], .2 * .007 / 1.01)
        self.assertAlmostEqual(rows[1]["nav"]["net"], .998 * 1.5 / 1.01)
        self.assertAlmostEqual(rows[1]["nav"]["gross"], 1.5)
        self.assertAlmostEqual(rows[1]["nav"]["hold_net"], 1.4 / 1.01)
        self.assertAlmostEqual(rows[1]["nav"]["benchmark"], 1)
        self.assertEqual(len(ledger), 6)
        self.assertEqual(len(set(e[0] for e in ledger)), 6)

    def test_sharpe_rf_initial_peak_and_daily_trough(self):
        rows = [dict(month=str(i), returns=dict.fromkeys(bt.TRACKS, r),
                     nav=dict.fromkeys(bt.TRACKS, v), path=dict.fromkeys(bt.TRACKS, path),
                     commission=0, slippage=0)
                for i, (r, v, path) in enumerate([(-.2, .8, [1, .5, .8]), (.25, 1, [.8, 1])])]
        s = bt.summarize(rows, 1.01**12 - 1, dict.fromkeys(bt.TRACKS, 1))
        m = s["comparison"]["net"]
        self.assertAlmostEqual(m["sharpe"], (.025 - .01) * math.sqrt(12) / (.45 / math.sqrt(2)))
        self.assertAlmostEqual(m["mdd_monthly"], -.2)
        self.assertAlmostEqual(m["mdd_daily"], -.5)
        for sub in (rows[:1], rows[:1] * 2):
            s = bt.summarize(sub, 0, dict.fromkeys(bt.TRACKS, 1))
            self.assertIsNone(s["comparison"]["net"]["sharpe"])


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.inputs = self.root / "prices"
        self.inputs.mkdir()
        self.args = ["--input", str(self.inputs), "--assets", "A", "B", "--benchmark", "X",
                     "--source", "fixture", "--basis", "adjusted", "--kind", "synthetic",
                     "--as-of", "2024-01-02", "--test-start", "2023-01"]
        for target in ("socket.socket", "factor_lab.urlopen"):
            guard = patch(target, side_effect=AssertionError("network attempted"))
            guard.start()
            self.addCleanup(guard.stop)

    def write_inputs(self):
        for symbol, series in zip("ABX", data.demo().values()):
            with (self.inputs / (symbol + ".csv")).open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Date", "Adj Close"])
                writer.writerows(series.items())

    def run_cli(self, args, ok=True, out=None):
        output = out or self.out
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = bt.main(args + ["--out", str(output)])
        self.assertEqual(code, 0 if ok else 1, err.getvalue())
        if ok:
            return json.loads((output / "report.json").read_bytes())

    def test_demo_golden_duplicate_free_and_repeatable(self):
        report = self.run_cli(["--demo"])
        self.assertEqual(report["data"]["kind"], "synthetic")
        s = report["summary"]
        self.assertEqual((s["training"]["months"], s["held_out"]["months"]), (36, 12))
        self.assertAlmostEqual(s["full"]["comparison"]["net"]["total_return"], .303447363225, 10)
        self.assertAlmostEqual(s["full"]["comparison"]["net"]["sharpe"], .448383034678, 10)
        self.assertAlmostEqual(s["full"]["comparison"]["net"]["mdd_daily"], -.250335188517, 10)
        other = self.root / "other"
        self.run_cli(["--demo"], out=other)
        self.run_cli(["--demo"])
        self.run_cli(["--demo", "--fee-bps", "1"], False)
        for name in ("ledger.csv", "report.json"):
            self.assertEqual((other / name).read_bytes(), (self.out / name).read_bytes())
        with (self.out / "ledger.csv").open(newline="") as f:
            events = list(csv.DictReader(f))
        self.assertEqual(len({e["event_id"] for e in events}), report["ledger_events"])
        self.assertEqual(len(events), report["ledger_events"])
        for key in ("commission", "slippage"):
            self.assertAlmostEqual(sum(float(e[key]) for e in events if e["strategy"] == "net"),
                                   s["full"][key])

    def test_zero_cost_and_chronological_compounding(self):
        s = self.run_cli(["--demo", "--fee-bps", "0", "--slip-bps", "0"])["summary"]
        self.assertAlmostEqual(s["full"]["cost_drag"], 0)
        for k in bt.TRACKS:
            a, b, c = [s[t]["comparison"][k]["total_return"] for t in ("training", "held_out", "full")]
            self.assertAlmostEqual((1+a)*(1+b), 1+c)

    def test_same_returns_as_factor_lab_and_last_month_dropped(self):
        self.write_inputs()
        args = self.args.copy()
        args.remove("B")
        report = self.run_cli(args)
        expected = lab.prices(self.inputs / "A.csv")
        self.assertEqual(list(expected), [r["month"] for r in report["monthly"]])
        self.assertEqual(report["data"]["excluded_month"], "2024-01")
        for r in report["monthly"]:
            self.assertAlmostEqual(expected[r["month"]], r["returns"]["gross"])

    def test_holdout_and_partial_month_cannot_affect_past(self):
        self.write_inputs()
        first = self.run_cli(self.args)
        p = self.inputs / "A.csv"
        lines = p.read_text().splitlines()
        lines[-1] = "2024-01-02,999999"
        p.write_text("\n".join(lines))
        last = self.run_cli(self.args, out=self.root / "last")
        self.assertEqual(first["monthly"], last["monthly"])
        lines = [s[:11]+"999" if s.startswith("2023-") else s for s in lines]
        p.write_text("\n".join(lines))
        other = self.run_cli(self.args, out=self.root / "later")
        self.assertEqual(first["summary"]["training"], other["summary"]["training"])
        self.assertNotEqual(first["summary"]["held_out"], other["summary"]["held_out"])
        self.assertEqual(first["monthly"][36]["traded_fraction"], other["monthly"][36]["traded_fraction"])

    def test_missing_or_delisted_asset_cannot_disappear(self):
        self.write_inputs()
        p = self.inputs / "A.csv"
        lines = p.read_text().splitlines()
        for subset in (lines[:-80], lines[:11]+lines[12:], lines[1:], lines+[lines[-1]]):
            p.write_text("\n".join(subset))
            self.run_cli(self.args, False)
        p.unlink()
        self.run_cli(self.args, False)
        self.assertFalse(self.out.exists())

    def test_schema_date_price_size_and_paths(self):
        self.write_inputs()
        p = self.inputs / "A.csv"
        for s in ("Date,Close\n2022-01-03,1", "Date,Adj Close,adj close\n2022-01-03,1,1",
                  "Date,Adj Close\n2023-02-29,1", "Date,Adj Close\n2022-02-01,2,3",
                  "Date,Adj Close\n2022-01-03,1\n2022-01-03,1"):
            with self.assertRaises(ValueError):
                lab.daily_prices(io.StringIO(s))
        for val in ("nan", "inf", "0", "-1", "", "=1+1", "1e999"):
            with self.assertRaises(ValueError):
                lab.daily_prices(io.StringIO("Date,Adj Close\n2022-01-03," + val))
        with p.open("wb") as f:
            f.truncate(lab.CAP + 1)
        with self.assertRaises(ValueError):
            data.read_csv(p)
        p.unlink()
        p.symlink_to(self.inputs / "B.csv")
        self.run_cli(self.args, False)
        self.run_cli(self.args, False, out=self.inputs / "out")
        self.assertFalse(self.out.exists())

    def test_invalid_settings_no_demo_fallback(self):
        for extra in (["--fee-bps", "-1"], ["--slip-bps", "inf"], ["--rf", "nan"],
                      ["--fee-bps", "1001"], ["--test-start", "2024-03"], ["--kind", "real"]):
            self.run_cli(["--demo"] + extra, False)
        self.write_inputs()
        for extra in (["--assets", "A", "A"], ["--assets", "../A"], ["--benchmark", "A"],
                      ["--as-of", "2023-12-31"], ["--source", "<script>"]):
            self.run_cli(self.args + extra, False)
        self.assertFalse(self.out.exists())

    def test_stale_flag_and_common_gap(self):
        self.write_inputs()
        report = self.run_cli(self.args + ["--as-of", "2024-02-01"])
        self.assertTrue(report["data"]["stale"])
        series = {k: v for k, v in data.demo()["SYN_A"].items() if not k.startswith("2022-04")}
        with self.assertRaises(ValueError):
            data.calendar({"X": series}, {"benchmark": "X", "as_of": "2024-02-01"})

    def test_hub_field_and_symbol_validation(self):
        for symbol, series in zip("ABX", data.demo().values()):
            with (self.inputs / (symbol+".csv")).open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(data.HUB_HEADER)
                for day, v in series.items():
                    meta = dict(ticker=symbol, field="closeAdj", closeAdj=str(v), currency=None)
                    writer.writerow(["waisod-prices", symbol, day, v, "", json.dumps(meta)])
        report = self.run_cli(self.args + ["--hub"])
        self.assertEqual(report["data"]["hub_field"], "closeAdj")
        self.run_cli(self.args + ["--hub", "--basis", "close"], False, self.root / "bad")
        (self.inputs / "A.csv").write_bytes((self.inputs / "B.csv").read_bytes())
        self.run_cli(self.args + ["--hub"], False, self.root / "bad")

    def test_local_factor_zip_integration_without_network(self):
        # Exercise the real-input branch with mock archives in a temporary directory only.
        self.write_inputs()
        args = self.args + ["--kind", "real", "--factors-dir", str(self.inputs)]
        self.run_cli(args, False)
        rng = random.Random(17)
        for key, header in (("ff3", "Mkt-RF,SMB,HML,RF"), ("mom", "Mom")):
            archive, member = lab.FILES[key]
            lines = ["," + header]
            for n in range(48):
                nums = ",".join(str(rng.uniform(-2, 2)) for _ in header.split(","))
                lines.append(f"{2020+n//12}{n%12+1:02d},{nums}")
            with zipfile.ZipFile(self.inputs / archive, "w") as z:
                z.writestr(member, "\n".join(lines))
        report = self.run_cli(args)
        result = report["net_factor_lab"]
        self.assertEqual(result["held_out"]["months"], 12)
        self.assertEqual(result["training"]["months"], 36)
        net = {r["month"]: r["returns"]["net"] for r in report["monthly"]}
        self.assertEqual(result, lab.fit(lab.table(lab.fetch_zip("ff3", self.inputs), "Mkt-RF"),
                                        lab.table(lab.fetch_zip("mom", self.inputs), "Mom"),
                                        net, "2020-01", "2023-12", "2023-01"))
