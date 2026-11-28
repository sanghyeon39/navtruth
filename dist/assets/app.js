/* NAVTruth.com - Main Simulator App Controller */
(function () {
  "use strict";

  const E = window.NAVTruthEngine;
  const CFG = window.NAVTRUTH_CONFIG || { defaultTicker: "MSTY" };

  const state = {
    marketData: null,
    summaryMap: Object.create(null),
    tickerCache: Object.create(null),
    symbol: CFG.defaultTicker || "MSTY",
    investment: 10000,
    rangeKey: "inception",
    customStartDate: "",
    taxPreset: "ordinary",
    taxRatePct: 24,
    rocPct: 50,
    showUnderlying: true,
    fwdYieldPct: 60,
    fwdDecayPct: -30,
    lastResult: null,
    sortKey: "ttm_yield_pct",
    sortDesc: true
  };

  const els = {
    tickerSelect: document.getElementById("tickerSelect"),
    quickTickers: document.getElementById("quickTickers"),
    investInput: document.getElementById("investInput"),
    investChips: document.getElementById("investChips"),
    rangeChips: document.getElementById("rangeChips"),
    startDateInput: document.getElementById("startDateInput"),
    taxPresets: document.getElementById("taxPresets"),
    taxSliderWrap: document.getElementById("taxSliderWrap"),
    taxSlider: document.getElementById("taxSlider"),
    taxRateLabel: document.getElementById("taxRateLabel"),
    rocSlider: document.getElementById("rocSlider"),
    rocLabel: document.getElementById("rocLabel"),
    rocTooltipWrap: document.getElementById("rocTooltipWrap"),
    rocTooltipBtn: document.getElementById("rocTooltipBtn"),
    underlyingToggle: document.getElementById("underlyingToggle"),
    underlyingToggleLabel: document.getElementById("underlyingToggleLabel"),

    verdictBanner: document.getElementById("verdictBanner"),
    verdictBadge: document.getElementById("verdictBadge"),
    verdictText: document.getElementById("verdictText"),

    kpiCashVal: document.getElementById("kpiCashVal"),
    kpiCashSub: document.getElementById("kpiCashSub"),
    kpiDripVal: document.getElementById("kpiDripVal"),
    kpiDripSub: document.getElementById("kpiDripSub"),
    kpiNavVal: document.getElementById("kpiNavVal"),
    kpiNavSub: document.getElementById("kpiNavSub"),
    kpiHmVal: document.getElementById("kpiHmVal"),
    kpiHmSub: document.getElementById("kpiHmSub"),

    hmPctBadge: document.getElementById("hmPctBadge"),
    hmFill: document.getElementById("hmFill"),
    hmLeftMeta: document.getElementById("hmLeftMeta"),
    hmRightMeta: document.getElementById("hmRightMeta"),

    chartCanvas: document.getElementById("mainChart"),
    chartTooltip: document.getElementById("chartTooltip"),
    chartTitle: document.getElementById("chartTitle"),
    legendUnderlying: document.getElementById("legendUnderlying"),
    legendUnderlyingName: document.getElementById("legendUnderlyingName"),

    downloadPngBtn: document.getElementById("downloadPngBtn"),
    compareLinkBtn: document.getElementById("compareLinkBtn"),

    fwdYieldSlider: document.getElementById("fwdYieldSlider"),
    fwdYieldLabel: document.getElementById("fwdYieldLabel"),
    fwdDecaySlider: document.getElementById("fwdDecaySlider"),
    fwdDecayLabel: document.getElementById("fwdDecayLabel"),
    fwdMonthsVal: document.getElementById("fwdMonthsVal"),
    fwdNaiveVal: document.getElementById("fwdNaiveVal"),
    fwdNavAtHmVal: document.getElementById("fwdNavAtHmVal"),
    fwd10yVal: document.getElementById("fwd10yVal"),
    fwdVerdict: document.getElementById("fwdVerdict"),

    snapshotBody: document.getElementById("snapshotBody"),
    categoryFilter: document.getElementById("categoryFilter"),
    waitlistForm: document.getElementById("waitlistForm")
  };

  async function fetchTicker(symbol) {
    if (state.tickerCache[symbol]) return state.tickerCache[symbol];
    const resp = await fetch(`/data/tickers/${encodeURIComponent(symbol)}.json`);
    if (!resp.ok) throw new Error("Failed to load " + symbol);
    const data = await resp.json();
    state.tickerCache[symbol] = data;
    return data;
  }

  function computeStartDateForRange(tickerData, key) {
    const inc = tickerData.inception_date;
    if (key === "inception") return inc;
    const endDt = new Date(tickerData.latest_date + "T00:00:00Z");
    const d = new Date(endDt.getTime());
    if (key === "2y") d.setUTCFullYear(d.getUTCFullYear() - 2);
    else if (key === "1y") d.setUTCFullYear(d.getUTCFullYear() - 1);
    else if (key === "6m") d.setUTCMonth(d.getUTCMonth() - 6);
    else if (key === "ytd") d.setUTCMonth(0, 1);
    const iso = d.toISOString().slice(0, 10);
    return iso < inc ? inc : iso;
  }

  function syncTaxUI() {
    els.taxPresets.querySelectorAll(".preset-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.preset === state.taxPreset);
    });
    els.taxSlider.value = state.taxRatePct;
    els.taxRateLabel.textContent = state.taxRatePct + "%";
    els.rocSlider.value = state.rocPct;
    els.rocLabel.textContent = state.rocPct + "%";
  }

  function applyTickerDefaults(meta) {
    if (!meta) return;
    const preset = meta.default_tax === "qualified" ? "qualified" : "ordinary";
    state.taxPreset = preset;
    state.taxRatePct = preset === "qualified" ? 15 : 24;
    state.rocPct = Number(meta.est_roc_pct || 0);
    // Sensible forward slider defaults capped to reasonable range
    const rawY = Number(meta.ttm_yield_pct || 30);
    state.fwdYieldPct = Math.max(5, Math.min(180, Math.round(rawY)));
    const nav1y = meta.nav_change_1y_pct !== null ? Number(meta.nav_change_1y_pct) : -25;
    state.fwdDecayPct = Math.max(-75, Math.min(25, Math.round(nav1y)));
    els.fwdYieldSlider.value = state.fwdYieldPct;
    els.fwdDecaySlider.value = state.fwdDecayPct;
    syncTaxUI();
  }

  function updateForwardUI() {
    els.fwdYieldLabel.textContent = state.fwdYieldPct + "%";
    els.fwdDecayLabel.textContent = (state.fwdDecayPct > 0 ? "+" : "") + state.fwdDecayPct + "%/yr";

    const fwd = E.runForwardProjection({
      investment: state.investment,
      annualYieldPct: state.fwdYieldPct,
      annualNavChangePct: state.fwdDecayPct,
      taxRatePct: state.taxRatePct,
      rocPct: state.rocPct,
      maxMonths: 120
    });

    els.fwdMonthsVal.textContent = fwd.monthsToHouseMoney !== null
      ? `${fwd.monthsToHouseMoney} mo (${(fwd.monthsToHouseMoney / 12).toFixed(1)} yr)`
      : "120+ mo (Never)";
    els.fwdMonthsVal.className = "mini-stat-val mono " + (fwd.monthsToHouseMoney !== null && fwd.monthsToHouseMoney <= 36 ? "pos" : "c-amber");

    els.fwdNaiveVal.textContent = fwd.naiveMonthsNoDecay !== null
      ? `${fwd.naiveMonthsNoDecay} mo`
      : "N/A";
    els.fwdNavAtHmVal.textContent = fwd.endingNavAtHM !== null
      ? `${E.fmtUSD(fwd.endingNavAtHM)} (${((fwd.endingNavAtHM / state.investment) * 100).toFixed(0)}%)`
      : "Depleted";
    els.fwd10yVal.textContent = `${fwd.final120mRecoveryPct.toFixed(1)}%`;

    if (fwd.monthsToHouseMoney === null) {
      els.fwdVerdict.textContent = `At ${state.fwdYieldPct}% yield and ${state.fwdDecayPct}% annual NAV erosion (with ${state.taxRatePct}% tax / ${state.rocPct}% ROC), payouts shrink faster than principal recovers — 100% House Money is NOT reached within 10 years.`;
    } else if (fwd.naiveMonthsNoDecay && fwd.monthsToHouseMoney > fwd.naiveMonthsNoDecay) {
      const delay = (fwd.monthsToHouseMoney - fwd.naiveMonthsNoDecay).toFixed(1);
      els.fwdVerdict.textContent = `NAV decay + taxes delay House Money from ${fwd.naiveMonthsNoDecay} mo to ${fwd.monthsToHouseMoney} mo (+${delay} mo longer), leaving ~${E.fmtUSD(fwd.endingNavAtHM)} in residual share value.`;
    } else {
      els.fwdVerdict.textContent = `Projected 100% principal recovery in ${fwd.monthsToHouseMoney} months with ~${E.fmtUSD(fwd.endingNavAtHM)} in remaining shares.`;
    }
  }

  async function renderSimulation() {
    const meta = state.summaryMap[state.symbol];
    const tickerData = await fetchTicker(state.symbol);
    let underlyingData = null;
    const hasDistinctUnderlying = meta && meta.underlying && meta.underlying !== state.symbol;

    if (hasDistinctUnderlying && state.showUnderlying) {
      try {
        underlyingData = await fetchTicker(meta.underlying);
      } catch (_) {
        underlyingData = null;
      }
    }

    if (state.rangeKey !== "custom") {
      state.customStartDate = computeStartDateForRange(tickerData, state.rangeKey);
    }
    els.startDateInput.min = tickerData.inception_date;
    els.startDateInput.max = tickerData.latest_date;
    els.startDateInput.value = state.customStartDate;

    const res = E.runBacktest(tickerData, underlyingData, {
      investment: state.investment,
      startDate: state.customStartDate,
      taxRatePct: state.taxRatePct,
      rocPct: state.rocPct
    });
    state.lastResult = res;

    // Underlying toggle label
    if (hasDistinctUnderlying) {
      els.underlyingToggle.disabled = false;
      els.underlyingToggleLabel.textContent = `Compare vs. ${meta.underlying} (Total Return)`;
    } else {
      els.underlyingToggle.disabled = true;
      els.underlyingToggleLabel.textContent = "No separate underlying ticker";
    }

    // Compare button link
    if (hasDistinctUnderlying) {
      const slug = `${state.symbol.toLowerCase()}-vs-${meta.underlying.toLowerCase()}`;
      els.compareLinkBtn.href = `/compare/${slug}/`;
      els.compareLinkBtn.textContent = `Open ${state.symbol} vs ${meta.underlying} Page`;
      els.compareLinkBtn.style.display = "inline-flex";
    } else {
      els.compareLinkBtn.href = "/compare/";
      els.compareLinkBtn.textContent = "Browse 85 Comparisons";
    }

    // Verdict Banner (Loss Aversion framing)
    const cashBeatDrip = res.cashFinal - res.dripFinal;
    const isWarning = res.navChangePct < -30 || res.cashReturnPct < 0;
    els.verdictBanner.className = "verdict-banner" + (isWarning && res.cashReturnPct < 0 ? " warn" : "");

    if (!res.hasDividends) {
      els.verdictBadge.textContent = "GROWTH / NO DIVIDEND";
      els.verdictText.innerHTML = `<strong>${res.symbol}</strong> paid $0 dividends since ${res.startDate}. Pure price return: <strong>${E.fmtPct(res.navChangePct)}</strong> (${E.fmtUSD(res.navFinal)}).`;
    } else if (cashBeatDrip > 50 && res.navChangePct < -25) {
      els.verdictBadge.textContent = "DRIP TRAP ALERT";
      els.verdictText.innerHTML = `<strong>Take Cash beat DRIP by ${E.fmtUSD(cashBeatDrip)}!</strong> ${res.symbol} NAV eroded <strong>${E.fmtPct(res.navChangePct)}</strong> — reinvesting compounded into a falling share price, while taking cash recovered <strong>${res.houseMoneyPct.toFixed(1)}%</strong> of principal.`;
    } else if (res.cashReturnPct < 0 && res.dripReturnPct < 0) {
      els.verdictBadge.textContent = "NET LOSS";
      els.verdictText.innerHTML = `<strong>NAV Erosion (${E.fmtPct(res.navChangePct)}) outpaced distributions.</strong> Even after ${E.fmtUSD(res.cumNetDivCash)} in net cash payouts, Take Cash sits at <strong>${E.fmtPct(res.cashReturnPct)}</strong>.`;
    } else {
      els.verdictBadge.textContent = res.houseMoneyPct >= 100 ? "HOUSE MONEY" : "POSITIVE RETURN";
      els.verdictText.innerHTML = `<strong>${res.symbol}</strong> delivered <strong>${E.fmtPct(res.cashReturnPct)}</strong> Take Cash vs. <strong>${E.fmtPct(res.dripReturnPct)}</strong> DRIP ON (${res.startDate} to ${res.endDate}), recovering <strong>${res.houseMoneyPct.toFixed(1)}%</strong> of principal in cash.`;
    }

    // 4 KPI Cards
    els.kpiCashVal.textContent = E.fmtUSD(res.cashFinal);
    els.kpiCashVal.className = "kpi-value mono " + (res.cashReturnPct >= 0 ? "pos" : "neg");
    els.kpiCashSub.textContent = `${E.fmtPct(res.cashReturnPct)} total • ${E.fmtUSD(res.cumNetDivCash)} net cash`;

    els.kpiDripVal.textContent = E.fmtUSD(res.dripFinal);
    els.kpiDripVal.className = "kpi-value mono " + (res.dripReturnPct >= 0 ? "c-cyan" : "neg");
    els.kpiDripSub.textContent = `${E.fmtPct(res.dripReturnPct)} total (reinvested after tax)`;

    els.kpiNavVal.textContent = E.fmtUSD(res.navFinal);
    els.kpiNavVal.className = "kpi-value mono " + (res.navChangePct >= 0 ? "pos" : "neg");
    const splitNote = res.splitsInWindow.length ? ` • ${res.splitsInWindow.length} split(s) adj.` : "";
    els.kpiNavSub.textContent = `${E.fmtPct(res.navChangePct)} share price (${E.fmtUSD(res.startPrice, 2)} → ${E.fmtUSD(res.endPrice, 2)})${splitNote}`;

    els.kpiHmVal.textContent = res.hasDividends ? `${res.houseMoneyPct.toFixed(1)}%` : "N/A";
    els.kpiHmVal.className = "kpi-value mono " + (res.houseMoneyPct >= 100 ? "pos" : "c-amber");
    els.kpiHmSub.textContent = res.houseMoneyDate
      ? `100% recovered on ${res.houseMoneyDate}`
      : (res.hasDividends ? `Tax paid: ${E.fmtUSD(res.cumTaxCash)}` : "No cash distributions");

    // House Money Gauge
    const fillPct = Math.max(0, Math.min(100, res.houseMoneyPct));
    els.hmFill.style.width = fillPct + "%";
    els.hmFill.className = "hm-fill" + (res.houseMoneyPct >= 100 ? " achieved" : "");
    els.hmPctBadge.textContent = res.houseMoneyPct >= 100
      ? `${res.houseMoneyPct.toFixed(1)}% — HOUSE MONEY ACHIEVED`
      : `${res.houseMoneyPct.toFixed(1)}% Recovered`;
    els.hmPctBadge.className = "pill mono " + (res.houseMoneyPct >= 100 ? "pos" : "");
    els.hmLeftMeta.textContent = `Net Cash Received: ${E.fmtUSD(res.cumNetDivCash)} / ${E.fmtUSD(res.investment)} Principal (Tax: ${E.fmtUSD(res.cumTaxCash)})`;
    els.hmRightMeta.textContent = res.houseMoneyDate
      ? `Free-roll threshold crossed ${res.houseMoneyDate}`
      : `${E.fmtUSD(Math.max(0, res.investment - res.cumNetDivCash))} remaining to House Money`;

    // Chart
    els.chartTitle.textContent = `${res.symbol}: Take Cash vs. DRIP ON vs. Share Value (${res.startDate} → ${res.endDate})`;
    const chartSeries = [
      { label: "Take Cash Total (No-DRIP)", data: res.series.cashTotal, color: "#10B981", width: 2.6 },
      { label: "DRIP ON Total", data: res.series.dripTotal, color: "#38BDF8", width: 2.3 },
      { label: "Share Value Only (NAV)", data: res.series.navOnly, color: "#F43F5E", width: 2.0 }
    ];
    if (res.series.underlying && res.series.underlying.length) {
      chartSeries.push({
        label: `${meta.underlying} Benchmark`,
        data: res.series.underlying,
        color: "#F59E0B",
        width: 1.9,
        dashed: true
      });
      els.legendUnderlying.style.display = "inline-flex";
      els.legendUnderlyingName.textContent = `${meta.underlying} Total (${E.fmtPct(res.underlyingReturnPct)})`;
    } else {
      els.legendUnderlying.style.display = "none";
    }

    E.drawInteractiveChart(els.chartCanvas, els.chartTooltip, res.dates, chartSeries);
    updateForwardUI();
  }

  function renderSnapshotTable() {
    if (!state.marketData) return;
    const cat = els.categoryFilter.value;
    let rows = state.marketData.tickers.slice();
    if (cat !== "ALL") {
      rows = rows.filter((r) => r.category === cat);
    }
    rows.sort((a, b) => {
      const av = a[state.sortKey] ?? -999999;
      const bv = b[state.sortKey] ?? -999999;
      if (typeof av === "string") {
        return state.sortDesc ? bv.localeCompare(av) : av.localeCompare(bv);
      }
      return state.sortDesc ? bv - av : av - bv;
    });

    els.snapshotBody.innerHTML = rows.map((r) => {
      const navCls = r.nav_change_inception_pct >= 0 ? "pos" : "neg";
      const cashCls = r.total_return_inception_nodrip_pct >= 0 ? "pos" : "neg";
      const dripCls = r.total_return_inception_drip_pct >= 0 ? "c-cyan" : "neg";
      const hmCls = r.house_money_inception_pct >= 100 ? "pos" : "";
      const cmpSlug = r.underlying && r.underlying !== r.symbol
        ? `/compare/${r.symbol.toLowerCase()}-vs-${r.underlying.toLowerCase()}/`
        : "";
      return `<tr class="clickable" data-symbol="${r.symbol}">
        <td><strong>${r.symbol}</strong> <span class="pill">${r.category}</span></td>
        <td class="mono">${E.fmtUSD(r.latest_price, 2)}</td>
        <td class="mono">${r.ttm_yield_pct.toFixed(1)}%</td>
        <td class="mono ${navCls}">${E.fmtPct(r.nav_change_inception_pct)}</td>
        <td class="mono ${cashCls}">${E.fmtPct(r.total_return_inception_nodrip_pct)}</td>
        <td class="mono ${dripCls}">${E.fmtPct(r.total_return_inception_drip_pct)}</td>
        <td class="mono ${hmCls}">${r.house_money_inception_pct.toFixed(1)}%</td>
        <td>${cmpSlug ? `<a href="${cmpSlug}" onclick="event.stopPropagation()">vs ${r.underlying}</a>` : "—"}</td>
      </tr>`;
    }).join("");
  }

  function selectSymbol(sym, resetDefaults = true) {
    if (!state.summaryMap[sym]) return;
    state.symbol = sym;
    els.tickerSelect.value = sym;
    els.quickTickers.querySelectorAll(".chip-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.symbol === sym);
    });
    if (resetDefaults) {
      applyTickerDefaults(state.summaryMap[sym]);
    }
    const url = new URL(window.location.href);
    url.searchParams.set("ticker", sym);
    window.history.replaceState({}, "", url.toString());
    renderSimulation();
  }

  function bindEvents() {
    els.tickerSelect.addEventListener("change", (e) => selectSymbol(e.target.value, true));
    els.quickTickers.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-symbol]");
      if (btn) selectSymbol(btn.dataset.symbol, true);
    });

    els.investInput.addEventListener("input", () => {
      const val = Number(els.investInput.value);
      if (val >= 100) {
        state.investment = val;
        renderSimulation();
      }
    });
    els.investChips.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-amount]");
      if (!btn) return;
      state.investment = Number(btn.dataset.amount);
      els.investInput.value = state.investment;
      els.investChips.querySelectorAll(".chip-btn").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      renderSimulation();
    });

    els.rangeChips.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-range]");
      if (!btn) return;
      state.rangeKey = btn.dataset.range;
      els.rangeChips.querySelectorAll(".chip-btn").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      renderSimulation();
    });

    els.startDateInput.addEventListener("change", () => {
      if (!els.startDateInput.value) return;
      state.rangeKey = "custom";
      state.customStartDate = els.startDateInput.value;
      els.rangeChips.querySelectorAll(".chip-btn").forEach((b) => b.classList.remove("active"));
      renderSimulation();
    });

    els.taxPresets.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-preset]");
      if (!btn) return;
      const p = btn.dataset.preset;
      state.taxPreset = p;
      if (p === "roth") state.taxRatePct = 0;
      else if (p === "qualified") state.taxRatePct = 15;
      else if (p === "ordinary") state.taxRatePct = 24;
      syncTaxUI();
      renderSimulation();
    });

    els.taxSlider.addEventListener("input", () => {
      state.taxPreset = "custom";
      state.taxRatePct = Number(els.taxSlider.value);
      syncTaxUI();
      renderSimulation();
    });

    els.rocSlider.addEventListener("input", () => {
      state.rocPct = Number(els.rocSlider.value);
      els.rocLabel.textContent = state.rocPct + "%";
      renderSimulation();
    });

    if (els.rocTooltipBtn && els.rocTooltipWrap) {
      els.rocTooltipBtn.addEventListener("click", (e) => {
        e.preventDefault();
        els.rocTooltipWrap.classList.toggle("open");
      });
    }

    els.underlyingToggle.addEventListener("change", () => {
      state.showUnderlying = els.underlyingToggle.checked;
      renderSimulation();
    });

    els.fwdYieldSlider.addEventListener("input", () => {
      state.fwdYieldPct = Number(els.fwdYieldSlider.value);
      updateForwardUI();
    });
    els.fwdDecaySlider.addEventListener("input", () => {
      state.fwdDecayPct = Number(els.fwdDecaySlider.value);
      updateForwardUI();
    });

    els.downloadPngBtn.addEventListener("click", () => {
      const r = state.lastResult;
      if (!r) return;
      const sparkSeries = [
        { label: "Take Cash", data: r.series.cashTotal, color: "#10B981" },
        { label: "DRIP ON", data: r.series.dripTotal, color: "#38BDF8" },
        { label: "NAV Only", data: r.series.navOnly, color: "#F43F5E" }
      ];
      if (r.series.underlying && r.series.underlying.length) {
        sparkSeries.push({ label: r.underlying, data: r.series.underlying, color: "#F59E0B", dashed: true });
      }
      E.downloadShareCardPNG({
        filename: `NAVTruth-${r.symbol}-${r.startDate}.png`,
        metaBadge: `${r.startDate} -> ${r.endDate} | Tax ${state.taxRatePct}% | ROC ${state.rocPct}%`,
        headline: `${r.symbol} Reality Check (${E.fmtUSD(r.investment)} Invested)`,
        subline: state.summaryMap[r.symbol] ? state.summaryMap[r.symbol].name : r.symbol,
        kpis: [
          {
            label: "Take Cash (No-DRIP)",
            value: E.fmtPct(r.cashReturnPct),
            sub: `${E.fmtUSD(r.cashFinal)} final (${E.fmtUSD(r.cumNetDivCash)} div)`,
            color: r.cashReturnPct >= 0 ? "#10B981" : "#F43F5E"
          },
          {
            label: "DRIP ON (Reinvested)",
            value: E.fmtPct(r.dripReturnPct),
            sub: `${E.fmtUSD(r.dripFinal)} final value`,
            color: r.dripReturnPct >= 0 ? "#38BDF8" : "#F43F5E"
          },
          {
            label: "Share Price (NAV)",
            value: E.fmtPct(r.navChangePct),
            sub: `${E.fmtUSD(r.startPrice, 2)} -> ${E.fmtUSD(r.endPrice, 2)}`,
            color: r.navChangePct >= 0 ? "#10B981" : "#F43F5E"
          }
        ],
        sparkSeries,
        houseMoneyPct: r.houseMoneyPct,
        verdict: r.hasDividends
          ? `House Money Progress: ${r.houseMoneyPct.toFixed(1)}% recovered in net cash${r.houseMoneyDate ? ` (Hit 100% on ${r.houseMoneyDate})` : ""}`
          : `${r.symbol} paid $0 dividends during this window.`
      });
    });

    // Snapshot table sorting & row click
    document.querySelectorAll("#snapshotTable th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (state.sortKey === key) state.sortDesc = !state.sortDesc;
        else {
          state.sortKey = key;
          state.sortDesc = true;
        }
        renderSnapshotTable();
      });
    });

    els.categoryFilter.addEventListener("change", renderSnapshotTable);

    els.snapshotBody.addEventListener("click", (e) => {
      const tr = e.target.closest("tr[data-symbol]");
      if (!tr) return;
      selectSymbol(tr.dataset.symbol, true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    window.addEventListener("resize", () => {
      if (state.lastResult) renderSimulation();
    });
  }

  async function init() {
    try {
      const resp = await fetch("/data/market_data.json");
      state.marketData = await resp.json();

      // Group tickers in <select>
      const groups = Object.create(null);
      for (const t of state.marketData.tickers) {
        state.summaryMap[t.symbol] = t;
        if (!groups[t.category]) groups[t.category] = [];
        groups[t.category].push(t);
      }

      els.tickerSelect.innerHTML = Object.entries(groups).map(([cat, list]) => {
        const opts = list.map((t) =>
          `<option value="${t.symbol}">${t.symbol} — ${t.name} (${t.ttm_yield_pct.toFixed(1)}% TTM)</option>`
        ).join("");
        return `<optgroup label="${cat}">${opts}</optgroup>`;
      }).join("");

      const params = new URLSearchParams(window.location.search);
      const qSym = (params.get("ticker") || "").toUpperCase();
      const initialSym = state.summaryMap[qSym] ? qSym : (CFG.defaultTicker || "MSTY");

      bindEvents();
      E.initWaitlistForm(els.waitlistForm, "/");
      renderSnapshotTable();
      selectSymbol(initialSym, true);
    } catch (err) {
      console.error("NAVTruth init error:", err);
      if (els.verdictText) {
        els.verdictText.textContent = "Failed to load market data JSON. Check /data/market_data.json.";
      }
    }
  }

  init();
})();
