/* F5: Wire the staged SEARCH charger to real Flask endpoints (/api/validate, /api/analyze, /api/narrate). */

(function () {
  const anim = window.__kpiSearchAnim;
  const appState = window.__kpiAppState;
  if (!anim || !appState) return;

  const tabsEl = document.getElementById("chart-tabs");
  const chartStage = document.getElementById("chart-stage");
  const aiBody = document.getElementById("ai-body");
  const badgeEl = document.getElementById("verified-badge");
  const inspectContent = document.getElementById("inspect-content");
  const resultsEl = document.getElementById("results-section");

  let activeToken = null;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function renderAiSummary(data) {
    const lines = (data.text || "")
      .split(/\n+/)
      .map((s) => s.replace(/^[-•*]\s*/, "").trim())
      .filter(Boolean);
    aiBody.innerHTML = "";
    const ul = document.createElement("ul");
    ul.className = "ai-lines";
    lines.forEach((ln) => {
      const li = document.createElement("li");
      li.textContent = ln;
      ul.appendChild(li);
    });
    aiBody.appendChild(ul);
    badgeEl.textContent = data.badge || "Verified";
    badgeEl.className = data.passed
      ? "verified-badge verified-badge--ok"
      : "verified-badge verified-badge--warn";
  }

  function renderChart(analysis) {
    chartStage.innerHTML = "";
    if (!analysis.chart_json) {
      chartStage.innerHTML = '<p class="stage-placeholder">No chart available for this KPI with the current data.</p>';
      return;
    }
    const plotDiv = document.createElement("div");
    plotDiv.style.width = "100%";
    plotDiv.style.height = "380px";
    chartStage.appendChild(plotDiv);

    if (window.Plotly) {
      const baseLayout = analysis.chart_json.layout || {};
      const isWaterfall = analysis.chart_type === "waterfall";
      const layout = Object.assign({}, baseLayout, {
        autosize: true,
        height: 390,
        font: Object.assign({}, baseLayout.font, {
          family: '"DM Sans", system-ui, sans-serif',
        }),
        title: typeof baseLayout.title === "string"
          ? { text: baseLayout.title, font: { family: '"DM Sans", system-ui, sans-serif' } }
          : Object.assign({}, baseLayout.title, {
              font: Object.assign({}, baseLayout.title && baseLayout.title.font, {
                family: '"DM Sans", system-ui, sans-serif',
              }),
            }),
        margin: isWaterfall
          ? { t: 54, b: 68, l: 74, r: 36 }
          : { t: 54, b: 56, l: 112, r: 44 },
        xaxis: Object.assign(
          {},
          baseLayout.xaxis,
          isWaterfall ? { type: "category", automargin: true } : { automargin: true },
          {
            tickfont: { family: '"DM Sans", system-ui, sans-serif' },
            titlefont: { family: '"DM Sans", system-ui, sans-serif' },
          }
        ),
        yaxis: Object.assign({}, baseLayout.yaxis, {
          automargin: true,
          tickfont: { family: '"DM Sans", system-ui, sans-serif' },
          titlefont: { family: '"DM Sans", system-ui, sans-serif' },
        }),
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(255,255,255,0.65)",
      });
      window.Plotly.newPlot(plotDiv, analysis.chart_json.data, layout, {
        responsive: true,
        displayModeBar: false,
      });
    } else {
      chartStage.innerHTML = '<p class="stage-placeholder">Plotly library failed to load (check internet connection). Numbers are shown in Inspect SQL &amp; Math below.</p>';
    }
  }

  function renderInspectDrawer(analysis) {
    const parts = [];
    parts.push(`<p class="card__meta">Data source: ${analysis.data_label}</p>`);

    // Selected KPI comparison table
    if (analysis.summary && analysis.summary.length) {
      const rows = analysis.summary
        .map(
          (r) =>
            `<tr><td>${r.KPI}</td><td>${r["Period A"] ?? "—"}</td><td>${r["Period B"] ?? "—"}</td><td>${r["Change (% / pp)"] ?? "—"} ${r.Unit}</td></tr>`
        )
        .join("");
      parts.push(
        `<h3 class="inspect-heading">KPI Comparison</h3>
         <div class="inspect-table-wrap"><table class="inspect-table"><thead><tr><th>KPI</th><th>Period A</th><th>Period B</th><th>Change</th></tr></thead><tbody>${rows}</tbody></table></div>`
      );
    }

    // Ranked drivers & residual
    if (analysis.bridge && analysis.bridge.drivers && analysis.bridge.drivers.length) {
      const drows = analysis.bridge.drivers
        .map(
          (d) =>
            `<tr><td>${d.driver}</td><td>${d.impact}</td><td>${d.pct_of_change ?? "n/a"}%</td></tr>`
        )
        .join("");
      parts.push(
        `<h3 class="inspect-heading">Ranked Drivers (${analysis.bridge.kpi}) · Residual: ${analysis.bridge.residual}</h3>
         <div class="inspect-table-wrap"><table class="inspect-table"><thead><tr><th>Driver</th><th>Impact</th><th>% of Change</th></tr></thead><tbody>${drows}</tbody></table></div>`
      );
    }

    // SQL query preview
    if (analysis.sql_query) {
      parts.push(
        `<h3 class="inspect-heading">SQL Query (<code>sql/kpi_queries.sql</code>)</h3>
         <pre class="sql-block"><code>${analysis.sql_query.replace(/</g, "&lt;")}</code></pre>`
      );
    }
    inspectContent.innerHTML = parts.join("");
  }

  function renderTabs(analysis) {
    tabsEl.innerHTML = "";
    analysis.kpis.forEach((kpi) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "kpi-tab" + (kpi === analysis.chart_kpi ? " is-active" : "");
      btn.setAttribute("aria-selected", kpi === analysis.chart_kpi ? "true" : "false");
      btn.textContent = kpi;
      btn.addEventListener("click", () => switchChartKpi(kpi));
      tabsEl.appendChild(btn);
    });
  }

  async function switchChartKpi(kpi) {
    if (!activeToken) return;
    try {
      const aResp = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: activeToken, chart_kpi: kpi }),
      });
      const analysis = await aResp.json();
      if (!analysis.ok) return;
      renderTabs(analysis);
      renderChart(analysis);
      renderInspectDrawer(analysis);

      const nResp = await fetch("/api/narrate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: activeToken }),
      });
      const narr = await nResp.json();
      if (narr.ok) renderAiSummary(narr);
    } catch (err) {
      console.error(err);
    }
  }

  async function runFullAnalysis() {
    const runId = anim.start();
    const startTs = Date.now();
    const st = appState.state;
    const kpis = appState.getSelectedKpis();

    try {
      // Stage 1: Validate files / load sample pair
      const fd = new FormData();
      fd.append("business", st.business || "");
      fd.append("kpis", JSON.stringify(kpis));
      fd.append("use_sample", st.useSample ? "true" : "false");
      if (!st.useSample && st.fileA && st.fileB) {
        fd.append("file_a", st.fileA);
        fd.append("file_b", st.fileB);
      }

      const vResp = await fetch("/api/validate", { method: "POST", body: fd });
      const vData = await vResp.json();
      if (!vResp.ok || !vData.ok) {
        anim.fail(runId, vData.error || "File validation failed.");
        return;
      }
      if (!anim.isCurrent(runId)) return;
      activeToken = vData.token;

      // Stage 2: Calculate KPIs & build Plotly JSON
      anim.setStage(runId, 58, "Calculating KPIs...", "Running SQLite & bridge math.");
      const aResp = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: activeToken, chart_kpi: kpis[0] }),
      });
      const analysis = await aResp.json();
      if (!aResp.ok || !analysis.ok) {
        anim.fail(runId, analysis.error || "Analysis failed.");
        return;
      }
      if (!anim.isCurrent(runId)) return;

      // Stage 3: Narrate & verify numbers (holds below 100% until results arrive)
      anim.setStage(runId, 88, "Writing summary...", "Verifying every number against Python output.");
      const nResp = await fetch("/api/narrate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: activeToken }),
      });
      const narr = await nResp.json();
      if (!nResp.ok || !narr.ok) {
        anim.fail(runId, narr.error || "Summary generation failed.");
        return;
      }
      if (!anim.isCurrent(runId)) return;

      // Smoothly pace total effect to ~2.1s when the server replies very quickly.
      const elapsed = Date.now() - startTs;
      if (elapsed < 2000) await sleep(2000 - elapsed);
      if (!anim.isCurrent(runId)) return;

      renderTabs(analysis);
      renderChart(analysis);
      renderAiSummary(narr);
      renderInspectDrawer(analysis);
      anim.complete(runId, "Chart and verified summary are ready below.");
      if (resultsEl) {
        resultsEl.classList.remove("is-ready");
        // Give the mini explosion ~520ms to shine clearly before the cards drop down.
        await sleep(520);
        if (!anim.isCurrent(runId)) return;
        resultsEl.classList.add("is-ready");
        // Gently bring results into view only after they begin landing.
        setTimeout(() => {
          resultsEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }, 420);
      }
    } catch (err) {
      anim.fail(runId, "Network error talking to the server. Is Flask running?");
    }
  }

  anim.setHandler(runFullAnalysis);
})();
