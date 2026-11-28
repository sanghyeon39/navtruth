/* NAVTruth.com - 1:1 Comparison Page Interactive Controller */
(function () {
  "use strict";

  const E = window.NAVTruthEngine;
  const PAIR = window.COMPARE_PAIR || { a: "MSTY", b: "MSTR" };

  const state = {
    dataA: null,
    dataB: null,
    investment: 10000,
    mode: "both", // cash | drip | both
    rangeKey: "overlap",
    taxPreset: "ordinary",
    taxRatePct: 24,
    rocA: Number(PAIR.rocA || 0),
    rocB: Number(PAIR.rocB || 0),
    resA: null,
    resB: null
  };

  const els = {
    investInput: document.getElementById("cmpInvestInput"),
    modeChips: document.getElementById("cmpModeChips"),
    rangeChips: document.getElementById("cmpRangeChips"),
    taxPresets: document.getElementById("cmpTaxPresets"),
    chartCanvas: document.getElementById("cmpChart"),
    chartTooltip: document.getElementById("cmpChartTooltip"),
    aCashVal: document.getElementById("cmpACashVal"),
    aDripVal: document.getElementById("cmpADripVal"),
    aNavVal: document.getElementById("cmpANavVal"),
    aHmVal: document.getElementById("cmpAHmVal"),
    bCashVal: document.getElementById("cmpBCashVal"),
    bDripVal: document.getElementById("cmpBDripVal"),
    bNavVal: document.getElementById("cmpBNavVal"),
    bHmVal: document.getElementById("cmpBHmVal"),
    liveVerdict: document.getElementById("cmpLiveVerdict"),
    downloadBtn: document.getElementById("cmpDownloadBtn"),
    waitlistForm: document.getElementById("waitlistForm")
  };

  function getStartDate(overlapStart, endStr, key) {
    if (key === "overlap") return overlapStart;
    const d = new Date(endStr + "T00:00:00Z");
    if (key === "2y") d.setUTCFullYear(d.getUTCFullYear() - 2);
    else if (key === "1y") d.setUTCFullYear(d.getUTCFullYear() - 1);
    else if (key === "6m") d.setUTCMonth(d.getUTCMonth() - 6);
    const iso = d.toISOString().slice(0, 10);
    return iso < overlapStart ? overlapStart : iso;
  }

  function render() {
    if (!state.dataA || !state.dataB) return;
    const overlapStart = state.dataA.inception_date > state.dataB.inception_date
      ? state.dataA.inception_date
      : state.dataB.inception_date;
    const latestEnd = state.dataA.latest_date < state.dataB.latest_date
      ? state.dataA.latest_date
      : state.dataB.latest_date;

    const startDate = getStartDate(overlapStart, latestEnd, state.rangeKey);

    const resA = E.runBacktest(state.dataA, null, {
      investment: state.investment,
      startDate,
      taxRatePct: state.taxRatePct,
      rocPct: state.rocA
    });
    const resB = E.runBacktest(state.dataB, null, {
      investment: state.investment,
      startDate,
      taxRatePct: state.taxRatePct,
      rocPct: state.rocB
    });
    state.resA = resA;
    state.resB = resB;

    // Update KPI cards
    els.aCashVal.textContent = `${E.fmtUSD(resA.cashFinal)} (${E.fmtPct(resA.cashReturnPct)})`;
    els.aDripVal.textContent = `${E.fmtUSD(resA.dripFinal)} (${E.fmtPct(resA.dripReturnPct)})`;
    els.aNavVal.textContent = E.fmtPct(resA.navChangePct);
    els.aHmVal.textContent = resA.hasDividends ? `${resA.houseMoneyPct.toFixed(1)}%` : "N/A (No Div)";

    els.bCashVal.textContent = `${E.fmtUSD(resB.cashFinal)} (${E.fmtPct(resB.cashReturnPct)})`;
    els.bDripVal.textContent = `${E.fmtUSD(resB.dripFinal)} (${E.fmtPct(resB.dripReturnPct)})`;
    els.bNavVal.textContent = E.fmtPct(resB.navChangePct);
    els.bHmVal.textContent = resB.hasDividends ? `${resB.houseMoneyPct.toFixed(1)}%` : "N/A (No Div)";

    // Align B onto A's dates for chart
    const bCashMap = Object.create(null);
    const bDripMap = Object.create(null);
    for (let i = 0; i < resB.dates.length; i++) {
      bCashMap[resB.dates[i]] = resB.series.cashTotal[i];
      bDripMap[resB.dates[i]] = resB.series.dripTotal[i];
    }
    let lastBCash = state.investment;
    let lastBDrip = state.investment;
    const alignedBCash = [];
    const alignedBDrip = [];
    for (const d of resA.dates) {
      if (bCashMap[d] !== undefined) lastBCash = bCashMap[d];
      if (bDripMap[d] !== undefined) lastBDrip = bDripMap[d];
      alignedBCash.push(lastBCash);
      alignedBDrip.push(lastBDrip);
    }

    const seriesList = [];
    if (state.mode === "cash" || state.mode === "both") {
      seriesList.push({ label: `${PAIR.a} Take Cash`, data: resA.series.cashTotal, color: "#10B981", width: 2.5 });
      seriesList.push({ label: `${PAIR.b} Take Cash`, data: alignedBCash, color: "#F59E0B", width: 2.5 });
    }
    if (state.mode === "drip" || state.mode === "both") {
      seriesList.push({ label: `${PAIR.a} DRIP ON`, data: resA.series.dripTotal, color: "#38BDF8", width: 2.1, dashed: state.mode === "both" });
      seriesList.push({ label: `${PAIR.b} DRIP ON`, data: alignedBDrip, color: "#F43F5E", width: 2.1, dashed: state.mode === "both" });
    }

    E.drawInteractiveChart(els.chartCanvas, els.chartTooltip, resA.dates, seriesList);

    const bestA = Math.max(resA.cashFinal, resA.dripFinal);
    const bestB = Math.max(resB.cashFinal, resB.dripFinal);
    const diff = Math.abs(bestA - bestB);
    const winner = bestA >= bestB ? PAIR.a : PAIR.b;
    const badgeEl = els.liveVerdict.querySelector(".verdict-badge");
    const textEl = els.liveVerdict.querySelector(".verdict-text");
    if (badgeEl) badgeEl.textContent = `${winner} LEADS`;
    if (textEl) {
      textEl.innerHTML = `From <strong>${resA.startDate}</strong> to <strong>${resA.endDate}</strong> (at ${state.taxRatePct}% tax), <strong>${winner}</strong> outperformed by <strong>${E.fmtUSD(diff)}</strong> on a ${E.fmtUSD(state.investment)} initial stake.`;
    }
  }

  async function init() {
    try {
      const [rA, rB] = await Promise.all([
        fetch(`/data/tickers/${encodeURIComponent(PAIR.a)}.json`),
        fetch(`/data/tickers/${encodeURIComponent(PAIR.b)}.json`)
      ]);
      state.dataA = await rA.json();
      state.dataB = await rB.json();

      els.investInput.addEventListener("input", () => {
        const v = Number(els.investInput.value);
        if (v >= 100) {
          state.investment = v;
          render();
        }
      });

      els.modeChips.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-mode]");
        if (!btn) return;
        state.mode = btn.dataset.mode;
        els.modeChips.querySelectorAll(".chip-btn").forEach((b) => b.classList.toggle("active", b === btn));
        render();
      });

      els.rangeChips.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-range]");
        if (!btn) return;
        state.rangeKey = btn.dataset.range;
        els.rangeChips.querySelectorAll(".chip-btn").forEach((b) => b.classList.toggle("active", b === btn));
        render();
      });

      els.taxPresets.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-preset]");
        if (!btn) return;
        const p = btn.dataset.preset;
        state.taxPreset = p;
        state.taxRatePct = p === "roth" ? 0 : (p === "qualified" ? 15 : 24);
        els.taxPresets.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b === btn));
        render();
      });

      if (els.downloadBtn) {
        els.downloadBtn.addEventListener("click", () => {
          if (!state.resA || !state.resB) return;
          const rA = state.resA;
          const rB = state.resB;
          E.downloadShareCardPNG({
            filename: `NAVTruth-${PAIR.a}-vs-${PAIR.b}.png`,
            metaBadge: `${rA.startDate} -> ${rA.endDate} | Tax ${state.taxRatePct}%`,
            headline: `${PAIR.a} vs ${PAIR.b} (${E.fmtUSD(state.investment)} Total Return)`,
            subline: `Take Cash vs. DRIP ON & NAV Erosion Head-to-Head`,
            kpis: [
              {
                label: `${PAIR.a} Take Cash`,
                value: E.fmtPct(rA.cashReturnPct),
                sub: `DRIP: ${E.fmtPct(rA.dripReturnPct)} | NAV: ${E.fmtPct(rA.navChangePct)}`,
                color: rA.cashReturnPct >= 0 ? "#10B981" : "#F43F5E"
              },
              {
                label: `${PAIR.b} Take Cash`,
                value: E.fmtPct(rB.cashReturnPct),
                sub: `DRIP: ${E.fmtPct(rB.dripReturnPct)} | NAV: ${E.fmtPct(rB.navChangePct)}`,
                color: "#F59E0B"
              },
              {
                label: `${PAIR.a} House Money`,
                value: rA.hasDividends ? `${rA.houseMoneyPct.toFixed(1)}%` : "N/A",
                sub: `${PAIR.b} HM: ${rB.hasDividends ? rB.houseMoneyPct.toFixed(1) + "%" : "N/A"}`,
                color: "#38BDF8"
              }
            ],
            sparkSeries: [
              { label: `${PAIR.a} Cash`, data: rA.series.cashTotal, color: "#10B981" },
              { label: `${PAIR.a} DRIP`, data: rA.series.dripTotal, color: "#38BDF8" },
              { label: `${PAIR.b} Total`, data: rB.series.cashTotal, color: "#F59E0B", dashed: true }
            ],
            verdict: (els.liveVerdict.querySelector(".verdict-text") || els.liveVerdict).textContent.trim()
          });
        });
      }

      window.addEventListener("resize", render);
      E.initWaitlistForm(els.waitlistForm, window.location.pathname);
      render();
    } catch (err) {
      console.error("Compare init failed:", err);
    }
  }

  init();
})();
