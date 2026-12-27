#!/usr/bin/env python3
"""Fetch real market & fundamental data for Finance Classics 20 Workbench.

Designed to run daily via GitHub Actions and write data/market_data.json
so GitHub Pages serves live, zero-CORS financial data.
"""

from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import requests
import yfinance as yf

KST = timezone(timedelta(hours=9))
TICKERS = [
    {"key": "005930", "yf": "005930.KS", "name": "삼성전자 (KRX)", "currency": "KRW"},
    {"key": "AAPL", "yf": "AAPL", "name": "Apple Inc (NASDAQ)", "currency": "USD"},
    {"key": "MSFT", "yf": "MSFT", "name": "Microsoft Corp (NASDAQ)", "currency": "USD"},
    {"key": "VOO", "yf": "VOO", "name": "Vanguard S&P 500 ETF", "currency": "USD"},
]


def safe_round(val, ndigits=2):
    if val is None:
        return None
    try:
        return round(float(val), ndigits)
    except (TypeError, ValueError):
        return None


def fetch_usd_krw():
    try:
        r = requests.get("https://api.frankfurter.app/latest?from=USD&to=KRW", timeout=15)
        r.raise_for_status()
        data = r.json()
        return safe_round(data["rates"]["KRW"], 2), data.get("date")
    except Exception:
        fx = yf.Ticker("KRW=X").info
        return safe_round(fx.get("regularMarketPrice") or fx.get("previousClose"), 2), datetime.now(KST).strftime("%Y-%m-%d")


def fetch_ticker(spec):
    t = yf.Ticker(spec["yf"])
    info = t.info or {}
    price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
    prev = info.get("previousClose") or price
    change_pct = ((price - prev) / prev * 100.0) if (price and prev) else 0.0

    ocf_raw = info.get("operatingCashflow")
    ni_raw = info.get("netIncomeToCommon")
    scale = 1e8 if spec["currency"] == "KRW" else 1e6  # 억원(KRW) / 백만달러(USD)

    return {
        "symbol": spec["key"],
        "name": spec["name"],
        "currency": spec["currency"],
        "price": safe_round(price, 2),
        "changePct": safe_round(change_pct, 2),
        "eps": safe_round(info.get("trailingEps"), 2),
        "bps": safe_round(info.get("bookValue"), 2),
        "per": safe_round(info.get("trailingPE"), 2),
        "growth": safe_round((info.get("earningsGrowth") or 0) * 100, 1) if info.get("earningsGrowth") is not None else None,
        "roe": safe_round((info.get("returnOnEquity") or 0) * 100, 1) if info.get("returnOnEquity") is not None else None,
        "debt": safe_round(info.get("debtToEquity"), 1),
        "ocf": safe_round(ocf_raw / scale, 1) if ocf_raw is not None else None,
        "ni": safe_round(ni_raw / scale, 1) if ni_raw is not None else None,
        "high52w": safe_round(info.get("fiftyTwoWeekHigh"), 2),
        "low52w": safe_round(info.get("fiftyTwoWeekLow"), 2),
    }


def main():
    usd_krw, fx_date = fetch_usd_krw()
    quotes = {}
    for spec in TICKERS:
        try:
            quotes[spec["key"]] = fetch_ticker(spec)
        except Exception as exc:
            print(f"[WARN] Failed to fetch {spec['yf']}: {exc}")

    now_kst = datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")
    payload = {
        "updatedAt": f"GitHub Actions 자동 갱신 ({now_kst})",
        "usdKrw": usd_krw,
        "fxDate": fx_date,
        "quotes": quotes,
    }
    out_path = Path("data/market_data.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Updated {out_path} with {len(quotes)} quotes at {now_kst}")


if __name__ == "__main__":
    main()
