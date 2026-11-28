#!/usr/bin/env python3
"""
Zero-Framework Python Static Site Generator for NAVTruth (NAVTruth.com).

Generates:
- dist/index.html                 (Main interactive NAV Erosion & House Money Simulator)
- dist/compare/index.html         (Searchable directory of all 1:1 ETF comparisons)
- dist/compare/{a}-vs-{b}/index.html (SEO-optimized 1:1 comparison pages with JSON-LD)
- dist/assets/*                   (styles.css, engine.js, app.js, compare.js)
- dist/data/*                     (market_data.json + tickers/*.json)
- dist/sitemap.xml, robots.txt, _headers
"""

from __future__ import annotations

import html
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
SRC_DIR = ROOT_DIR / "src"
DIST_DIR = ROOT_DIR / "dist"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fmt_pct(v: float | None, plus: bool = True) -> str:
    if v is None:
        return "N/A"
    sign = "+" if (v > 0 and plus) else ""
    return f"{sign}{v:.1f}%"


def fmt_usd(v: float | None, decimals: int = 0) -> str:
    if v is None:
        return "N/A"
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.{decimals}f}"


def compute_overlap_stats(
    data_a: dict[str, Any],
    data_b: dict[str, Any],
    investment: float = 10000.0,
) -> dict[str, Any]:
    """
    Deterministic split-adjusted Close + Dividends simulation on the exact overlapping
    date window between Ticker A and Ticker B (0% tax baseline for crawlable SEO facts).
    """
    overlap_start = max(data_a["inception_date"], data_b["inception_date"])

    def sim(tdata: dict[str, Any]) -> dict[str, Any]:
        dates = tdata["dates"]
        closes = tdata["close"]
        div_map = {d["d"]: d["a"] for d in tdata.get("dividends", [])}
        idx = next((i for i, d in enumerate(dates) if d >= overlap_start), 0)
        p0 = closes[idx]
        p_end = closes[-1]

        shares_cash = investment / p0
        cum_div = 0.0
        shares_drip = investment / p0
        hm_date = None
        has_divs = False

        for i in range(idx + 1, len(dates)):
            d = dates[i]
            p = closes[i]
            div = div_map.get(d, 0.0)
            if div > 0:
                has_divs = True
                cum_div += shares_cash * div
                if hm_date is None and cum_div >= investment:
                    hm_date = d
                if p > 0:
                    shares_drip += (shares_drip * div) / p

        cash_final = shares_cash * p_end + cum_div
        drip_final = shares_drip * p_end
        return {
            "start_date": dates[idx],
            "end_date": dates[-1],
            "start_price": p0,
            "end_price": p_end,
            "nav_pct": ((p_end / p0) - 1.0) * 100.0,
            "cash_final": cash_final,
            "cash_pct": ((cash_final / investment) - 1.0) * 100.0,
            "drip_final": drip_final,
            "drip_pct": ((drip_final / investment) - 1.0) * 100.0,
            "cum_div": cum_div,
            "hm_pct": (cum_div / investment) * 100.0,
            "hm_date": hm_date,
            "has_divs": has_divs,
            "splits_in_window": [
                s for s in tdata.get("splits", []) if dates[idx] <= s["d"] <= dates[-1]
            ],
        }

    return {"overlap_start": overlap_start, "a": sim(data_a), "b": sim(data_b)}


def render_header(brand_name: str, active: str, pair_count: int) -> str:
    sim_cls = "active" if active == "sim" else ""
    cmp_cls = "active" if active == "compare" else ""
    return f"""<header class="site-header">
  <div class="container nav-inner">
    <a class="brand" href="/">
      <span class="brand-mark">N</span>
      <span>{html.escape(brand_name)}</span>
      <span class="brand-tag">FREE TOOL</span>
    </a>
    <nav class="nav-links" aria-label="Primary">
      <a href="/" class="{sim_cls}">NAV Simulator</a>
      <a href="/compare/" class="{cmp_cls}">Compare ETFs ({pair_count})</a>
      <a href="#waitlist" class="nav-cta">Early Bird Sheet ($9)</a>
    </nav>
  </div>
</header>"""


def render_waitlist_section(site_cfg: dict[str, Any]) -> str:
    eb = html.escape(site_cfg.get("early_bird_price", "$9"))
    reg = html.escape(site_cfg.get("regular_price", "$19"))
    return f"""<section id="waitlist" class="section">
  <div class="waitlist-card">
    <div>
      <span class="waitlist-badge">Early Bird {eb} (Regular {reg}) — Waitlist Open</span>
      <h2 class="section-title">Track Your Full High-Yield Portfolio Automatically</h2>
      <p class="section-sub" style="margin-bottom:8px;">
        Built-in <code>GOOGLEFINANCE()</code> breaks on YieldMax payouts and ignores dividends.
        Our Google Sheet connects directly to <strong>NAVTruth's weekly verified JSON feed</strong> via Apps Script — zero broken formulas, zero monthly SaaS fee.
      </p>
      <ul class="waitlist-bullets">
        <li>Multi-ticker &amp; multi-lot tracking (your real cost basis, not generic inception dates)</li>
        <li>Automatic House Money % &amp; remaining payback months per holding</li>
        <li>1-click refresh synced with split-adjusted NAV &amp; dividends</li>
      </ul>
    </div>
    <form id="waitlistForm" class="waitlist-form" novalidate>
      <label class="control-label" style="margin-bottom:0;">
        <span>Get notified when the Google Sheet drops ({eb} Early Bird):</span>
      </label>
      <input type="email" name="email" class="text-input" placeholder="you@example.com" required aria-label="Email address" />
      <select name="holdings" class="select-input" aria-label="Number of income ETFs you hold">
        <option value="1-3">I hold 1–3 high-yield ETFs</option>
        <option value="4-8" selected>I hold 4–8 high-yield ETFs</option>
        <option value="9+">I hold 9+ high-yield ETFs</option>
      </select>
      <button type="submit" class="btn btn-primary">Reserve Early Bird {eb} Access</button>
      <div class="waitlist-msg" role="status" aria-live="polite"></div>
      <div style="font-size:11.5px;color:var(--text-dim);">No spam. One launch email with your {eb} discount link.</div>
    </form>
  </div>
</section>"""


def render_footer(site_cfg: dict[str, Any], generated_at: str) -> str:
    tv_url = html.escape(site_cfg.get("tradingview_affiliate_url", "https://www.tradingview.com/"))
    return f"""<footer class="site-footer">
  <div class="container">
    <div style="display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:10px;">
      <div><strong>{html.escape(site_cfg['brand_name'])}</strong> ({html.escape(site_cfg['domain'])}) — Split-Adjusted High-Yield ETF Reality Check</div>
      <div>Data synced: <span class="mono">{html.escape(generated_at)}</span> • <a href="{tv_url}" target="_blank" rel="noopener noreferrer">Chart on TradingView</a></div>
    </div>
    <div>
      Disclaimer: For educational and simulation purposes only. Not financial, tax, or investment advice.
      Historical distributions and ROC estimates do not guarantee future payouts. Always verify tax character via your broker's year-end Form 1099-DIV.
    </div>
  </div>
</footer>"""


def render_head(
    title: str,
    description: str,
    canonical_url: str,
    site_cfg: dict[str, Any],
    json_ld_blocks: list[dict[str, Any]],
) -> str:
    cfg_json = json.dumps(
        {
            "brandName": site_cfg["brand_name"],
            "domain": site_cfg["domain"],
            "defaultTicker": site_cfg["default_ticker"],
            "waitlistEndpoint": site_cfg.get("waitlist_endpoint", ""),
        },
        ensure_ascii=False,
    )
    ld_scripts = "\n".join(
        f'<script type="application/ld+json">{json.dumps(blk, ensure_ascii=False)}</script>'
        for blk in json_ld_blocks
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}" />
  <link rel="canonical" href="{html.escape(canonical_url)}" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="{html.escape(title)}" />
  <meta property="og:description" content="{html.escape(description)}" />
  <meta property="og:url" content="{html.escape(canonical_url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{html.escape(title)}" />
  <meta name="twitter:description" content="{html.escape(description)}" />
  <link rel="stylesheet" href="/assets/styles.css" />
  <script>window.NAVTRUTH_CONFIG = {cfg_json};</script>
  {ld_scripts}
</head>"""


def build_index_html(
    site_cfg: dict[str, Any],
    market_data: dict[str, Any],
    pairs: list[list[str]],
) -> str:
    pair_count = len(pairs)
    featured_pairs = pairs[:12]
    featured_html = "\n".join(
        f'<a class="pair-link" href="/compare/{a.lower()}-vs-{b.lower()}/">'
        f'<span>{a} vs {b}</span><span class="pair-tag">Compare →</span></a>'
        for a, b in featured_pairs
    )

    schemas = [
        {
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": f"{site_cfg['brand_name']} High-Yield ETF NAV Erosion & House Money Simulator",
            "url": site_cfg["base_url"] + "/",
            "applicationCategory": "FinanceApplication",
            "operatingSystem": "Web",
            "description": "Free split-adjusted covered-call and high-yield ETF backtester comparing DRIP ON vs Take Cash (No-DRIP), NAV erosion, ROC tax deferral, and House Money payback.",
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "Why can Take Cash beat DRIP on high-yield covered-call ETFs like MSTY or CONY?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "When an ETF suffers steep NAV erosion, reinvesting dividends (DRIP) buys additional shares into a declining share price, exposing those payouts to further principal decay. Taking cash preserves received distributions outside the decaying NAV.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "What does House Money % mean?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "House Money % measures cumulative net after-tax cash distributions received relative to your initial principal. Once it reaches 100%, your original capital has been paid back in cash.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "How are reverse splits handled in NAVTruth calculations?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "NAVTruth separates split-adjusted Close prices from split-adjusted ex-dividend cash distributions so reverse splits (such as TSLY, CONY, ULTY, or MSTY) never create artificial price spikes or double-counted dividends.",
                    },
                },
            ],
        },
    ]

    head = render_head(
        title=f"{site_cfg['brand_name']} — High-Yield ETF NAV Erosion & House Money Simulator",
        description="See the truth behind 80%–200% yields. Compare DRIP ON vs. Take Cash, NAV erosion, ROC tax deferral, and House Money payback on MSTY, TSLY, CONY, JEPI, JEPQ & SCHD.",
        canonical_url=site_cfg["base_url"] + "/",
        site_cfg=site_cfg,
        json_ld_blocks=schemas,
    )

    quick_syms = ["MSTY", "TSLY", "CONY", "ULTY", "NVDY", "JEPI", "JEPQ", "SCHD"]
    quick_btns = "\n".join(
        f'<button type="button" class="chip-btn{" active" if s == "MSTY" else ""}" data-symbol="{s}">{s}</button>'
        for s in quick_syms
    )

    return f"""{head}
<body>
{render_header(site_cfg["brand_name"], "sim", pair_count)}

<main class="container">
  <section class="hero">
    <div class="hero-kicker">Split-Adjusted NAV &amp; Dividends • 49 ETFs Verified</div>
    <h1>Are High-Yield ETFs Actually Paying You — Or Paying Back Your Own Principal?</h1>
    <p class="hero-sub">
      Simulate <strong>Take Cash (No-DRIP)</strong> vs. <strong>DRIP ON</strong>, real <strong>NAV Erosion</strong>,
      <strong>ROC tax deferral</strong>, and your exact <strong>House Money</strong> payback timeline.
    </p>
  </section>

  <div id="verdictBanner" class="verdict-banner">
    <span id="verdictBadge" class="verdict-badge">LOADING</span>
    <div id="verdictText" class="verdict-text">Loading verified ETF price and dividend history...</div>
  </div>

  <section class="sim-grid" aria-label="ETF NAV Erosion Simulator">
    <!-- Controls Panel -->
    <aside class="card">
      <h2 class="card-title">Simulation Controls</h2>

      <div class="control-group">
        <label class="control-label" for="tickerSelect"><span>Select ETF / Stock (49)</span></label>
        <select id="tickerSelect" class="select-input"></select>
        <div id="quickTickers" class="chip-row">
          {quick_btns}
        </div>
      </div>

      <div class="control-group">
        <label class="control-label" for="investInput"><span>Initial Investment (USD)</span></label>
        <input id="investInput" type="number" class="text-input mono" value="10000" min="100" step="500" />
        <div id="investChips" class="chip-row">
          <button type="button" class="chip-btn" data-amount="5000">$5k</button>
          <button type="button" class="chip-btn active" data-amount="10000">$10k</button>
          <button type="button" class="chip-btn" data-amount="25000">$25k</button>
          <button type="button" class="chip-btn" data-amount="100000">$100k</button>
        </div>
      </div>

      <div class="control-group">
        <label class="control-label" for="startDateInput"><span>Start Date / Period</span></label>
        <div id="rangeChips" class="chip-row" style="margin-top:0;margin-bottom:7px;">
          <button type="button" class="chip-btn active" data-range="inception">Inception</button>
          <button type="button" class="chip-btn" data-range="2y">2Y</button>
          <button type="button" class="chip-btn" data-range="1y">1Y</button>
          <button type="button" class="chip-btn" data-range="6m">6M</button>
          <button type="button" class="chip-btn" data-range="ytd">YTD</button>
        </div>
        <input id="startDateInput" type="date" class="date-input mono" />
      </div>

      <div class="control-group">
        <label class="control-label">
          <span>Account / Tax Preset</span>
          <span id="taxRateLabel" class="mono c-cyan">24%</span>
        </label>
        <div id="taxPresets" class="preset-grid">
          <button type="button" class="preset-btn" data-preset="roth">Roth IRA (0%)</button>
          <button type="button" class="preset-btn" data-preset="qualified">Qualified (15%)</button>
          <button type="button" class="preset-btn active" data-preset="ordinary">Ordinary (24%)</button>
          <button type="button" class="preset-btn" data-preset="custom">Custom Rate</button>
        </div>
        <div id="taxSliderWrap" style="margin-top:8px;">
          <input id="taxSlider" type="range" class="range-slider" min="0" max="45" step="1" value="24" aria-label="Custom tax rate percentage" />
        </div>
      </div>

      <div class="control-group">
        <div class="control-label">
          <span>Estimated ROC (Tax-Deferred)</span>
          <span style="display:inline-flex;align-items:center;gap:6px;">
            <span id="rocLabel" class="mono pos">50%</span>
            <span id="rocTooltipWrap" class="tooltip-wrap">
              <button id="rocTooltipBtn" type="button" class="tooltip-trigger" aria-label="ROC tax deferral explanation">?</button>
              <span class="tooltip-box">
                <strong>Return of Capital (ROC) Rule:</strong> ROC distributions reduce your cost basis tax-free until basis hits $0 (100% House Money). Subsequent distributions above $0 basis become taxable. Figures are issuer estimates; verify final tax character on Form 1099-DIV.
              </span>
            </span>
          </span>
        </div>
        <input id="rocSlider" type="range" class="range-slider" min="0" max="100" step="5" value="50" aria-label="ROC percentage" />
      </div>

      <div class="control-group">
        <label class="checkbox-row">
          <input id="underlyingToggle" type="checkbox" checked />
          <span id="underlyingToggleLabel">Compare vs. Underlying (Total Return)</span>
        </label>
      </div>
    </aside>

    <!-- Results Column -->
    <div>
      <div class="kpi-grid">
        <div class="kpi-card emerald">
          <div class="kpi-title">Take Cash (No-DRIP)</div>
          <div id="kpiCashVal" class="kpi-value mono">—</div>
          <div id="kpiCashSub" class="kpi-sub">Share Value + Net Cash</div>
        </div>
        <div class="kpi-card cyan">
          <div class="kpi-title">DRIP ON (Reinvested)</div>
          <div id="kpiDripVal" class="kpi-value mono">—</div>
          <div id="kpiDripSub" class="kpi-sub">Compounded Ending Value</div>
        </div>
        <div class="kpi-card crimson">
          <div class="kpi-title">Share Value (NAV)</div>
          <div id="kpiNavVal" class="kpi-value mono">—</div>
          <div id="kpiNavSub" class="kpi-sub">Principal Price Change</div>
        </div>
        <div class="kpi-card amber">
          <div class="kpi-title">House Money %</div>
          <div id="kpiHmVal" class="kpi-value mono">—</div>
          <div id="kpiHmSub" class="kpi-sub">Net Cash / Initial Stake</div>
        </div>
      </div>

      <div class="card hm-card">
        <div class="hm-header">
          <strong style="font-size:14px;">Principal Payback Progress (House Money Gauge)</strong>
          <span id="hmPctBadge" class="pill mono">0.0%</span>
        </div>
        <div class="hm-track">
          <div id="hmFill" class="hm-fill" style="width:0%;"></div>
        </div>
        <div class="hm-meta">
          <span id="hmLeftMeta">Net Cash Received: $0</span>
          <span id="hmRightMeta">Target: 100% Principal Recovered</span>
        </div>
      </div>

      <div class="card chart-card">
        <div class="chart-header">
          <div id="chartTitle" style="font-size:14px;font-weight:700;">Total Return Curve</div>
          <div class="chart-legend">
            <span class="legend-item"><span class="legend-dot" style="background:#10B981;"></span>Take Cash</span>
            <span class="legend-item"><span class="legend-dot" style="background:#38BDF8;"></span>DRIP ON</span>
            <span class="legend-item"><span class="legend-dot" style="background:#F43F5E;"></span>NAV Only</span>
            <span id="legendUnderlying" class="legend-item"><span class="legend-dot" style="background:#F59E0B;"></span><span id="legendUnderlyingName">Underlying</span></span>
          </div>
        </div>
        <div class="chart-canvas-wrap">
          <canvas id="mainChart"></canvas>
          <div id="chartTooltip" class="chart-tooltip"></div>
        </div>
        <div class="action-bar">
          <button id="downloadPngBtn" type="button" class="btn btn-primary">Download Share Card (PNG) for Reddit</button>
          <a id="compareLinkBtn" href="/compare/" class="btn btn-secondary">Open 1:1 Comparison Page</a>
        </div>
      </div>
    </div>
  </section>

  <!-- Forward House Money Predictor -->
  <section class="section">
    <h2 class="section-title">Forward House Money Predictor (Decay-Adjusted)</h2>
    <p class="section-sub">Most investors divide 100% by stated yield and forget NAV erosion shrinks future dollar payouts. Drag the sliders to stress-test payback time.</p>
    <div class="card forward-grid">
      <div>
        <div class="control-group">
          <div class="control-label">
            <span>Assumed Annual Distribution Yield</span>
            <span id="fwdYieldLabel" class="mono pos">60%</span>
          </div>
          <input id="fwdYieldSlider" type="range" class="range-slider" min="5" max="180" step="1" value="60" />
        </div>
        <div class="control-group">
          <div class="control-label">
            <span>Assumed Annual NAV Change (Erosion / Growth)</span>
            <span id="fwdDecayLabel" class="mono neg">-30%/yr</span>
          </div>
          <input id="fwdDecaySlider" type="range" class="range-slider" min="-75" max="25" step="1" value="-30" />
        </div>
        <div id="fwdVerdict" style="font-size:13.5px;color:var(--text-muted);margin-top:10px;"></div>
      </div>
      <div class="forward-metrics">
        <div class="mini-stat">
          <div class="mini-stat-label">Decay-Adjusted House Money</div>
          <div id="fwdMonthsVal" class="mini-stat-val mono">—</div>
        </div>
        <div class="mini-stat">
          <div class="mini-stat-label">Naive Estimate (Ignoring Decay)</div>
          <div id="fwdNaiveVal" class="mini-stat-val mono c-cyan">—</div>
        </div>
        <div class="mini-stat">
          <div class="mini-stat-label">Projected Share Value at 100% HM</div>
          <div id="fwdNavAtHmVal" class="mini-stat-val mono">—</div>
        </div>
        <div class="mini-stat">
          <div class="mini-stat-label">10-Year Cumulative Cash Recovery</div>
          <div id="fwd10yVal" class="mini-stat-val mono">—</div>
        </div>
      </div>
    </div>
  </section>

  {render_waitlist_section(site_cfg)}

  <!-- Featured Head-to-Head Comparisons -->
  <section class="section">
    <div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
      <div>
        <h2 class="section-title">Popular Head-to-Head Comparisons</h2>
        <p class="section-sub" style="margin-bottom:0;">See whether high-yield option ETFs beat owning the underlying stock or lower-yield peers.</p>
      </div>
      <a href="/compare/" class="btn btn-secondary">View All {pair_count} Matchups →</a>
    </div>
    <div class="pair-grid">
      {featured_html}
    </div>
  </section>

  <!-- Full 49-Ticker Snapshot -->
  <section class="section">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
      <div>
        <h2 class="section-title">All 49 Tracked ETFs &amp; Underlyings</h2>
        <p class="section-sub" style="margin-bottom:0;">Click any column header to sort, or click any row to load into the simulator.</p>
      </div>
      <select id="categoryFilter" class="select-input" style="width:auto;min-width:200px;" aria-label="Filter by category">
        <option value="ALL">All Categories (49)</option>
        <option value="YieldMax">YieldMax</option>
        <option value="Weekly Income">Weekly Income (0DTE)</option>
        <option value="Covered Call">Covered Call</option>
        <option value="Dividend Growth">Dividend Growth</option>
        <option value="REIT / BDC">REIT / BDC</option>
        <option value="Benchmark">Benchmark</option>
        <option value="Underlying">Underlying Stock</option>
      </select>
    </div>
    <div class="table-wrap">
      <table id="snapshotTable">
        <thead>
          <tr>
            <th data-sort="symbol">Ticker ↕</th>
            <th data-sort="latest_price">Price ↕</th>
            <th data-sort="ttm_yield_pct">TTM Yield ↕</th>
            <th data-sort="nav_change_inception_pct">Inc. NAV ↕</th>
            <th data-sort="total_return_inception_nodrip_pct">Inc. Take Cash ↕</th>
            <th data-sort="total_return_inception_drip_pct">Inc. DRIP ON ↕</th>
            <th data-sort="house_money_inception_pct">House Money ↕</th>
            <th>Matchup</th>
          </tr>
        </thead>
        <tbody id="snapshotBody"></tbody>
      </table>
    </div>
  </section>

  <!-- FAQ -->
  <section class="section">
    <h2 class="section-title">Methodology &amp; Key Questions</h2>
    <div class="faq-grid">
      <div class="faq-item">
        <h3>Why can Take Cash beat DRIP?</h3>
        <p>When an ETF drops 70%–90% in share price, reinvesting payouts buys new shares into a decaying asset. Taking cash locks in realized distributions outside the declining NAV.</p>
      </div>
      <div class="faq-item">
        <h3>Are reverse splits handled accurately?</h3>
        <p>Yes. NAVTruth pulls split-adjusted Close and split-adjusted Dividends separately, then runs an automated parity check against Yahoo's Adjusted Close oracle before publishing.</p>
      </div>
      <div class="faq-item">
        <h3>How does ROC affect my tax drag?</h3>
        <p>Return of Capital lowers your cost basis tax-free until you reach 100% House Money ($0 basis). After that threshold, additional ROC distributions are modeled as taxable.</p>
      </div>
    </div>
  </section>
</main>

{render_footer(site_cfg, market_data["generated_at"])}

<script src="/assets/engine.js"></script>
<script src="/assets/app.js"></script>
</body>
</html>"""


def build_compare_page_html(
    sym_a: str,
    sym_b: str,
    meta_a: dict[str, Any],
    meta_b: dict[str, Any],
    data_a: dict[str, Any],
    data_b: dict[str, Any],
    site_cfg: dict[str, Any],
    all_pairs: list[list[str]],
    generated_at: str,
) -> str:
    stats = compute_overlap_stats(data_a, data_b, 10000.0)
    sa = stats["a"]
    sb = stats["b"]
    overlap_start = stats["overlap_start"]
    end_date = sa["end_date"]

    best_a = max(sa["cash_final"], sa["drip_final"])
    best_b = max(sb["cash_final"], sb["drip_final"])
    winner = sym_a if best_a >= best_b else sym_b
    diff_usd = abs(best_a - best_b)

    slug = f"{sym_a.lower()}-vs-{sym_b.lower()}"
    canonical = f"{site_cfg['base_url']}/compare/{slug}/"
    title = f"{sym_a} vs {sym_b}: DRIP vs Take Cash, NAV Erosion & House Money ({site_cfg['brand_name']})"
    desc = (
        f"Compare {sym_a} vs {sym_b} from {overlap_start} to {end_date}. "
        f"{sym_a} returned {fmt_pct(sa['cash_pct'])} Take Cash ({fmt_pct(sa['drip_pct'])} DRIP) "
        f"vs {sym_b} {fmt_pct(sb['cash_pct'])} Take Cash on a $10,000 investment."
    )

    hm_a_str = f"{sa['hm_pct']:.1f}%" if sa["has_divs"] else "N/A (No Dividends)"
    hm_b_str = f"{sb['hm_pct']:.1f}%" if sb["has_divs"] else "N/A (No Dividends)"

    # Related internal links sharing A or B
    related: list[list[str]] = []
    for p in all_pairs:
        if p == [sym_a, sym_b]:
            continue
        if sym_a in p or sym_b in p:
            related.append(p)
        if len(related) >= 9:
            break
    if len(related) < 6:
        for p in all_pairs:
            if p != [sym_a, sym_b] and p not in related:
                related.append(p)
            if len(related) >= 9:
                break

    related_html = "\n".join(
        f'<a class="pair-link" href="/compare/{pa.lower()}-vs-{pb.lower()}/">'
        f'<span>{pa} vs {pb}</span><span class="pair-tag">Compare →</span></a>'
        for pa, pb in related
    )

    faq_items = [
        {
            "@type": "Question",
            "name": f"Which performed better between {sym_a} and {sym_b} since {overlap_start}?",
            "acceptedAnswer": {
                "@type": "Answer",
                "text": f"From {overlap_start} to {end_date} (pre-tax), {winner} outperformed by {fmt_usd(diff_usd)} on a $10,000 stake. {sym_a} delivered {fmt_pct(sa['cash_pct'])} Take Cash ({fmt_pct(sa['drip_pct'])} DRIP), while {sym_b} delivered {fmt_pct(sb['cash_pct'])} Take Cash ({fmt_pct(sb['drip_pct'])} DRIP).",
            },
        },
        {
            "@type": "Question",
            "name": f"How much NAV erosion did {sym_a} experience compared to {sym_b}?",
            "acceptedAnswer": {
                "@type": "Answer",
                "text": f"Over the overlapping period, {sym_a}'s split-adjusted share price changed {fmt_pct(sa['nav_pct'])}, whereas {sym_b}'s share price changed {fmt_pct(sb['nav_pct'])}.",
            },
        },
        {
            "@type": "Question",
            "name": f"Has {sym_a} reached 100% House Money?",
            "acceptedAnswer": {
                "@type": "Answer",
                "text": (
                    f"{sym_a} recovered {hm_a_str} of initial principal in cumulative cash distributions since {overlap_start}."
                    if sa["has_divs"]
                    else f"{sym_a} did not pay cash distributions during this period."
                ),
            },
        },
    ]

    schemas = [
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": title,
            "url": canonical,
            "description": desc,
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": faq_items,
        },
    ]

    head = render_head(title, desc, canonical, site_cfg, schemas)
    pair_json = json.dumps(
        {
            "a": sym_a,
            "b": sym_b,
            "rocA": meta_a.get("est_roc_pct", 0),
            "rocB": meta_b.get("est_roc_pct", 0),
        }
    )

    return f"""{head}
<body>
{render_header(site_cfg["brand_name"], "compare", len(all_pairs))}

<main class="container">
  <section class="hero">
    <div class="hero-kicker">
      <a href="/compare/" style="color:var(--cyan);">All Matchups</a> / {sym_a} vs {sym_b}
    </div>
    <h1>{sym_a} vs {sym_b}: Real Total Return, NAV Erosion &amp; House Money</h1>
    <p class="hero-sub">
      <strong>{html.escape(meta_a['name'])}</strong> ({sym_a}) vs. <strong>{html.escape(meta_b['name'])}</strong> ({sym_b})
      over the exact overlapping period <strong>{overlap_start} → {end_date}</strong>.
    </p>
  </section>

  <div id="cmpLiveVerdict" class="verdict-banner">
    <span class="verdict-badge">{winner} LEADS</span>
    <div class="verdict-text">
      Over {overlap_start} → {end_date} (pre-tax baseline), <strong>{winner}</strong> beat its counterpart by <strong>{fmt_usd(diff_usd)}</strong> on a $10,000 stake.
    </div>
  </div>

  <!-- Interactive Controls Bar -->
  <section class="card" style="margin-bottom:16px;">
    <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;">
      <div style="min-width:150px;">
        <label class="control-label" for="cmpInvestInput"><span>Investment ($)</span></label>
        <input id="cmpInvestInput" type="number" class="text-input mono" value="10000" min="100" step="500" style="width:150px;" />
      </div>
      <div>
        <div class="control-label"><span>Curve Mode</span></div>
        <div id="cmpModeChips" class="chip-row" style="margin-top:0;">
          <button type="button" class="chip-btn active" data-mode="both">All 4 Curves</button>
          <button type="button" class="chip-btn" data-mode="cash">Take Cash Only</button>
          <button type="button" class="chip-btn" data-mode="drip">DRIP ON Only</button>
        </div>
      </div>
      <div>
        <div class="control-label"><span>Window</span></div>
        <div id="cmpRangeChips" class="chip-row" style="margin-top:0;">
          <button type="button" class="chip-btn active" data-range="overlap">Max Overlap</button>
          <button type="button" class="chip-btn" data-range="2y">2Y</button>
          <button type="button" class="chip-btn" data-range="1y">1Y</button>
          <button type="button" class="chip-btn" data-range="6m">6M</button>
        </div>
      </div>
      <div>
        <div class="control-label"><span>Tax Rate</span></div>
        <div id="cmpTaxPresets" class="chip-row" style="margin-top:0;">
          <button type="button" class="preset-btn chip-btn" data-preset="roth">0% Roth</button>
          <button type="button" class="preset-btn chip-btn" data-preset="qualified">15% Qual</button>
          <button type="button" class="preset-btn chip-btn active" data-preset="ordinary">24% Ord</button>
        </div>
      </div>
    </div>
  </section>

  <!-- Dual Live KPI Summary -->
  <section class="compare-kpi-grid">
    <div class="card" style="border-top:3px solid var(--emerald);">
      <div class="card-title">
        <span>{sym_a} — {html.escape(meta_a['category'])}</span>
        <a href="/?ticker={sym_a}" class="pill">Open {sym_a} Deep Dive →</a>
      </div>
      <div class="forward-metrics">
        <div class="mini-stat"><div class="mini-stat-label">Take Cash (No-DRIP)</div><div id="cmpACashVal" class="mini-stat-val mono pos">{fmt_usd(sa['cash_final'])} ({fmt_pct(sa['cash_pct'])})</div></div>
        <div class="mini-stat"><div class="mini-stat-label">DRIP ON</div><div id="cmpADripVal" class="mini-stat-val mono c-cyan">{fmt_usd(sa['drip_final'])} ({fmt_pct(sa['drip_pct'])})</div></div>
        <div class="mini-stat"><div class="mini-stat-label">Share Price (NAV)</div><div id="cmpANavVal" class="mini-stat-val mono">{fmt_pct(sa['nav_pct'])}</div></div>
        <div class="mini-stat"><div class="mini-stat-label">House Money %</div><div id="cmpAHmVal" class="mini-stat-val mono">{hm_a_str}</div></div>
      </div>
    </div>
    <div class="card" style="border-top:3px solid var(--amber);">
      <div class="card-title">
        <span>{sym_b} — {html.escape(meta_b['category'])}</span>
        <a href="/?ticker={sym_b}" class="pill">Open {sym_b} Deep Dive →</a>
      </div>
      <div class="forward-metrics">
        <div class="mini-stat"><div class="mini-stat-label">Take Cash (No-DRIP)</div><div id="cmpBCashVal" class="mini-stat-val mono c-amber">{fmt_usd(sb['cash_final'])} ({fmt_pct(sb['cash_pct'])})</div></div>
        <div class="mini-stat"><div class="mini-stat-label">DRIP ON</div><div id="cmpBDripVal" class="mini-stat-val mono">{fmt_usd(sb['drip_final'])} ({fmt_pct(sb['drip_pct'])})</div></div>
        <div class="mini-stat"><div class="mini-stat-label">Share Price (NAV)</div><div id="cmpBNavVal" class="mini-stat-val mono">{fmt_pct(sb['nav_pct'])}</div></div>
        <div class="mini-stat"><div class="mini-stat-label">House Money %</div><div id="cmpBHmVal" class="mini-stat-val mono">{hm_b_str}</div></div>
      </div>
    </div>
  </section>

  <!-- Interactive Chart -->
  <section class="card chart-card">
    <div class="chart-header">
      <strong style="font-size:14px;">{sym_a} vs {sym_b} Growth of $10,000 (Split-Adjusted)</strong>
      <div class="chart-legend">
        <span class="legend-item"><span class="legend-dot" style="background:#10B981;"></span>{sym_a} Cash</span>
        <span class="legend-item"><span class="legend-dot" style="background:#38BDF8;"></span>{sym_a} DRIP</span>
        <span class="legend-item"><span class="legend-dot" style="background:#F59E0B;"></span>{sym_b} Cash</span>
        <span class="legend-item"><span class="legend-dot" style="background:#F43F5E;"></span>{sym_b} DRIP</span>
      </div>
    </div>
    <div class="chart-canvas-wrap">
      <canvas id="cmpChart"></canvas>
      <div id="cmpChartTooltip" class="chart-tooltip"></div>
    </div>
    <div class="action-bar">
      <button id="cmpDownloadBtn" type="button" class="btn btn-primary">Download {sym_a} vs {sym_b} Card (PNG)</button>
      <a href="/?ticker={sym_a}" class="btn btn-secondary">Simulate {sym_a} Forward House Money</a>
    </div>
  </section>

  <!-- Static Crawlable Comparison Table -->
  <section class="section">
    <h2 class="section-title">Pre-Tax Baseline Fact Sheet ({overlap_start} → {end_date})</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Metric ($10,000 Initial)</th>
            <th>{sym_a}</th>
            <th>{sym_b}</th>
          </tr>
        </thead>
        <tbody>
          <tr><td>Trailing 12M Yield</td><td class="mono">{meta_a['ttm_yield_pct']:.2f}%</td><td class="mono">{meta_b['ttm_yield_pct']:.2f}%</td></tr>
          <tr><td>Share Price Change (NAV)</td><td class="mono">{fmt_pct(sa['nav_pct'])}</td><td class="mono">{fmt_pct(sb['nav_pct'])}</td></tr>
          <tr><td>Take Cash Total Return (No-DRIP)</td><td class="mono">{fmt_pct(sa['cash_pct'])} ({fmt_usd(sa['cash_final'])})</td><td class="mono">{fmt_pct(sb['cash_pct'])} ({fmt_usd(sb['cash_final'])})</td></tr>
          <tr><td>DRIP ON Total Return</td><td class="mono">{fmt_pct(sa['drip_pct'])} ({fmt_usd(sa['drip_final'])})</td><td class="mono">{fmt_pct(sb['drip_pct'])} ({fmt_usd(sb['drip_final'])})</td></tr>
          <tr><td>House Money % Recovered</td><td class="mono">{hm_a_str}</td><td class="mono">{hm_b_str}</td></tr>
          <tr><td>Estimated ROC %</td><td class="mono">{meta_a.get('est_roc_pct', 0)}%</td><td class="mono">{meta_b.get('est_roc_pct', 0)}%</td></tr>
          <tr><td>Splits / Reverse Splits in Window</td><td class="mono">{len(sa['splits_in_window'])}</td><td class="mono">{len(sb['splits_in_window'])}</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  {render_waitlist_section(site_cfg)}

  <section class="section">
    <h2 class="section-title">Related ETF Comparisons</h2>
    <div class="pair-grid">
      {related_html}
    </div>
  </section>

  <section class="section">
    <h2 class="section-title">{sym_a} vs {sym_b} FAQ</h2>
    <div class="faq-grid">
      {"".join(f'<div class="faq-item"><h3>{html.escape(q["name"])}</h3><p>{html.escape(q["acceptedAnswer"]["text"])}</p></div>' for q in faq_items)}
    </div>
  </section>
</main>

{render_footer(site_cfg, generated_at)}

<script>window.COMPARE_PAIR = {pair_json};</script>
<script src="/assets/engine.js"></script>
<script src="/assets/compare.js"></script>
</body>
</html>"""


def build_compare_directory_html(
    site_cfg: dict[str, Any],
    pairs: list[list[str]],
    summary_map: dict[str, dict[str, Any]],
    generated_at: str,
) -> str:
    head = render_head(
        title=f"All {len(pairs)} High-Yield ETF Comparisons | {site_cfg['brand_name']}",
        description=f"Browse {len(pairs)} split-adjusted comparisons across YieldMax, Roundhill 0DTE, JPMorgan JEPI/JEPQ, NEOS, SCHD, and underlying stocks.",
        canonical_url=f"{site_cfg['base_url']}/compare/",
        site_cfg=site_cfg,
        json_ld_blocks=[
            {
                "@context": "https://schema.org",
                "@type": "CollectionPage",
                "name": f"ETF Head-to-Head Comparison Directory ({len(pairs)} Matchups)",
                "url": f"{site_cfg['base_url']}/compare/",
            }
        ],
    )

    cards = []
    for a, b in pairs:
        ma = summary_map[a]
        mb = summary_map[b]
        cards.append(
            f'<a class="pair-link" data-search="{a} {b} {html.escape(ma["name"])} {html.escape(mb["name"])}" '
            f'href="/compare/{a.lower()}-vs-{b.lower()}/">'
            f'<span><strong>{a}</strong> vs <strong>{b}</strong></span>'
            f'<span class="pair-tag">{ma["ttm_yield_pct"]:.0f}% vs {mb["ttm_yield_pct"]:.0f}%</span></a>'
        )

    return f"""{head}
<body>
{render_header(site_cfg["brand_name"], "compare", len(pairs))}

<main class="container">
  <section class="hero">
    <div class="hero-kicker">SEO Matchup Hub • {len(pairs)} Verified Comparisons</div>
    <h1>High-Yield ETF Head-to-Head Directory</h1>
    <p class="hero-sub">Every matchup aligns both assets on their exact overlapping trading dates and separates split-adjusted NAV from cash distributions.</p>
  </section>

  <div style="margin-bottom:16px;">
    <input id="dirSearch" type="search" class="text-input" placeholder="Filter matchups by ticker (e.g., MSTY, JEPI, SCHD, TSLY, MSTR)..." aria-label="Filter ETF comparisons" />
  </div>

  <div id="dirGrid" class="pair-grid">
    {"".join(cards)}
  </div>
</main>

{render_footer(site_cfg, generated_at)}

<script>
document.getElementById("dirSearch").addEventListener("input", function (e) {{
  var q = e.target.value.trim().toUpperCase();
  document.querySelectorAll("#dirGrid .pair-link").forEach(function (el) {{
    el.style.display = !q || el.dataset.search.toUpperCase().indexOf(q) !== -1 ? "flex" : "none";
  }});
}});
</script>
</body>
</html>"""


def main() -> int:
    site_cfg = load_json(CONFIG_DIR / "site.json")
    market_data = load_json(DATA_DIR / "market_data.json")
    pairs_cfg = load_json(CONFIG_DIR / "compare_pairs.json")
    pairs: list[list[str]] = pairs_cfg["pairs"]

    summary_map = {t["symbol"]: t for t in market_data["tickers"]}
    ticker_data_map: dict[str, dict[str, Any]] = {}
    for sym in summary_map:
        p = DATA_DIR / "tickers" / f"{sym}.json"
        if not p.exists():
            print(f"ERROR: Missing ticker JSON: {p}")
            return 1
        ticker_data_map[sym] = load_json(p)

    # Clean rebuild of dist/
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    (DIST_DIR / "assets").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "data" / "tickers").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "compare").mkdir(parents=True, exist_ok=True)

    # Copy static assets & data JSONs
    for fname in ["styles.css", "engine.js", "app.js", "compare.js"]:
        shutil.copy2(SRC_DIR / fname, DIST_DIR / "assets" / fname)
    shutil.copy2(DATA_DIR / "market_data.json", DIST_DIR / "data" / "market_data.json")
    for p in (DATA_DIR / "tickers").glob("*.json"):
        shutil.copy2(p, DIST_DIR / "data" / "tickers" / p.name)

    # Build root simulator page
    (DIST_DIR / "index.html").write_text(
        build_index_html(site_cfg, market_data, pairs),
        encoding="utf-8",
    )

    # Build compare directory
    generated_at = market_data["generated_at"]
    (DIST_DIR / "compare" / "index.html").write_text(
        build_compare_directory_html(site_cfg, pairs, summary_map, generated_at),
        encoding="utf-8",
    )

    # Build all 1:1 compare pages
    sitemap_urls = [
        f"{site_cfg['base_url']}/",
        f"{site_cfg['base_url']}/compare/",
    ]
    for a, b in pairs:
        if a not in summary_map or b not in summary_map:
            print(f"ERROR: Pair {a} vs {b} references unknown ticker")
            return 1
        slug = f"{a.lower()}-vs-{b.lower()}"
        out_dir = DIST_DIR / "compare" / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        page_html = build_compare_page_html(
            a, b, summary_map[a], summary_map[b], ticker_data_map[a], ticker_data_map[b],
            site_cfg, pairs, generated_at
        )
        (out_dir / "index.html").write_text(page_html, encoding="utf-8")
        sitemap_urls.append(f"{site_cfg['base_url']}/compare/{slug}/")

    # Sitemap.xml
    lastmod = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    url_nodes = "\n".join(
        f"  <url><loc>{html.escape(u)}</loc><lastmod>{lastmod}</lastmod></url>"
        for u in sitemap_urls
    )
    (DIST_DIR / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{url_nodes}\n</urlset>\n',
        encoding="utf-8",
    )

    # robots.txt & Cloudflare Pages _headers
    (DIST_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {site_cfg['base_url']}/sitemap.xml\n",
        encoding="utf-8",
    )
    (DIST_DIR / "_headers").write_text(
        "/assets/*\n  Cache-Control: public, max-age=604800\n"
        "/data/*\n  Cache-Control: public, max-age=3600\n"
        "  Access-Control-Allow-Origin: *\n",
        encoding="utf-8",
    )

    print(
        f"Built NAVTruth static site to {DIST_DIR}: "
        f"1 simulator + 1 directory + {len(pairs)} compare pages ({len(sitemap_urls)} total URLs)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
