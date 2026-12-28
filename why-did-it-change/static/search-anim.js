/* F4: Staged Search charger, PCB trace-flow trigger, halo, and dark toast controller.
 * Exposes window.__kpiSearchAnim so F5 plugs real /api/validate, /api/analyze, /api/narrate calls right in.
 */

(function () {
  const hub = document.querySelector(".card-hub");
  const searchBtn = document.getElementById("btn-search");
  const searchLabel = searchBtn ? searchBtn.querySelector(".search-circle__label") : null;
  const ringFill = document.getElementById("search-ring-fill");
  const liquidFill = document.getElementById("search-circle-liquid");
  const burstEl = document.getElementById("search-burst");
  const toast = document.getElementById("dark-toast");
  const toastIcon = document.getElementById("toast-icon");
  const toastTitle = document.getElementById("toast-title");
  const toastSub = document.getElementById("toast-sub");
  const toastBar = document.getElementById("toast-bar");
  const toastFill = document.getElementById("toast-fill");
  const toastPct = document.getElementById("toast-pct");
  const toastCancel = document.getElementById("toast-cancel");
  const toastView = document.getElementById("toast-view");
  const toastClose = document.getElementById("toast-close");
  const resultsEl = document.getElementById("results-section");

  const RING_CIRCUMFERENCE = 314;
  const ICON_BOLT =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true"><path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z"/></svg>';
  const ICON_CHECK =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>';
  const ICON_ERROR =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>';

  let activeRun = 0;
  let customHandler = null;

  const SPARK_COLORS = ["#38bdf8", "#60a5fa", "#2563eb", "#e0f2fe", "#a5b4fc", "#fde68a"];

  function setProgress(pct) {
    const clamped = Math.max(0, Math.min(100, pct));
    if (ringFill) {
      const offset = RING_CIRCUMFERENCE * (1 - clamped / 100);
      ringFill.style.strokeDashoffset = `${offset.toFixed(1)}`;
    }
    if (liquidFill) {
      liquidFill.style.height = `${clamped}%`;
    }
    if (toastFill) toastFill.style.width = `${clamped}%`;
    if (toastPct) toastPct.textContent = `${Math.round(clamped)}%...`;
    if (searchLabel) {
      searchLabel.textContent = clamped > 0 && clamped < 100 ? `${Math.round(clamped)}%` : "Explain change";
    }
  }

  function triggerMiniExplosion() {
    if (!burstEl) return;
    burstEl.innerHTML = "";

    // Two expanding shockwave rings so the pop is unmistakable around the 130px button.
    const ringInner = document.createElement("span");
    ringInner.className = "search-burst-ring";
    const ringOuter = document.createElement("span");
    ringOuter.className = "search-burst-ring search-burst-ring--outer";
    burstEl.append(ringInner, ringOuter);

    const count = 26;
    for (let i = 0; i < count; i++) {
      const spark = document.createElement("span");
      const isStar = i % 3 === 0;
      spark.className = isStar ? "search-spark search-spark--star" : "search-spark";
      const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.22;
      const dist = 112 + Math.random() * 96;
      const size = isStar ? 12 + Math.random() * 8 : 9 + Math.random() * 8;
      spark.style.setProperty("--dx", `${(Math.cos(angle) * dist).toFixed(1)}px`);
      spark.style.setProperty("--dy", `${(Math.sin(angle) * dist).toFixed(1)}px`);
      spark.style.setProperty("--spark-size", `${size.toFixed(1)}px`);
      spark.style.setProperty("--spark-color", SPARK_COLORS[i % SPARK_COLORS.length]);
      burstEl.appendChild(spark);
    }
    setTimeout(() => {
      if (burstEl) burstEl.innerHTML = "";
    }, 980);
  }

  function openToast({ mode = "running", title, sub, pct = 0 }) {
    if (!toast) return;
    toast.classList.remove("is-done", "is-error");
    if (mode === "done") toast.classList.add("is-done");
    if (mode === "error") toast.classList.add("is-error");
    toast.classList.add("is-open");

    if (toastIcon) {
      toastIcon.innerHTML = mode === "done" ? ICON_CHECK : mode === "error" ? ICON_ERROR : ICON_BOLT;
    }
    if (toastTitle) toastTitle.textContent = title;
    if (toastSub) toastSub.textContent = sub;
    if (toastBar) toastBar.style.display = mode === "done" ? "none" : "block";
    if (toastPct) toastPct.style.display = mode === "done" ? "none" : "block";
    if (toastCancel) toastCancel.style.display = mode === "running" ? "inline-block" : "none";
    if (toastView) toastView.style.display = mode === "done" ? "inline-block" : "none";
    setProgress(pct);
  }

  function closeToast() {
    if (toast) toast.classList.remove("is-open");
  }

  function resetVisuals() {
    if (hub) hub.classList.remove("is-charging");
    if (searchBtn) searchBtn.classList.remove("is-charging");
    setProgress(0);
  }

  function start() {
    activeRun += 1;
    if (hub) hub.classList.add("is-charging");
    if (searchBtn) {
      searchBtn.classList.remove("is-complete");
      searchBtn.classList.add("is-charging");
    }
    openToast({
      mode: "running",
      title: "Checking files...",
      sub: "Validating CSV columns and period data.",
      pct: 25,
    });
    return activeRun;
  }

  function setStage(runId, pct, title, sub) {
    if (runId !== activeRun) return;
    openToast({ mode: "running", title, sub, pct });
  }

  function complete(runId, subText) {
    if (runId !== activeRun) return;
    setProgress(100);
    if (hub) hub.classList.remove("is-charging");
    if (searchBtn) {
      searchBtn.classList.remove("is-charging");
      searchBtn.classList.add("is-complete");
      setTimeout(() => {
        searchBtn.classList.remove("is-complete");
        if (liquidFill) liquidFill.style.height = "0%";
      }, 900);
    }
    triggerMiniExplosion();
    openToast({
      mode: "done",
      title: "Analysis Complete",
      sub: subText || "Chart and verified summary are ready below.",
      pct: 100,
    });
    if (searchLabel) searchLabel.textContent = "Explain change";
  }

  function fail(runId, message) {
    if (runId !== activeRun) return;
    resetVisuals();
    openToast({
      mode: "error",
      title: "Could not complete analysis",
      sub: message || "Check your CSV files and try again.",
      pct: 0,
    });
  }

  function cancel() {
    activeRun += 1;
    resetVisuals();
    closeToast();
  }

  function runPreviewDemo() {
    const runId = start();
    setTimeout(() => setStage(runId, 62, "Calculating KPIs...", "Running SQLite & bridge math."), 700);
    setTimeout(() => setStage(runId, 88, "Writing summary...", "Verifying numbers against source data."), 1450);
    setTimeout(() => complete(runId, "Preview animation complete (live API connects in F5)."), 2250);
  }

  if (searchBtn) {
    searchBtn.addEventListener("click", () => {
      if (searchBtn.disabled) return;
      if (typeof customHandler === "function") {
        customHandler();
      } else {
        runPreviewDemo();
      }
    });
  }

  if (toastCancel) toastCancel.addEventListener("click", cancel);
  if (toastClose) toastClose.addEventListener("click", closeToast);
  if (toastView && resultsEl) {
    toastView.addEventListener("click", () => {
      resultsEl.scrollIntoView({ behavior: "smooth", block: "start" });
      closeToast();
    });
  }

  window.__kpiSearchAnim = {
    start,
    setStage,
    complete,
    fail,
    cancel,
    setHandler(fn) {
      customHandler = fn;
    },
    isCurrent(runId) {
      return runId === activeRun;
    },
  };
})();
