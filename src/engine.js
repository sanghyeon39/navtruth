/* NAVTruth.com - Deterministic Backtest Engine, Forward Projection, Canvas Chart & PNG Share Card */
(function (global) {
  "use strict";

  function fmtUSD(v, decimals = 0) {
    if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
    const sign = v < 0 ? "-" : "";
    const abs = Math.abs(v);
    return sign + "$" + abs.toLocaleString("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
  }

  function fmtPct(v, showPlus = true) {
    if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
    const sign = v > 0 && showPlus ? "+" : "";
    return sign + v.toFixed(1) + "%";
  }

  function formatCompactUSD(v) {
    const abs = Math.abs(v);
    const sign = v < 0 ? "-" : "";
    if (abs >= 1000000) return sign + "$" + (abs / 1000000).toFixed(1) + "M";
    if (abs >= 10000) return sign + "$" + (abs / 1000).toFixed(1) + "k";
    if (abs >= 1000) return sign + "$" + (abs / 1000).toFixed(2) + "k";
    return sign + "$" + abs.toFixed(0);
  }

  /**
   * Run deterministic split-adjusted Close + Dividends simulation.
   * Implements ROC tax deferral (cost basis reduces tax-free until $0, then taxed).
   */
  function runBacktest(tickerData, underlyingData, opts) {
    const investment = Math.max(100, Number(opts.investment) || 10000);
    const taxRate = Math.max(0, Math.min(0.6, (Number(opts.taxRatePct) || 0) / 100));
    const rocRatio = Math.max(0, Math.min(1, (Number(opts.rocPct) || 0) / 100));
    const reqStart = opts.startDate || tickerData.inception_date;

    const dates = tickerData.dates;
    const closes = tickerData.close;
    const divMap = Object.create(null);
    for (const d of (tickerData.dividends || [])) {
      divMap[d.d] = d.a;
    }

    let startIdx = dates.findIndex((d) => d >= reqStart);
    if (startIdx < 0) startIdx = 0;

    const actualStartDate = dates[startIdx];
    const endDate = dates[dates.length - 1];
    const p0 = closes[startIdx];
    const pEnd = closes[closes.length - 1];

    // No-DRIP (Take Cash)
    const sharesCash = investment / p0;
    let cashBasisRemaining = investment;
    let cumGrossDivCash = 0;
    let cumNetDivCash = 0;
    let cumTaxCash = 0;
    let houseMoneyDate = null;

    // DRIP ON
    let sharesDrip = investment / p0;
    let dripBasisRemaining = investment;
    let cumNetDivDrip = 0;

    // Underlying map aligned by date (forward-filled if needed)
    let undMap = null;
    let undShares = 0;
    let undP0 = null;
    if (underlyingData && underlyingData.dates && underlyingData.dates.length) {
      undMap = Object.create(null);
      const uDivMap = Object.create(null);
      for (const d of (underlyingData.dividends || [])) {
        uDivMap[d.d] = d.a;
      }
      let uStartIdx = underlyingData.dates.findIndex((d) => d >= actualStartDate);
      if (uStartIdx < 0) uStartIdx = 0;
      undP0 = underlyingData.close[uStartIdx];
      let uSh = investment / undP0;
      for (let j = uStartIdx; j < underlyingData.dates.length; j++) {
        const ud = underlyingData.dates[j];
        const up = underlyingData.close[j];
        if (j > uStartIdx && uDivMap[ud] && up > 0) {
          // Benchmark total return (net of same tax rate or 15% qualified? keep same tax rate for fairness)
          const uNetDiv = uSh * uDivMap[ud] * (1 - taxRate);
          uSh += uNetDiv / up;
        }
        undMap[ud] = uSh * up;
      }
      undShares = uSh;
    }

    const outDates = [];
    const cashTotalSeries = [];
    const dripTotalSeries = [];
    const navOnlySeries = [];
    const cumNetCashSeries = [];
    const underlyingSeries = [];

    let lastUndVal = investment;

    for (let i = startIdx; i < dates.length; i++) {
      const d = dates[i];
      const p = closes[i];
      const div = i > startIdx ? (divMap[d] || 0) : 0;

      if (div > 0) {
        // 1. Take Cash tax + ROC calculation
        const grossC = sharesCash * div;
        const rocPartC = grossC * rocRatio;
        const nonRocPartC = grossC - rocPartC;
        let taxableC = nonRocPartC;
        if (rocPartC > cashBasisRemaining) {
          taxableC += (rocPartC - cashBasisRemaining);
          cashBasisRemaining = 0;
        } else {
          cashBasisRemaining -= rocPartC;
        }
        const taxC = taxableC * taxRate;
        const netC = grossC - taxC;
        cumGrossDivCash += grossC;
        cumTaxCash += taxC;
        cumNetDivCash += netC;

        if (houseMoneyDate === null && cumNetDivCash >= investment) {
          houseMoneyDate = d;
        }

        // 2. DRIP ON tax + ROC calculation
        const grossD = sharesDrip * div;
        const rocPartD = grossD * rocRatio;
        const nonRocPartD = grossD - rocPartD;
        let taxableD = nonRocPartD;
        if (rocPartD > dripBasisRemaining) {
          taxableD += (rocPartD - dripBasisRemaining);
          dripBasisRemaining = 0;
        } else {
          dripBasisRemaining -= rocPartD;
        }
        const taxD = taxableD * taxRate;
        const netD = grossD - taxD;
        cumNetDivDrip += netD;
        if (p > 0 && netD > 0) {
          sharesDrip += netD / p;
          // Reinvested net dividend creates new tax basis
          dripBasisRemaining += netD;
        }
      }

      const navVal = sharesCash * p;
      const cashTot = navVal + cumNetDivCash;
      const dripTot = sharesDrip * p;

      outDates.push(d);
      navOnlySeries.push(navVal);
      cashTotalSeries.push(cashTot);
      dripTotalSeries.push(dripTot);
      cumNetCashSeries.push(cumNetDivCash);

      if (undMap) {
        if (undMap[d] !== undefined) lastUndVal = undMap[d];
        underlyingSeries.push(lastUndVal);
      }
    }

    const navFinal = navOnlySeries[navOnlySeries.length - 1];
    const cashFinal = cashTotalSeries[cashTotalSeries.length - 1];
    const dripFinal = dripTotalSeries[dripTotalSeries.length - 1];
    const underlyingFinal = underlyingSeries.length ? underlyingSeries[underlyingSeries.length - 1] : null;

    const splitsInWindow = (tickerData.splits || []).filter(
      (s) => s.d >= actualStartDate && s.d <= endDate
    );

    const hasDividends = (tickerData.dividends || []).some((x) => x.d > actualStartDate);

    return {
      symbol: tickerData.symbol,
      name: tickerData.name,
      underlying: tickerData.underlying,
      investment,
      startDate: actualStartDate,
      endDate,
      startPrice: p0,
      endPrice: pEnd,
      hasDividends,
      dates: outDates,
      series: {
        cashTotal: cashTotalSeries,
        dripTotal: dripTotalSeries,
        navOnly: navOnlySeries,
        cumNetCash: cumNetCashSeries,
        underlying: underlyingSeries
      },
      navFinal,
      navChangePct: ((pEnd / p0) - 1) * 100,
      cashFinal,
      cashReturnPct: ((cashFinal / investment) - 1) * 100,
      dripFinal,
      dripReturnPct: ((dripFinal / investment) - 1) * 100,
      cumGrossDivCash,
      cumNetDivCash,
      cumTaxCash,
      houseMoneyPct: (cumNetDivCash / investment) * 100,
      houseMoneyDate,
      splitsInWindow,
      underlyingFinal,
      underlyingReturnPct: underlyingFinal !== null ? ((underlyingFinal / investment) - 1) * 100 : null
    };
  }

  /**
   * Forward House Money simulation incorporating monthly NAV decay + ROC tax deferral.
   */
  function runForwardProjection(opts) {
    const investment = Math.max(100, Number(opts.investment) || 10000);
    const annualYield = Math.max(0.1, Number(opts.annualYieldPct) || 0.1) / 100;
    const annualNavChange = Math.max(-0.95, Math.min(1.0, (Number(opts.annualNavChangePct) || 0) / 100));
    const taxRate = Math.max(0, Math.min(0.6, (Number(opts.taxRatePct) || 0) / 100));
    const rocRatio = Math.max(0, Math.min(1, (Number(opts.rocPct) || 0) / 100));
    const maxMonths = opts.maxMonths || 120;

    const monthlyNavFactor = Math.pow(1 + annualNavChange, 1 / 12);
    const monthlyYield = annualYield / 12;

    let nav = investment;
    let cumNetCash = 0;
    let basisRemaining = investment;
    let monthsToHM = null;
    let navAtHM = null;
    const progressPctSeries = [0];

    for (let m = 1; m <= maxMonths; m++) {
      nav = nav * monthlyNavFactor;
      const gross = nav * monthlyYield;
      const rocPart = gross * rocRatio;
      const nonRocPart = gross - rocPart;
      let taxable = nonRocPart;
      if (rocPart > basisRemaining) {
        taxable += (rocPart - basisRemaining);
        basisRemaining = 0;
      } else {
        basisRemaining -= rocPart;
      }
      const net = gross * (1 - 0) - taxable * taxRate;
      cumNetCash += net;
      progressPctSeries.push(Math.min(150, (cumNetCash / investment) * 100));
      if (monthsToHM === null && cumNetCash >= investment) {
        monthsToHM = m;
        navAtHM = nav;
      }
    }

    // Naive estimate ignoring NAV decay (for comparison contrast)
    const effectiveFirstMonthRate = monthlyYield * (1 - (1 - rocRatio) * taxRate);
    const naiveMonths = effectiveFirstMonthRate > 0 ? (1 / effectiveFirstMonthRate) : null;

    return {
      monthsToHouseMoney: monthsToHM,
      naiveMonthsNoDecay: naiveMonths ? Math.round(naiveMonths * 10) / 10 : null,
      endingNavAtHM: navAtHM,
      final120mRecoveryPct: (cumNetCash / investment) * 100,
      progressPctSeries
    };
  }

  /**
   * High-DPI Responsive Canvas Line Chart with Hover Crosshair Tooltip.
   */
  function drawInteractiveChart(canvas, tooltipEl, dates, seriesList) {
    if (!canvas || !dates || !dates.length) return;
    const parent = canvas.parentElement;
    const width = Math.max(300, parent.clientWidth || 640);
    const height = Math.max(240, parent.clientHeight || 320);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";

    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const pad = { top: 18, right: 26, bottom: 32, left: 62 };
    const plotW = Math.max(40, width - pad.left - pad.right);
    const plotH = Math.max(40, height - pad.top - pad.bottom);

    let minV = Infinity;
    let maxV = -Infinity;
    for (const s of seriesList) {
      if (!s.data || !s.data.length) continue;
      for (const v of s.data) {
        if (v < minV) minV = v;
        if (v > maxV) maxV = v;
      }
    }
    if (!Number.isFinite(minV) || !Number.isFinite(maxV)) return;
    if (minV === maxV) {
      minV = minV * 0.9;
      maxV = maxV * 1.1;
    }
    const span = maxV - minV;
    minV = Math.max(0, minV - span * 0.08);
    maxV = maxV + span * 0.08;

    const n = dates.length;
    const xAt = (i) => pad.left + (n > 1 ? (i / (n - 1)) * plotW : plotW / 2);
    const yAt = (v) => pad.top + plotH - ((v - minV) / (maxV - minV)) * plotH;

    function render(hoverIdx) {
      ctx.clearRect(0, 0, width, height);

      // Grid lines & Y labels
      const ticks = 4;
      ctx.font = '11px ui-monospace, SFMono-Regular, Menlo, monospace';
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let t = 0; t <= ticks; t++) {
        const val = minV + ((maxV - minV) * t) / ticks;
        const y = yAt(val);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(width - pad.right, y);
        ctx.stroke();

        ctx.fillStyle = "#94A3B8";
        ctx.fillText(formatCompactUSD(val), pad.left - 8, y);
      }

      // X axis labels
      ctx.textBaseline = "top";
      ctx.fillStyle = "#64748B";
      const xTicks = width < 480 ? 3 : 5;
      for (let t = 0; t < xTicks; t++) {
        const idx = Math.min(n - 1, Math.round((t / Math.max(1, xTicks - 1)) * (n - 1)));
        const x = xAt(idx);
        if (t === 0) ctx.textAlign = "left";
        else if (t === xTicks - 1) ctx.textAlign = "right";
        else ctx.textAlign = "center";
        ctx.fillText(dates[idx].slice(0, 7), x, height - 20);
      }

      // Series lines (downsample slightly if > 600 points for crisp speed)
      const step = Math.max(1, Math.floor(n / 600));
      for (const s of seriesList) {
        if (!s.data || !s.data.length) continue;
        ctx.save();
        ctx.strokeStyle = s.color;
        ctx.lineWidth = s.width || 2.2;
        if (s.dashed) ctx.setLineDash([5, 4]);
        ctx.beginPath();
        for (let i = 0; i < n; i += step) {
          const x = xAt(i);
          const y = yAt(s.data[i]);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        if ((n - 1) % step !== 0) {
          ctx.lineTo(xAt(n - 1), yAt(s.data[n - 1]));
        }
        ctx.stroke();
        ctx.restore();
      }

      // Hover crosshair
      if (hoverIdx !== null && hoverIdx >= 0 && hoverIdx < n) {
        const hx = xAt(hoverIdx);
        ctx.strokeStyle = "rgba(248, 250, 252, 0.35)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(hx, pad.top);
        ctx.lineTo(hx, pad.top + plotH);
        ctx.stroke();

        for (const s of seriesList) {
          if (!s.data || !s.data.length) continue;
          const hy = yAt(s.data[hoverIdx]);
          ctx.fillStyle = s.color;
          ctx.beginPath();
          ctx.arc(hx, hy, 4, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    render(null);

    if (!tooltipEl) return;

    function handleMove(clientX) {
      const rect = canvas.getBoundingClientRect();
      const relX = clientX - rect.left - pad.left;
      const ratio = Math.max(0, Math.min(1, relX / plotW));
      const idx = Math.round(ratio * (n - 1));
      render(idx);

      let html = `<div style="font-weight:700;margin-bottom:4px;color:#F8FAFC">${dates[idx]}</div>`;
      for (const s of seriesList) {
        if (!s.data || !s.data.length) continue;
        html += `<div style="display:flex;justify-content:space-between;gap:12px;">
          <span style="color:${s.color};">${s.label}</span>
          <span class="mono" style="font-weight:700;">${fmtUSD(s.data[idx], 0)}</span>
        </div>`;
      }
      tooltipEl.innerHTML = html;
      tooltipEl.style.display = "block";
      const tipW = tooltipEl.offsetWidth || 180;
      const hx = xAt(idx);
      const leftPos = hx + 14 + tipW > width ? Math.max(8, hx - tipW - 14) : hx + 14;
      tooltipEl.style.left = leftPos + "px";
      tooltipEl.style.top = "12px";
    }

    canvas.onmousemove = (e) => handleMove(e.clientX);
    canvas.ontouchmove = (e) => {
      if (e.touches && e.touches[0]) handleMove(e.touches[0].clientX);
    };
    canvas.onmouseleave = () => {
      render(null);
      tooltipEl.style.display = "none";
    };
    canvas.ontouchend = () => {
      render(null);
      tooltipEl.style.display = "none";
    };
  }

  /**
   * Draw a crisp 1200x630 Reddit-ready Share Result Card and trigger PNG download.
   */
  function downloadShareCardPNG(cardData) {
    const W = 1200;
    const H = 630;
    const c = document.createElement("canvas");
    c.width = W;
    c.height = H;
    const ctx = c.getContext("2d");

    // Background & subtle radial glow
    ctx.fillStyle = "#090D16";
    ctx.fillRect(0, 0, W, H);

    const g1 = ctx.createRadialGradient(180, 80, 10, 180, 80, 480);
    g1.addColorStop(0, "rgba(16, 185, 129, 0.16)");
    g1.addColorStop(1, "rgba(9, 13, 22, 0)");
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, W, H);

    // Outer border card
    ctx.strokeStyle = "#1F2937";
    ctx.lineWidth = 2;
    ctx.strokeRect(24, 24, W - 48, H - 48);

    // Header brand + meta
    ctx.fillStyle = "#10B981";
    ctx.font = "800 22px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText("NAVTruth", 52, 68);

    ctx.fillStyle = "#94A3B8";
    ctx.font = "600 18px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText("HIGH-YIELD ETF REALITY CHECK", 168, 68);

    ctx.textAlign = "right";
    ctx.fillStyle = "#94A3B8";
    ctx.font = "600 17px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(cardData.metaBadge || "", W - 52, 68);
    ctx.textAlign = "left";

    // Big Title
    ctx.fillStyle = "#F8FAFC";
    ctx.font = "800 42px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText(cardData.headline, 52, 126);

    ctx.fillStyle = "#94A3B8";
    ctx.font = "500 19px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText(cardData.subline, 52, 158);

    // 3 KPI Boxes
    const boxes = cardData.kpis.slice(0, 3);
    const boxW = 348;
    const boxGap = 26;
    const boxY = 185;
    const boxH = 122;

    boxes.forEach((b, idx) => {
      const bx = 52 + idx * (boxW + boxGap);
      ctx.fillStyle = "#111827";
      ctx.fillRect(bx, boxY, boxW, boxH);
      ctx.strokeStyle = "#1F2937";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(bx, boxY, boxW, boxH);

      // Top accent bar
      ctx.fillStyle = b.color;
      ctx.fillRect(bx, boxY, boxW, 4);

      ctx.fillStyle = "#94A3B8";
      ctx.font = "700 14px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
      ctx.fillText(b.label.toUpperCase(), bx + 18, boxY + 30);

      ctx.fillStyle = b.color;
      ctx.font = "800 34px ui-monospace, SFMono-Regular, monospace";
      ctx.fillText(b.value, bx + 18, boxY + 74);

      ctx.fillStyle = "#CBD5E1";
      ctx.font = "500 15px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
      ctx.fillText(b.sub || "", bx + 18, boxY + 102);
    });

    // Sparkline Box
    const spX = 52;
    const spY = 326;
    const spW = W - 104;
    const spH = 152;
    ctx.fillStyle = "#0D1320";
    ctx.fillRect(spX, spY, spW, spH);
    ctx.strokeStyle = "#1F2937";
    ctx.strokeRect(spX, spY, spW, spH);

    if (cardData.sparkSeries && cardData.sparkSeries.length) {
      let sMin = Infinity;
      let sMax = -Infinity;
      for (const s of cardData.sparkSeries) {
        for (const v of s.data) {
          if (v < sMin) sMin = v;
          if (v > sMax) sMax = v;
        }
      }
      if (sMax === sMin) { sMin *= 0.9; sMax *= 1.1; }
      const padS = 16;
      for (const s of cardData.sparkSeries) {
        const arr = s.data;
        const len = arr.length;
        if (len < 2) continue;
        const step = Math.max(1, Math.floor(len / 240));
        ctx.save();
        ctx.strokeStyle = s.color;
        ctx.lineWidth = 3;
        if (s.dashed) ctx.setLineDash([6, 4]);
        ctx.beginPath();
        for (let i = 0; i < len; i += step) {
          const x = spX + padS + (i / (len - 1)) * (spW - padS * 2);
          const y = spY + spH - padS - ((arr[i] - sMin) / (sMax - sMin)) * (spH - padS * 2);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.lineTo(
          spX + spW - padS,
          spY + spH - padS - ((arr[len - 1] - sMin) / (sMax - sMin)) * (spH - padS * 2)
        );
        ctx.stroke();
        ctx.restore();
      }
      // Inline mini legend inside sparkline box
      let lx = spX + 18;
      ctx.font = "700 13px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
      for (const s of cardData.sparkSeries) {
        ctx.fillStyle = s.color;
        ctx.fillRect(lx, spY + 12, 10, 10);
        ctx.fillStyle = "#CBD5E1";
        ctx.fillText(s.label, lx + 16, spY + 21);
        lx += ctx.measureText(s.label).width + 38;
      }
    }

    // House Money / Bottom Verdict Bar
    ctx.fillStyle = "#E2E8F0";
    ctx.font = "700 18px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText(cardData.verdict || "", 52, 514);

    // Progress bar for House Money (if provided)
    if (typeof cardData.houseMoneyPct === "number") {
      const barX = 52;
      const barY = 532;
      const barW = W - 104;
      const barH = 14;
      ctx.fillStyle = "#161F31";
      ctx.fillRect(barX, barY, barW, barH);
      const ratio = Math.max(0, Math.min(1, cardData.houseMoneyPct / 100));
      ctx.fillStyle = cardData.houseMoneyPct >= 100 ? "#10B981" : "#F59E0B";
      ctx.fillRect(barX, barY, barW * ratio, barH);
    }

    // Footer + NAVTruth.com Watermark
    ctx.fillStyle = "#64748B";
    ctx.font = "500 14px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText("Split-adjusted NAV & Dividends (Yahoo Finance). Educational simulation only.", 52, 584);

    ctx.textAlign = "right";
    ctx.fillStyle = "#38BDF8";
    ctx.font = "800 20px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.fillText("NAVTruth.com", W - 52, 584);

    const link = document.createElement("a");
    link.download = cardData.filename || "NAVTruth-Result.png";
    link.href = c.toDataURL("image/png");
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  /**
   * Early Bird $9 Waitlist Form Handler (supports 1-line endpoint swap via config/site.json).
   */
  function initWaitlistForm(formEl, sourcePage) {
    if (!formEl) return;
    const emailInput = formEl.querySelector('input[type="email"]');
    const countSelect = formEl.querySelector('select[name="holdings"]');
    const msgEl = formEl.querySelector(".waitlist-msg");
    const submitBtn = formEl.querySelector('button[type="submit"]');
    const cfg = global.NAVTRUTH_CONFIG || {};
    const endpoint = (cfg.waitlistEndpoint || "").trim();

    formEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = (emailInput ? emailInput.value : "").trim();
      if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        if (msgEl) {
          msgEl.className = "waitlist-msg err";
          msgEl.textContent = "Please enter a valid email address.";
        }
        return;
      }

      const tickerEl = document.getElementById("tickerSelect");
      const currentTicker = tickerEl
        ? tickerEl.value
        : (global.COMPARE_PAIR ? `${global.COMPARE_PAIR.a} vs ${global.COMPARE_PAIR.b}` : "");

      const payload = {
        email,
        ticker: currentTicker,
        pageUrl: window.location.href,
        holdings: countSelect ? countSelect.value : "unspecified",
        source: sourcePage || window.location.pathname,
        submittedAt: new Date().toISOString()
      };

      if (submitBtn) submitBtn.disabled = true;

      try {
        if (endpoint) {
          const isAppsScript = endpoint.indexOf("script.google.com") !== -1;
          const resp = await fetch(endpoint, {
            method: "POST",
            headers: {
              "Content-Type": isAppsScript ? "text/plain;charset=utf-8" : "application/json"
            },
            redirect: "follow",
            body: JSON.stringify(payload)
          });
          if (!resp.ok) throw new Error("Server returned " + resp.status);
          const jsonRes = await resp.json().catch(() => ({ ok: true }));
          if (jsonRes && jsonRes.ok === false) {
            throw new Error(jsonRes.error || "Apps Script returned error");
          }
        } else {
          const existing = JSON.parse(localStorage.getItem("navtruth_waitlist_v1") || "[]");
          existing.push(payload);
          localStorage.setItem("navtruth_waitlist_v1", JSON.stringify(existing));
        }
        if (msgEl) {
          msgEl.className = "waitlist-msg ok";
          msgEl.textContent = `Spot reserved for ${email}! You're locked in for the Early Bird $9 Google Sheet Tracker launch.`;
        }
        if (emailInput) emailInput.value = "";
      } catch (err) {
        if (msgEl) {
          msgEl.className = "waitlist-msg err";
          msgEl.textContent = "Could not submit right now. Please try again in a moment.";
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

  global.NAVTruthEngine = {
    fmtUSD,
    fmtPct,
    runBacktest,
    runForwardProjection,
    drawInteractiveChart,
    downloadShareCardPNG,
    initWaitlistForm
  };
})(window);
