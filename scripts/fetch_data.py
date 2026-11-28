#!/usr/bin/env python3
"""
Fetch split-adjusted Close prices and split-adjusted Dividends for high-yield /
covered-call ETFs and underlying benchmarks using yfinance.

Key Data Integrity Guarantee:
- Uses auto_adjust=False, actions=True.
- Close: split-adjusted ONLY (NOT dividend-adjusted) -> pure NAV series.
- Dividends: split-adjusted cash distribution per share on exact ex-dividend date.
- Adj Close: stored ONLY as start/end oracle checkpoints for verify_accuracy.py.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import certifi
import pandas as pd
import yfinance as yf

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config" / "tickers.json"
DATA_DIR = ROOT_DIR / "data"
TICKERS_DIR = DATA_DIR / "tickers"
MARKET_DATA_PATH = DATA_DIR / "market_data.json"

# Cap history length for decades-old benchmarks (SPY/MSFT/AAPL) to keep JSON light
# while preserving full history for all covered-call / high-yield ETFs.
MIN_HISTORY_START = "2011-01-01"


def build_yf_session() -> Any:
    """
    Create a curl_cffi Session that works on Windows machines with non-ASCII
    usernames (where libcurl cannot open certifi's cacert.pem path).
    On Linux/macOS or ASCII Windows paths, returns None to use yfinance default.
    """
    ca_path = certifi.where()
    if os.name == "nt" and not ca_path.isascii():
        from curl_cffi import requests as c_req
        from curl_cffi.const import CurlOpt

        # CURLSSLOPT_NATIVE_CA = 16 -> uses Windows native root certificate store
        return c_req.Session(
            impersonate="chrome",
            curl_options={CurlOpt.SSL_OPTIONS: 16, CurlOpt.CAINFO: ""},
        )
    return None


def simulate_window(
    dates: list[str],
    closes: list[float],
    div_map: dict[str, float],
    start_idx: int,
) -> dict[str, float]:
    """
    Deterministic 0%-tax simulation from start_idx to latest date.
    Returns NAV change %, Total Return % (DRIP ON & OFF), and House Money %.
    """
    p0 = closes[start_idx]
    p_end = closes[-1]
    initial_capital = 10000.0

    # No-DRIP (Cash-out)
    shares_nodrip = initial_capital / p0
    cum_div_nodrip = 0.0

    # DRIP (Reinvest at ex-div date close)
    shares_drip = initial_capital / p0
    # Yahoo-equivalent backward-compatible multiplicative factor (for oracle cross-check)
    yahoo_factor = 1.0

    for i in range(start_idx, len(dates)):
        d = dates[i]
        p = closes[i]
        div = div_map.get(d, 0.0)
        if div > 0.0 and i > start_idx:
            cum_div_nodrip += shares_nodrip * div
            if p > 0.0:
                shares_drip += (shares_drip * div) / p
            prev_p = closes[i - 1]
            if prev_p > div and prev_p > 0.0:
                yahoo_factor *= prev_p / (prev_p - div)

    end_val_nodrip = shares_nodrip * p_end + cum_div_nodrip
    end_val_drip = shares_drip * p_end

    nav_change_pct = ((p_end / p0) - 1.0) * 100.0
    tr_nodrip_pct = ((end_val_nodrip / initial_capital) - 1.0) * 100.0
    tr_drip_pct = ((end_val_drip / initial_capital) - 1.0) * 100.0
    house_money_pct = (cum_div_nodrip / initial_capital) * 100.0

    return {
        "nav_change_pct": round(nav_change_pct, 2),
        "total_return_nodrip_pct": round(tr_nodrip_pct, 2),
        "total_return_drip_pct": round(tr_drip_pct, 2),
        "house_money_pct": round(house_money_pct, 2),
        "yahoo_formula_tr_pct": round((((p_end / p0) * yahoo_factor) - 1.0) * 100.0, 2),
    }


def fetch_single_ticker(
    meta: dict[str, Any],
    session: Any,
    max_retries: int = 3,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Fetch history for one ticker and return (ticker_payload, summary_entry).
    """
    symbol = meta["symbol"]
    last_err: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            ticker = yf.Ticker(symbol, session=session) if session else yf.Ticker(symbol)
            df = ticker.history(period="max", auto_adjust=False, actions=True)
            if df is None or df.empty:
                raise ValueError(f"Empty history dataframe for {symbol}")

            # Normalize index to naive YYYY-MM-DD strings
            df = df.copy()
            df.index = pd.to_datetime(df.index).tz_localize(None)
            df = df[df.index >= pd.Timestamp(MIN_HISTORY_START)]
            df = df.dropna(subset=["Close"])
            df = df[df["Close"] > 0]
            df = df[~df.index.duplicated(keep="last")].sort_index()

            if len(df) < 5:
                raise ValueError(f"Insufficient valid rows ({len(df)}) for {symbol}")

            dates: list[str] = [ts.strftime("%Y-%m-%d") for ts in df.index]
            closes: list[float] = [round(float(x), 4) for x in df["Close"].tolist()]
            adj_closes: list[float] = [round(float(x), 6) for x in df["Adj Close"].tolist()]

            dividends: list[dict[str, Any]] = []
            div_map: dict[str, float] = {}
            for ts, val in df["Dividends"].items():
                if pd.notna(val) and float(val) > 0:
                    d_str = ts.strftime("%Y-%m-%d")
                    amt = round(float(val), 6)
                    dividends.append({"d": d_str, "a": amt})
                    div_map[d_str] = amt

            splits: list[dict[str, Any]] = []
            for ts, val in df["Stock Splits"].items():
                if pd.notna(val) and float(val) != 0.0:
                    splits.append({"d": ts.strftime("%Y-%m-%d"), "r": round(float(val), 6)})

            latest_date = dates[-1]
            latest_price = closes[-1]
            inception_date = dates[0]

            # Trailing 12-month (365 calendar days) dividends
            latest_dt = datetime.strptime(latest_date, "%Y-%m-%d")
            cutoff_1y_str = (latest_dt - timedelta(days=365)).strftime("%Y-%m-%d")
            ttm_divs = round(sum(item["a"] for item in dividends if item["d"] > cutoff_1y_str), 4)
            ttm_yield_pct = round((ttm_divs / latest_price) * 100.0, 2) if latest_price > 0 else 0.0

            # Full-window (inception or MIN_HISTORY_START) stats
            inc_stats = simulate_window(dates, closes, div_map, 0)
            adj_inc_tr_pct = (
                round(((adj_closes[-1] / adj_closes[0]) - 1.0) * 100.0, 2)
                if adj_closes[0] > 0
                else 0.0
            )

            # 1-Year stats (if ticker has >= 1 year of history)
            idx_1y = next((i for i, d in enumerate(dates) if d >= cutoff_1y_str), None)
            has_1y = idx_1y is not None and dates[0] <= cutoff_1y_str
            if has_1y and idx_1y is not None:
                stats_1y = simulate_window(dates, closes, div_map, idx_1y)
                adj_1y_tr_pct = (
                    round(((adj_closes[-1] / adj_closes[idx_1y]) - 1.0) * 100.0, 2)
                    if adj_closes[idx_1y] > 0
                    else 0.0
                )
            else:
                stats_1y = None
                adj_1y_tr_pct = None

            # Baseline months to House Money (simple yield basis, ignoring decay)
            est_months_hm = (
                round((100.0 / ttm_yield_pct) * 12.0, 1) if ttm_yield_pct > 0 else None
            )

            ticker_payload = {
                "symbol": symbol,
                "name": meta["name"],
                "category": meta["category"],
                "underlying": meta["underlying"],
                "payout_freq": meta["payout_freq"],
                "default_tax": meta["default_tax"],
                "est_roc_pct": meta["est_roc_pct"],
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "inception_date": inception_date,
                "latest_date": latest_date,
                "latest_price": latest_price,
                "ttm_dividends": ttm_divs,
                "ttm_yield_pct": ttm_yield_pct,
                "dates": dates,
                "close": closes,
                "dividends": dividends,
                "splits": splits,
                "oracle": {
                    "adj_close_first": adj_closes[0],
                    "adj_close_last": adj_closes[-1],
                    "adj_tr_inception_pct": adj_inc_tr_pct,
                    "adj_tr_1y_pct": adj_1y_tr_pct,
                    "idx_1y": idx_1y if has_1y else None,
                    "adj_close_1y": adj_closes[idx_1y] if (has_1y and idx_1y is not None) else None,
                },
            }

            summary_entry = {
                "symbol": symbol,
                "name": meta["name"],
                "category": meta["category"],
                "underlying": meta["underlying"],
                "payout_freq": meta["payout_freq"],
                "default_tax": meta["default_tax"],
                "est_roc_pct": meta["est_roc_pct"],
                "inception_date": inception_date,
                "latest_date": latest_date,
                "latest_price": latest_price,
                "ttm_dividends": ttm_divs,
                "ttm_yield_pct": ttm_yield_pct,
                "nav_change_1y_pct": stats_1y["nav_change_pct"] if stats_1y else None,
                "total_return_1y_drip_pct": stats_1y["total_return_drip_pct"] if stats_1y else None,
                "total_return_1y_nodrip_pct": stats_1y["total_return_nodrip_pct"] if stats_1y else None,
                "nav_change_inception_pct": inc_stats["nav_change_pct"],
                "total_return_inception_drip_pct": inc_stats["total_return_drip_pct"],
                "total_return_inception_nodrip_pct": inc_stats["total_return_nodrip_pct"],
                "house_money_inception_pct": inc_stats["house_money_pct"],
                "est_months_house_money": est_months_hm,
                "dividend_events_count": len(dividends),
                "split_count": len(splits),
                "splits": splits,
            }
            return ticker_payload, summary_entry

        except Exception as exc:
            last_err = exc
            wait_sec = 2.0 * attempt
            print(f"  [retry {attempt}/{max_retries}] {symbol} failed: {exc} (wait {wait_sec:.0f}s)")
            time.sleep(wait_sec)

    raise RuntimeError(f"Failed to fetch {symbol} after {max_retries} attempts: {last_err}")


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
    tmp_path.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch ETF NAV and dividend history via yfinance.")
    parser.add_argument(
        "--tickers",
        type=str,
        default="",
        help="Optional comma-separated subset of tickers (e.g. TSLY,MSTY,SCHD)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.35,
        help="Polite delay in seconds between ticker requests (default: 0.35)",
    )
    args = parser.parse_args()

    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    tickers_meta = cfg["tickers"]
    if args.tickers:
        wanted = {s.strip().upper() for s in args.tickers.split(",") if s.strip()}
        tickers_meta = [m for m in tickers_meta if m["symbol"].upper() in wanted]
        if not tickers_meta:
            print(f"No matching tickers found for --tickers={args.tickers}")
            return 1

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TICKERS_DIR.mkdir(parents=True, exist_ok=True)

    # Load previous market_data.json if exists (for fallback on transient failure)
    prev_summary_map: dict[str, dict[str, Any]] = {}
    if MARKET_DATA_PATH.exists():
        try:
            prev_data = json.loads(MARKET_DATA_PATH.read_text(encoding="utf-8"))
            for row in prev_data.get("tickers", []):
                prev_summary_map[row["symbol"]] = row
        except Exception:
            pass

    session = build_yf_session()
    summaries: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []

    print(f"Fetching {len(tickers_meta)} tickers (auto_adjust=False, split-adjusted Close + Dividends)...")
    for idx, meta in enumerate(tickers_meta, start=1):
        sym = meta["symbol"]
        try:
            payload, summary = fetch_single_ticker(meta, session=session)
            atomic_write_json(TICKERS_DIR / f"{sym}.json", payload)
            summaries.append(summary)
            print(
                f"[{idx:02d}/{len(tickers_meta):02d}] {sym:5s} | "
                f"Price: ${summary['latest_price']:8.2f} | "
                f"TTM Yield: {summary['ttm_yield_pct']:6.2f}% | "
                f"Inc NAV: {summary['nav_change_inception_pct']:+7.2f}% | "
                f"Inc DRIP TR: {summary['total_return_inception_drip_pct']:+7.2f}% | "
                f"HM: {summary['house_money_inception_pct']:6.1f}% | "
                f"Splits: {summary['split_count']}"
            )
        except Exception as exc:
            print(f"[{idx:02d}/{len(tickers_meta):02d}] {sym:5s} | ERROR: {exc}")
            failed.append({"symbol": sym, "error": str(exc)})
            # Fallback to previous summary if available
            if sym in prev_summary_map:
                fallback = dict(prev_summary_map[sym])
                fallback["stale_fallback"] = True
                summaries.append(fallback)
                print(f"  -> Preserved cached data for {sym}")

        if idx < len(tickers_meta) and args.delay > 0:
            time.sleep(args.delay)

    # If partial --tickers run, merge into existing market_data.json
    if args.tickers and prev_summary_map:
        merged = dict(prev_summary_map)
        for s in summaries:
            merged[s["symbol"]] = s
        order = [m["symbol"] for m in cfg["tickers"]]
        summaries = [merged[sym] for sym in order if sym in merged]

    market_index = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ticker_count": len(summaries),
        "failed_count": len(failed),
        "failed_tickers": failed,
        "tickers": summaries,
    }
    atomic_write_json(MARKET_DATA_PATH, market_index)

    print(
        f"\nDone. Saved {len(summaries)} tickers to {MARKET_DATA_PATH} "
        f"(failed: {len(failed)})."
    )
    # Fail job if more than 10% of requested tickers failed
    if len(failed) > max(1, math.floor(len(tickers_meta) * 0.1)):
        print("CRITICAL: Too many tickers failed to fetch.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
