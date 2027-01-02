"""Local inputs for the USD daily-close backtest. No remote data fallback."""
import csv
from datetime import date, timedelta
import hashlib
import io
import json
from pathlib import Path
import re

from factor_lab import CAP, daily_prices, month_ends, ordinal

SYMBOL = re.compile(r"[A-Z][A-Z0-9.-]{0,19}")
HUB_HEADER = ["source", "series", "period", "value", "unit", "metadata"]
MAX_ROWS = 30_000


class InputError(ValueError):
    """Safe, fixed diagnostic that does not contain external row content."""


def local_path(path):
    if str(path).startswith(("//", "\\\\")) or ":" in str(path)[2:]:
        raise InputError("Use local paths only.")
    return Path(path).resolve()


def read_csv(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > CAP:
        raise InputError("Expected a regular local CSV up to 8 MiB.")
    with path.open("rb") as stream:
        raw = stream.read(CAP + 1)
    if len(raw) > CAP or raw.count(b"\n") > MAX_ROWS + 1 or b"\0" in raw:
        raise InputError("CSV exceeds limits or contains NUL.")
    return raw


def hub_stream(stream, name, basis):
    """Normalize an exported open-data-api-hub waisod-prices series in memory."""
    reader = csv.DictReader(stream, strict=True)
    if reader.fieldnames != HUB_HEADER or basis == "unknown":
        raise InputError("Expected a WAISOD CSV and a known price field.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Close" if basis == "close" else "Adj Close"])
    field = None
    for row in reader:
        if None in row or None in row.values():
            raise InputError("Invalid hub row width.")
        info = json.loads(row["metadata"])
        if not isinstance(info, dict):
            raise InputError("Invalid hub metadata.")
        selected = info.get("field")
        allowed = ("close",) if basis == "close" else ("closeAdj", "closeDivAdj")
        if (row["source"] != "waisod-prices" or row["series"] != name
                or info.get("ticker") != name or selected not in allowed
                or info.get("currency") not in (None, "USD")
                or row["unit"] not in ("", "USD")
                or (field is not None and field != selected)
                or float(info[selected]) != float(row["value"])):
            raise InputError("Inconsistent hub symbol, currency, field or value.")
        field = selected
        writer.writerow([row["period"], row["value"]])
    out.seek(0)
    return out, field


def demo():
    """Four years of deterministic, fictional weekday observations."""
    panel = {name: {} for name in ("SYN_A", "SYN_B", "SYN_C", "SYN_REF")}
    day = date(2019, 12, 31)
    n = 0
    while day <= date(2024, 1, 2):
        if day.weekday() < 5:
            for i, series in enumerate(panel.values()):
                # Integer cents, independent cycles, two common drawdowns.
                phase = (n + i * 31) % (130 + 17 * i)
                cycle = min(phase, 130 + 17 * i - phase)
                shock = max(0, 40 - abs(n - 260)) + max(0, 60 - abs(n - 720))
                series[day.isoformat()] = (10000 + (i + 2) * n + 14 * cycle
                                          - (60 - 6 * i) * shock) / 100
            n += 1
        day += timedelta(days=1)
    return panel


def load(args):
    if args.demo:
        if any((args.input, args.assets, args.benchmark, args.source, args.kind,
                args.basis, args.as_of, args.hub, args.factors_dir)):
            raise InputError("Demo cannot be mixed with external inputs.")
        panel = demo()
        return panel, dict(kind="synthetic", source="weekday-demo-v1", basis="synthetic",
                           as_of="2024-01-02", benchmark="SYN_REF",
                           sha256=hashlib.sha256(json.dumps(panel, sort_keys=True).encode()).hexdigest())

    if not all((args.assets, args.benchmark, args.source, args.kind, args.basis, args.as_of)):
        raise InputError("CSV needs --assets --benchmark --source --kind --basis --as-of.")
    names = sorted(args.assets) + [args.benchmark]
    if (not 2 <= len(names) <= 33 or len(set(names)) != len(names)
            or not all(SYMBOL.fullmatch(k) for k in names)):
        raise InputError("Use 1–32 unique USD symbols and a distinct benchmark.")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", args.source):
        raise InputError("Provide a short public dataset identifier.")
    root = local_path(args.input)
    if not root.is_dir():
        raise InputError("Missing local input directory.")
    panel, hashes, fields = {}, {}, set()
    for name in names:
        raw = read_csv(root / (name + ".csv"))
        hashes[name] = hashlib.sha256(raw).hexdigest()
        stream = io.StringIO(raw.decode("utf-8-sig"), newline="")
        if args.hub:
            stream, field = hub_stream(stream, name, args.basis)
            fields.add(field)
        try:
            panel[name] = daily_prices(stream, args.basis != "adjusted")
        except (ValueError, csv.Error) as exc:
            raise InputError("Check CSV headers, unique ISO dates and positive finite prices.") from exc
        if not panel[name] or len(panel[name]) > MAX_ROWS:
            raise InputError("Missing observations or too many rows.")
    if len(fields) > 1:
        raise InputError("Cannot mix hub adjustment fields.")
    return panel, dict(kind=args.kind, source=args.source, basis=args.basis,
                       as_of=args.as_of, benchmark=args.benchmark, sha256=hashes,
                       hub_field=next(iter(fields), None))


def calendar(panel, meta):
    dates = sorted(panel[meta["benchmark"]])
    if any(series.keys() != panel[meta["benchmark"]].keys() for series in panel.values()):
        raise InputError("Asset and benchmark dates must match exactly. No filling or dropping.")
    as_of = date.fromisoformat(meta["as_of"])
    days = [date.fromisoformat(d) for d in dates]
    if as_of.isoformat() != meta["as_of"] or not days or days[-1] > as_of:
        raise InputError("Invalid as-of date or future observation.")
    if any(d.weekday() > 4 or d.year < 1900 for d in days):
        raise InputError("Expected weekday dates from 1900.")
    ends = month_ends(dates)
    if (len(ends) < 3 or any(ordinal(b[:7]) - ordinal(a[:7]) != 1
                             for a, b in zip(ends, ends[1:]))):
        raise InputError("Need contiguous months plus a trailing partial month.")
    if any((b - a).days > 7 for a, b in zip(days, days[1:])):
        raise InputError("Daily series has a gap longer than seven days.")
    age = (as_of - days[-1]).days
    meta.update(first=dates[0], last=dates[-1], observations=len(days),
                excluded_month=ends[-1][:7], lag_days=age, stale=age > 7)
    # Only the presence of a subsequent month confirms the preceding endpoint.
    indices = {d: i for i, d in enumerate(dates)}
    return [dates[indices[a]:indices[b] + 1] for a, b in zip(ends, ends[1:-1])]
