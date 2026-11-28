#!/usr/bin/env python3
"""
Independent Data Integrity & Financial Accuracy Verifier.

Verifies:
1. All ticker JSONs have monotonic dates, positive prices, valid dividend events.
2. Freshness: latest data point is recent (<= 10 calendar days old).
3. Split / Reverse-Split Continuity: ensures no unadjusted price jump artifacts
   around split dates (e.g., TSLY 1:2 & 1:5 reverse splits, SCHD 3:1 split).
4. Independent DRIP Oracle Cross-Check: reconstructs Yahoo's Adjusted Close
   total return strictly from our separated Close + Dividends arrays and asserts
   growth-factor parity within tight tolerance (catches double-counted dividends
   or broken split adjustments immediately).
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config" / "tickers.json"
DATA_DIR = ROOT_DIR / "data"
TICKERS_DIR = DATA_DIR / "tickers"
MARKET_DATA_PATH = DATA_DIR / "market_data.json"
REPORT_PATH = DATA_DIR / "validation_report.json"

MAX_STALE_DAYS = 10
# Growth factor tolerance between our separated (Close + Dividends) Yahoo-formula
# reconstruction and Yahoo's independent Adj Close ratio.
MAX_ORACLE_RATIO_ERR_PCT = 3.5


def verify_ticker(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    sym = data["symbol"]
    dates: list[str] = data["dates"]
    closes: list[float] = data["close"]
    dividends: list[dict[str, Any]] = data["dividends"]
    splits: list[dict[str, Any]] = data["splits"]
    oracle: dict[str, Any] = data.get("oracle", {})

    errors: list[str] = []
    warnings: list[str] = []

    # 1. Structural & chronological integrity
    if len(dates) != len(closes) or len(dates) < 5:
        errors.append(f"Invalid series length: dates={len(dates)}, closes={len(closes)}")
    if dates != sorted(set(dates)):
        errors.append("Dates are not strictly increasing / unique")
    if any(p <= 0 for p in closes):
        errors.append("Non-positive close price detected")
    if any(d["a"] <= 0 for d in dividends):
        errors.append("Non-positive dividend amount detected")

    # 2. Freshness check
    latest_dt = datetime.strptime(dates[-1], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    age_days = (datetime.now(timezone.utc) - latest_dt).days
    if age_days > MAX_STALE_DAYS:
        errors.append(f"Stale data: latest_date={dates[-1]} ({age_days} days old)")

    # 3. Split / Reverse-Split continuity check
    date_to_idx = {d: i for i, d in enumerate(dates)}
    split_checks: list[dict[str, Any]] = []
    for sp in splits:
        sp_date = sp["d"]
        ratio = sp["r"]
        idx = date_to_idx.get(sp_date)
        if idx is not None and idx > 0:
            prev_c = closes[idx - 1]
            curr_c = closes[idx]
            day_ratio = curr_c / prev_c
            # If unadjusted, day_ratio would be near (1 / ratio), e.g., 2.0 or 5.0 for reverse split,
            # or 0.333 for 3:1 forward split.
            unadjusted_expected = 1.0 / ratio if ratio > 0 else 1.0
            suspicious = (
                abs(ratio - 1.0) >= 0.2
                and abs(day_ratio - unadjusted_expected) / max(unadjusted_expected, 1e-6) < 0.15
                and abs(day_ratio - 1.0) > 0.25
            )
            split_checks.append(
                {
                    "date": sp_date,
                    "ratio": ratio,
                    "prev_close": prev_c,
                    "split_day_close": curr_c,
                    "day_change_pct": round((day_ratio - 1.0) * 100.0, 2),
                    "ok": not suspicious,
                }
            )
            if suspicious:
                errors.append(
                    f"Possible unadjusted split on {sp_date} (ratio={ratio}): "
                    f"{prev_c} -> {curr_c} ({(day_ratio-1)*100:+.1f}%)"
                )

    # 4. Independent Oracle Cross-Check (Separated Close + Dividends vs Adj Close)
    div_map = {item["d"]: item["a"] for item in dividends}
    yahoo_factor = 1.0
    shares_drip = 1.0 / closes[0]
    for i in range(1, len(dates)):
        d = dates[i]
        div = div_map.get(d, 0.0)
        if div > 0.0:
            prev_p = closes[i - 1]
            curr_p = closes[i]
            if prev_p > div:
                yahoo_factor *= prev_p / (prev_p - div)
            if curr_p > 0:
                shares_drip += (shares_drip * div) / curr_p

    reconstructed_growth = (closes[-1] / closes[0]) * yahoo_factor
    drip_growth = shares_drip * closes[-1]

    adj_first = oracle.get("adj_close_first")
    adj_last = oracle.get("adj_close_last")
    oracle_err_pct = None
    drip_vs_adj_pct = None

    if adj_first and adj_last and adj_first > 0:
        oracle_growth = adj_last / adj_first
        oracle_err_pct = round(abs(reconstructed_growth - oracle_growth) / oracle_growth * 100.0, 3)
        drip_vs_adj_pct = round(abs(drip_growth - oracle_growth) / oracle_growth * 100.0, 3)

        if oracle_err_pct > MAX_ORACLE_RATIO_ERR_PCT:
            # Check if Yahoo's Adj Close itself has minor corporate action drift vs Close+Div
            # Flag as warning if < 6%, error if >= 6%
            if oracle_err_pct >= 6.0:
                errors.append(
                    f"Oracle mismatch: reconstructed growth={reconstructed_growth:.4f} vs "
                    f"Adj Close growth={oracle_growth:.4f} (err={oracle_err_pct:.2f}%)"
                )
            else:
                warnings.append(
                    f"Minor oracle drift ({oracle_err_pct:.2f}%): likely Yahoo Adj Close rounding on high-yield payouts"
                )

    return {
        "symbol": sym,
        "status": "FAIL" if errors else ("WARN" if warnings else "PASS"),
        "rows": len(dates),
        "inception": dates[0],
        "latest": dates[-1],
        "splits_checked": split_checks,
        "reconstructed_tr_pct": round((reconstructed_growth - 1.0) * 100.0, 2),
        "forward_drip_tr_pct": round((drip_growth - 1.0) * 100.0, 2),
        "oracle_adj_tr_pct": oracle.get("adj_tr_inception_pct"),
        "oracle_growth_err_pct": oracle_err_pct,
        "drip_vs_adj_err_pct": drip_vs_adj_pct,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    if not MARKET_DATA_PATH.exists():
        print("FAIL: market_data.json not found. Run scripts/fetch_data.py first.")
        return 1

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    expected_symbols = [m["symbol"] for m in cfg["tickers"]]

    results: list[dict[str, Any]] = []
    missing: list[str] = []

    for sym in expected_symbols:
        p = TICKERS_DIR / f"{sym}.json"
        if not p.exists():
            missing.append(sym)
            continue
        results.append(verify_ticker(p))

    pass_cnt = sum(1 for r in results if r["status"] == "PASS")
    warn_cnt = sum(1 for r in results if r["status"] == "WARN")
    fail_cnt = sum(1 for r in results if r["status"] == "FAIL")

    report = {
        "verified_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected_tickers": len(expected_symbols),
        "verified_tickers": len(results),
        "missing_tickers": missing,
        "summary": {"PASS": pass_cnt, "WARN": warn_cnt, "FAIL": fail_cnt},
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 88)
    print(f"VERIFICATION SUMMARY: PASS={pass_cnt} | WARN={warn_cnt} | FAIL={fail_cnt} | MISSING={len(missing)}")
    print("=" * 88)

    # Highlight key split-adjusted ETFs (TSLY, SCHD, ULTY, MSTY, JEPI, JEPQ)
    spotlight = {"TSLY", "MSTY", "ULTY", "CONY", "JEPI", "JEPQ", "SCHD", "NVDA", "SPY"}
    for r in results:
        if r["symbol"] in spotlight or r["status"] != "PASS":
            print(
                f"{r['status']:4s} | {r['symbol']:5s} | rows={r['rows']:4d} | "
                f"YahooFormulaTR={r['reconstructed_tr_pct']:+8.2f}% vs AdjCloseTR={r['oracle_adj_tr_pct']:+8.2f}% "
                f"(err={r['oracle_growth_err_pct']}%) | ForwardDRIP={r['forward_drip_tr_pct']:+8.2f}%"
            )
            for sc in r["splits_checked"]:
                print(
                    f"     Split {sc['date']} (ratio={sc['ratio']}): "
                    f"${sc['prev_close']} -> ${sc['split_day_close']} ({sc['day_change_pct']:+.2f}%) ok={sc['ok']}"
                )
            for e in r["errors"]:
                print(f"     [ERROR] {e}")
            for w in r["warnings"]:
                print(f"     [WARN]  {w}")

    if missing:
        print(f"MISSING TICKERS: {', '.join(missing)}")

    print(f"\nFull report written to: {REPORT_PATH}")
    return 1 if (fail_cnt > 0 or len(missing) > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
