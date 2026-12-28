/*
From Uiverse.io by whoisyourdeadie - https://uiverse.io/whoisyourdeadie/foolish-rabbit-13
MIT License, Copyright (c) whoisyourdeadie (daria)
Adapted: JS-generated faint columns using digits 0-9, + - × ÷ =, and small working sums only.
*/

(function () {
  const kpiMap = JSON.parse(document.getElementById("kpi-data").textContent);
  const body = document.body;
  const listEl = document.getElementById("kpi-list");
  const counterEl = document.getElementById("kpi-counter");
  const radios = document.querySelectorAll('input[name="business"]');
  const rainEl = document.getElementById("digit-rain");
  const followerEl = document.getElementById("cursor-follower");

  const CURSOR_MAP = {
    d2c: "/static/cursors/briefcase.svg",
    fashion: "/static/cursors/tshirt.svg",
    makeup: "/static/cursors/lipstick.svg",
    skincare: "/static/cursors/sunscreen.svg",
  };

  const REDUCE_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const HAS_FINE_POINTER = window.matchMedia("(pointer: fine)").matches;

  // --- 1. Scattered faint calculator numbers & small working sums (no strict columns) ---
  const TOKENS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "+", "−", "×", "÷", "="];
  const SUMS = ["12+8=20", "7×4=28", "18−5=13", "24÷6=4", "9+6=15", "3×9=27", "40−12=28", "15÷3=5"];

  function buildDigitRain() {
    if (!rainEl) return;
    rainEl.innerHTML = "";
    // Fixed, evenly spaced edge columns strictly in the outer left & right margins.
    const leftTokens = ["7", "+", "4", "−", "2", "×", "9", "="];
    const rightTokens = ["3", "÷", "8", "+", "5", "−", "6", "1"];
    const rows = [6, 18, 30, 42, 54, 66, 78, 90];

    function addEdgeSymbol(token, side, rowIdx, topPct) {
      const el = document.createElement("span");
      el.className = "ui-digit-item";
      el.textContent = token;
      // Place strictly outside the centered 1200px content area.
      if (side === "left") {
        el.style.left = rowIdx % 2 === 0 ? "1.6%" : "4.2%";
      } else {
        el.style.right = rowIdx % 2 === 0 ? "1.6%" : "4.2%";
        el.style.left = "auto";
      }
      el.style.top = `${topPct}%`;
      el.style.fontSize = rowIdx % 2 === 0 ? "22px" : "18px";
      el.style.animationDelay = `${(rowIdx * 0.7).toFixed(1)}s`;
      rainEl.appendChild(el);
    }

    rows.forEach((topPct, i) => {
      addEdgeSymbol(leftTokens[i % leftTokens.length], "left", i, topPct);
      addEdgeSymbol(rightTokens[i % rightTokens.length], "right", i, topPct);
    });
  }

  // --- 2. Smooth 32px pointer follower icon (desktop/fine pointer only, disabled on reduce motion) ---
  let fx = -100, fy = -100, tx = -100, ty = -100, rafId = null;

  function tickFollower() {
    fx += (tx - fx) * 0.22;
    fy += (ty - fy) * 0.22;
    followerEl.style.transform = `translate3d(${fx + 14}px, ${fy + 14}px, 0)`;
    rafId = requestAnimationFrame(tickFollower);
  }

  if (followerEl && HAS_FINE_POINTER && !REDUCE_MOTION) {
    document.addEventListener("pointermove", (e) => {
      tx = e.clientX;
      ty = e.clientY;
    }, { passive: true });
    tickFollower();
  }

  function applyTheme(themeId) {
    body.setAttribute("data-theme", themeId);
    buildDigitRain();
    const icon = CURSOR_MAP[themeId];
    if (followerEl && icon && HAS_FINE_POINTER && !REDUCE_MOTION) {
      followerEl.innerHTML = `<img src="${icon}" alt="" width="32" height="32" />`;
      followerEl.classList.add("is-visible");
    } else if (followerEl) {
      followerEl.classList.remove("is-visible");
    }
  }

  // --- 3. KPI checklist (light glitch checkboxes) + live form checks ---
  const searchBtn = document.getElementById("btn-search");
  const searchHint = document.getElementById("search-hint");
  const uploadStatus = document.getElementById("upload-status");
  const fileAInput = document.getElementById("file-period-a");
  const fileBInput = document.getElementById("file-period-b");
  const sampleBtn = document.getElementById("btn-sample");
  const downloadBtn = document.getElementById("btn-download-sample");

  const state = {
    business: null,
    useSample: false,
    fileA: null,
    fileB: null,
  };

  function getSelectedKpis() {
    return Array.from(listEl.querySelectorAll('input[type="checkbox"]:checked')).map((el) => el.value);
  }

  function updateFormState() {
    const kpiCount = getSelectedKpis().length;
    counterEl.textContent = `${kpiCount} selected · need 5–8`;
    const missing = [];
    if (!state.business) missing.push("business");
    if (kpiCount < 5 || kpiCount > 8) missing.push(`5–8 KPIs (currently ${kpiCount})`);
    const hasData = state.useSample || (state.fileA && state.fileB);
    if (!hasData) missing.push("data (upload two CSVs or try sample data)");

    const ready = missing.length === 0;
    searchBtn.disabled = !ready;
    searchHint.textContent = ready
      ? "Ready! Click Explain change to validate, decompose, and summarize."
      : `Missing: ${missing.join(", ")}.`;
  }

  function renderKpis(businessId) {
    const kpis = kpiMap[businessId] || [];
    listEl.innerHTML = "";
    kpis.forEach((kpi, idx) => {
      const label = document.createElement("label");
      label.className = "ui-kpi-check";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = kpi;
      input.checked = idx < 6;
      input.addEventListener("change", updateFormState);
      const span = document.createElement("span");
      span.className = "ui-kpi-check__label";
      span.textContent = kpi;
      label.append(input, span);
      listEl.appendChild(label);
    });
    updateFormState();
  }

  radios.forEach((radio) => {
    radio.addEventListener("change", () => {
      state.business = radio.value;
      applyTheme(radio.value);
      renderKpis(radio.value);
    });
  });

  const dropA = document.getElementById("drop-period-a");
  const dropB = document.getElementById("drop-period-b");
  const hintA = document.getElementById("hint-period-a");
  const hintB = document.getElementById("hint-period-b");

  function syncDropZone(zone, hint, file) {
    if (!zone || !hint) return;
    if (file) {
      zone.classList.add("has-file");
      hint.textContent = file.name;
    } else {
      zone.classList.remove("has-file");
      hint.textContent = "Drop CSV or click to browse";
    }
  }

  function wireDragHighlight(zone) {
    if (!zone) return;
    ["dragenter", "dragover"].forEach((ev) =>
      zone.addEventListener(ev, () => zone.classList.add("is-dragover"))
    );
    ["dragleave", "drop"].forEach((ev) =>
      zone.addEventListener(ev, () => zone.classList.remove("is-dragover"))
    );
  }
  wireDragHighlight(dropA);
  wireDragHighlight(dropB);

  if (fileAInput) {
    fileAInput.addEventListener("change", () => {
      state.fileA = fileAInput.files[0] || null;
      state.useSample = false;
      syncDropZone(dropA, hintA, state.fileA);
      uploadStatus.textContent = state.fileA && state.fileB
        ? `Ready: ${state.fileA.name} vs ${state.fileB.name}`
        : state.fileA
          ? `Period A: ${state.fileA.name} (add Period B)`
          : "No files uploaded yet";
      updateFormState();
    });
  }

  if (fileBInput) {
    fileBInput.addEventListener("change", () => {
      state.fileB = fileBInput.files[0] || null;
      state.useSample = false;
      syncDropZone(dropB, hintB, state.fileB);
      uploadStatus.textContent = state.fileA && state.fileB
        ? `Ready: ${state.fileA.name} vs ${state.fileB.name}`
        : state.fileB
          ? `Period B: ${state.fileB.name} (add Period A)`
          : "No files uploaded yet";
      updateFormState();
    });
  }

  if (sampleBtn) {
    sampleBtn.addEventListener("click", () => {
      state.useSample = true;
      state.fileA = null;
      state.fileB = null;
      if (fileAInput) fileAInput.value = "";
      if (fileBInput) fileBInput.value = "";
      syncDropZone(dropA, hintA, null);
      syncDropZone(dropB, hintB, null);
      uploadStatus.textContent = "Using SYNTHETIC sample pair (Sep vs Oct 2026)";
      updateFormState();
    });
  }

  if (downloadBtn) {
    downloadBtn.addEventListener("click", () => {
      // Wired to /api/sample-download in F5.
      window.location.href = "/api/sample-download";
    });
  }

  // Expose state helper for F4/F5.
  window.__kpiAppState = { state, getSelectedKpis, updateFormState };

  updateFormState();
  buildDigitRain();
  window.addEventListener("resize", () => {
    clearTimeout(window.__rainResize);
    window.__rainResize = setTimeout(buildDigitRain, 250);
  });
})();
