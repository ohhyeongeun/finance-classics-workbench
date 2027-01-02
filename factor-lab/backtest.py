"""Run one offline equal-weight USD study. Inputs and results stay local."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile
import zipfile

import factor_lab as lab
from offline_data import InputError, calendar, load, local_path

TRACKS = ("gross", "net", "hold_gross", "hold_net", "benchmark")
LEDGER = ("event_id", "kind", "strategy", "date", "symbol", "signed_notional",
          "commission", "slippage")


def rebalance(positions, wealth, rate):
    """Solve n*x + rate*sum(abs(x-old_i)) = wealth (cash included)."""
    target = wealth / len(positions)
    for _ in range(32):  # contraction constant <= 0.1 under the CLI limit
        trades = [target - p for p in positions]
        updated = (wealth - rate * math.fsum(map(abs, trades))) / len(positions)
        if math.isclose(target, updated, rel_tol=1e-15):
            return target, trades
        target = updated
    raise ArithmeticError("Cost calculation failed to converge.")


def simulate(panel, periods, meta, fee, slip):
    names = sorted(set(panel) - {meta["benchmark"]})
    value = dict.fromkeys(TRACKS, 1.0)
    positions = [0.0] * len(names)
    ledger, rows = [], []
    origin = periods[0][0]
    ref = panel[meta["benchmark"]]
    for index, days in enumerate(periods):
        start, end = days[0], days[-1]
        before = value.copy()
        equal, trades = rebalance(positions, before["net"], fee + slip)
        traded = math.fsum(map(abs, trades))
        for name, amount in zip(names, trades, strict=True):
            if not amount:
                continue
            for track in (("net", "hold_net") if index == 0 else ("net",)):
                ledger.append((f"{track}/{start}/{name}", meta["kind"], track, start,
                               name, amount, abs(amount) * fee, abs(amount) * slip))
        # Every path is valued on the same closes. A fee at the opening
        # endpoint is visible in daily drawdown even if the month recovers.
        path = {k: [] for k in TRACKS}
        for d in days:
            ratios = [panel[n][d] / panel[n][start] for n in names]
            value["gross"] = before["gross"] * statistics.fmean(ratios)
            positions = [equal * r for r in ratios]
            value["net"] = math.fsum(positions)
            value["hold_gross"] = statistics.fmean(panel[n][d] / panel[n][origin] for n in names)
            value["hold_net"] = value["hold_gross"] / (1 + fee + slip)
            value["benchmark"] = ref[d] / ref[origin]
            for key, nav in value.items():
                if not math.isfinite(nav) or nav <= 0:
                    raise InputError("Invalid NAV.")
                path[key].append(nav)
        returns = {k: value[k] / before[k] - 1 for k in TRACKS}
        rows.append(dict(month=end[:7], rebalance=start, end=end, returns=returns,
                         nav=value.copy(), traded_fraction=traded / before["net"],
                         commission=traded * fee, slippage=traded * slip, path=path))
    return rows, ledger


def drawdown(initial, series):
    peak = initial
    worst = 0.0
    for x in series:
        peak = max(peak, x)
        worst = min(worst, x / peak - 1)
    return worst


def summarize(rows, annual_rf, initial):
    rf = math.expm1(math.log1p(annual_rf) / 12)
    result = {}
    for key in TRACKS:
        rs = [row["returns"][key] for row in rows]
        sd = statistics.stdev(rs) if len(rs) >= 2 else 0.0
        daily = (v for row in rows for v in row["path"][key])
        closes = (row["nav"][key] for row in rows)
        result[key] = dict(
            total_return=rows[-1]["nav"][key] / initial[key] - 1,
            sharpe=math.sqrt(12) * (statistics.fmean(rs) - rf) / sd if sd > 1e-14 else None,
            mdd_monthly=drawdown(initial[key], closes),
            mdd_daily=drawdown(initial[key], daily))
    base = result["benchmark"]["total_return"]
    for metrics in result.values():
        metrics["vs_benchmark"] = metrics["total_return"] - base
    return dict(start=rows[0]["month"], end=rows[-1]["month"], months=len(rows),
                comparison=result,
                cost_drag=result["gross"]["total_return"] - result["net"]["total_return"],
                rebalance_effect_net=result["net"]["total_return"] - result["hold_net"]["total_return"],
                commission=math.fsum(r["commission"] for r in rows),
                slippage=math.fsum(r["slippage"] for r in rows))


def study(args):
    if (not all(math.isfinite(x) and x >= 0 for x in (args.fee_bps, args.slip_bps))
            or args.fee_bps + args.slip_bps > 1000 or not -1 < args.rf <= 1):
        raise InputError("Use nonnegative costs up to 1000 bps combined and -1 < rf <= 1.")
    panel, meta = load(args)
    periods = calendar(panel, meta)
    start, end = periods[0][-1][:7], periods[-1][-1][:7]
    split = lab.month(args.test_start) if args.test_start else None
    if args.demo and split is None:
        split = "2023-01"
    if split and not start < split <= end:
        raise InputError("Require first return month < test-start <= last return month.")
    rows, ledger = simulate(panel, periods, meta, args.fee_bps / 10000, args.slip_bps / 10000)
    initial = dict.fromkeys(TRACKS, 1.0)
    summary = {"full": summarize(rows, args.rf, initial)}
    if split:
        i = next(i for i, row in enumerate(rows) if row["month"] == split)
        summary["training"] = summarize(rows[:i], args.rf, initial)
        summary["held_out"] = summarize(rows[i:], args.rf, rows[i - 1]["nav"])
    report = {
        "schema": "finance-offline-backtest/v1", "data": meta,
        "settings": dict(assets=sorted(set(panel) - {meta["benchmark"]}),
                         currency="USD", timezone="America/New_York",
                         session="regular close assumed; weekday proxy for demo",
                         execution="previous observed month-end close; fractional; no liquidation",
                         turnover="absolute buys plus sells / opening NAV; initial purchase included",
                         initial_nav=1, fee_bps=args.fee_bps, slippage_bps=args.slip_bps,
                         rf_annual=args.rf, test_start=split, benchmark_cost_bps=0),
        "limitations": ["Fixed universe; possible survivorship and selection bias.",
                        "No exchange calendar, tax, impact or FX model. Source basis declared by caller."],
        "summary": summary, "monthly": rows, "ledger_events": len(ledger),
    }
    if meta["basis"] in ("unknown", "close"):
        report["limitations"].append("No verified total-return basis; corporate actions may distort results.")
    if meta["stale"]:
        report["limitations"].append("Stale relative to as-of date.")
    if args.factors_dir is not None:
        if not split or meta["kind"] != "real":
            raise InputError("Local French factors need real inputs and --test-start.")
        folder = local_path(args.factors_dir)
        if not folder.is_dir() or any((folder / lab.FILES[k][0]).is_symlink()
                                      or not (folder / lab.FILES[k][0]).is_file()
                                      for k in ("ff3", "mom")):
            raise InputError("Need both local FF3 and momentum ZIPs.")
        hashes = meta["factor_zip_sha256"] = {}
        ff = lab.table(lab.fetch_zip("ff3", folder, hashes=hashes), "Mkt-RF")
        mom = lab.table(lab.fetch_zip("mom", folder, hashes=hashes), "Mom")
        net = {r["month"]: r["returns"]["net"] for r in rows}
        try:
            report["net_factor_lab"] = lab.fit(ff, mom, net, start, end, split)
        except ValueError as exc:
            raise InputError("Check factor rank and coverage (24 training + 12 held-out months).") from exc
    for row in rows:
        del row["path"]
    return report, ledger


def save(report, ledger, target):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(LEDGER)
    writer.writerows(ledger)
    files = {"report.json": (json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
                             + "\n").encode(), "ledger.csv": buf.getvalue().encode()}
    if target.exists():
        if all((target / k).is_file() and not (target / k).is_symlink()
               and (target / k).stat().st_size == len(v) and (target / k).read_bytes() == v
               for k, v in files.items()):
            return
        raise InputError("Output exists with different contents. Choose a fresh directory.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        for k, v in files.items():
            (Path(tmp) / k).write_bytes(v)
        Path(tmp).rename(target)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    data = parser.add_mutually_exclusive_group(required=True)
    data.add_argument("--demo", action="store_true", help="Synthetic weekday example")
    data.add_argument("--input", type=Path, help="Local directory of SYMBOL.csv files")
    parser.add_argument("--assets", nargs="+")
    parser.add_argument("--benchmark")
    parser.add_argument("--source", help="Public identifier without secrets")
    parser.add_argument("--kind", choices=("real", "synthetic"))
    parser.add_argument("--basis", choices=("adjusted", "close", "unknown"))
    parser.add_argument("--hub", action="store_true", help="Local waisod-prices exports")
    parser.add_argument("--as-of", help="YYYY-MM-DD vintage for lag checks")
    parser.add_argument("--test-start", help="First held-out month YYYY-MM")
    parser.add_argument("--factors-dir", type=Path, help="Optional local French ZIP directory")
    parser.add_argument("--fee-bps", type=float, default=5)
    parser.add_argument("--slip-bps", type=float, default=5)
    parser.add_argument("--rf", type=float, default=0, help="Effective annual decimal rate")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        target = local_path(args.out)
        if any(target.is_relative_to(local_path(p)) for p in (args.input, args.factors_dir) if p):
            raise InputError("Output must be separate from input.")
        report, ledger = study(args)
        save(report, ledger, target)
        print(json.dumps({"kind": report["data"]["kind"], "stale": report["data"]["stale"],
                          **report["summary"]["full"]}, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, RecursionError,
            csv.Error, zipfile.BadZipFile, RuntimeError) as exc:
        # Never echo source rows, identifiers or local paths on a parsing failure.
        message = str(exc) if isinstance(exc, InputError) else "Invalid CSV, factor data or path."
        print("Backtest:", message, file=sys.stderr)
        return 1
    return 0


def block_network(event, args):
    """Guard this CLI process, including accidental future calls to lab downloaders."""
    if event.startswith(("socket.", "urllib.")):
        raise PermissionError("Offline backtest")


if __name__ == "__main__":
    sys.addaudithook(block_network)
    raise SystemExit(main())
