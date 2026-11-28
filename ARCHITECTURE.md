# 1-Page Architecture: Covered-Call & High-Yield ETF NAV Erosion Simulator

## 1. Product Goal & Monetization Funnel (Week 1 MVP → Week 2 Upsell)
- **Target Audience:** English-speaking high-yield / covered-call ETF investors (`MSTY`, `TSLY`, `CONY`, `ULTY`, `JEPI`, `JEPQ`, `SCHD`, `SPYI`, `QDTE` 등).
- **Core Psychological Hook (Loss Aversion):** *"Is your 80% yield actually making you money, or silently paying you back your own principal?"*
- **Funnel Flow:**
  1. **Acquisition (Engine A + Community):** Reddit (`r/YieldMaxETFs`, `r/dividends`, `r/JEPI`) launch with built-in **Share Result Card (PNG export)** + 70+ static 1:1 SEO comparison pages (`/compare/msty-vs-mstr/`, `/compare/jepi-vs-jepq/`).
  2. **Free Interactive Value (No Login / Single Ticker or 1:1):**
     - **Historical Backtest:** Initial investment, start date, DRIP ON/OFF, Tax preset (Roth 0% / Qualified 15% / Ordinary 24% / Custom) + optional ROC% deferral slider → outputs **Ending Share Value (NAV Erosion)**, **Cumulative Net Dividends**, **True Total Return vs. Underlying Benchmark**, and **Principal Recovery % (House Money progress)**.
     - **Forward House Money Projection:** Interactive sliders for assumed annual distribution yield and assumed annual NAV decay rate → projects exact months to 100% House Money.
  3. **Week 1 Demand Validation (3-B):** Bottom CTA card capturing emails for **"Auto-Sync Multi-Ticker House Money Google Sheet Tracker — Early Bird $9 (Regular $19)"** via zero-cost Apps Script webhook / Formspree.
  4. **Week 2+ Revenue Stack:** Full $19 Google Sheet (Apps Script pulls directly from our Cloudflare Pages `market_data.json` so buyers never break `GOOGLEFINANCE`) + English Financial AdSense + TradingView Affiliate.

## 2. Zero-Cost Technical Architecture ($0/mo Server Cost)
```text
[GitHub Actions (Weekly Cron: Sat 06:00 UTC)]
       │
       ├── 1. scripts/fetch_data.py      (yfinance → split-adjusted Close + Dividends JSON, retry + fallback)
       ├── 2. scripts/verify_accuracy.py (Split/Reverse-Split & Adj-Close DRIP cross-check; halts on error)
       ├── 3. scripts/build_site.py      (Zero-framework Python SSG → index.html + 70+ /compare/*.html + sitemap.xml)
       └── 4. Git commit / deploy ──▶ [Cloudflare Pages (Global CDN, Free Unlimited Bandwidth)]
                                              │
                                              ├── Static WebApp (HTML/CSS/Vanilla JS + Canvas PNG Card)
                                              ├── /data/market_data.json (~30KB summary index + Sheet API)
                                              └── /data/tickers/{TICKER}.json (~10-25KB daily close + div events)
```

## 3. Financial Math & Data Integrity Contract (Anti-Hallucination Rules)
1. **Strict Separation of Price vs. Dividends:**
   - Fetch via `yfinance.Ticker(sym).history(period="max", auto_adjust=False, actions=True)`.
   - `Close` = **Split-adjusted, NOT dividend-adjusted** → pure NAV price series.
   - `Dividends` = **Split-adjusted cash distribution per share** on exact ex-dividend date.
   - `Adj Close` = Used **ONLY** as an independent cross-validation oracle in `verify_accuracy.py` (never displayed as NAV!).
2. **Exact Backtest Engine (Client-side JS, deterministic):**
   - Initial shares: $S_0 = \frac{I_0}{P_{t_0}}$ (fractional shares allowed).
   - On each ex-dividend date $t$ with cash distribution $D_t$:
     - Gross cash: $G_t = S_{t-1} \cdot D_t$.
     - **ROC Tax Deferral Rule (2-A):** ROC portion $G_t \cdot r_{\text{ROC}}$ reduces remaining cost basis $B$ tax-free until $B = 0$ (House Money); once $B = 0$, excess ROC is taxed at selected tax rate (LTCG/custom). Non-ROC portion $G_t \cdot (1 - r_{\text{ROC}})$ is taxed immediately at selected tax rate $\tau$.
     - **If DRIP ON:** $S_t = S_{t-1} + \frac{\text{NetDiv}_t}{P_t}$ (reinvested at ex-div date close).
     - **If DRIP OFF:** Cash accumulates in `cumNetDiv`, shares remain $S_0$.
   - **House Money % (No-DRIP / Cash-out Basis):** $\frac{\text{cumNetDiv}}{I_0} \times 100\%$.
3. **Automated Quality Gate (`verify_accuracy.py`):**
   - Verifies known split events (`TSLY` 1-for-2 reverse split 2024-02-26, `SCHD` 3-for-1 split 2024-10-10) show zero artificial price jumps (>40% single-day jump check around split date).
   - Re-simulates 0%-tax DRIP from our separated `Close + Dividends` and asserts Total Return matches Yahoo's `Adj Close` return within tolerance; aborts deploy and preserves last known good JSON on failure.

## 4. Disclaimers & Compliance Guardrails
- Clear non-advice footer & ROC tooltip: *"For educational and simulation purposes only. Not tax, legal, or investment advice. ROC percentages are issuer estimates and final tax character is determined by year-end Form 1099-DIV."*
- Zero stock-picking recommendations, zero guaranteed yield claims, 100% neutral data-driven tool.
