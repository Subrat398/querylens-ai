const appState = {
  overview: null,
  chatHistory: [],
  chartInstances: {},
  inlineCharts: [],
  maxRetries: 2,
  apiKeyOverride: "",
  chatCounter: 0,
};

const TAB_TITLES = {
  overview: "Executive Overview",
  studio: "SQL Studio & Schema",
  data: "Data Sources (CSV)",
  audit: "Security & Audit Logs",
};

function escapeHtml(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function formatMoney(num) {
  const n = Number(num);
  if (Number.isNaN(n)) return escapeHtml(num);
  return "$" + n.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function switchTab(tabId) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-item, .tab-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });
  const target = document.getElementById(`tab-${tabId}`);
  if (target) target.classList.add("active");
  document.getElementById("active-page-title").textContent = TAB_TITLES[tabId] || "QueryLens AI";
}

document.querySelectorAll(".nav-item, .tab-pill").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

/* Floating Chatbot Toggle & Controls */
function toggleChat(forceOpen = null) {
  const widget = document.getElementById("chat-widget");
  const launcher = document.getElementById("chat-launcher");
  const willOpen = forceOpen !== null ? forceOpen : !widget.classList.contains("open");
  widget.classList.toggle("open", willOpen);
  launcher.style.display = willOpen ? "none" : "inline-flex";
  if (willOpen) {
    setTimeout(() => document.getElementById("chat-input").focus(), 100);
  }
}

document.getElementById("chat-launcher").addEventListener("click", () => toggleChat(true));
document.getElementById("open-chat-sidebar-btn").addEventListener("click", () => toggleChat(true));
document.getElementById("chat-close-btn").addEventListener("click", () => toggleChat(false));
document.getElementById("chat-expand-btn").addEventListener("click", () => {
  document.getElementById("chat-widget").classList.toggle("expanded");
});

document.getElementById("chat-clear-btn").addEventListener("click", () => {
  appState.chatHistory = [];
  const body = document.getElementById("chat-body");
  const firstCard = body.firstElementChild;
  body.innerHTML = "";
  if (firstCard) body.appendChild(firstCard);
});

document.getElementById("chat-model-select").addEventListener("change", (e) => {
  document.getElementById("active-model-pill").textContent = `◈ ${e.target.value}`;
});

/* Settings Modal */
document.getElementById("open-settings-btn").addEventListener("click", () => {
  document.getElementById("settings-modal").classList.add("open");
});
document.getElementById("close-settings-btn").addEventListener("click", () => {
  document.getElementById("settings-modal").classList.remove("open");
});
document.getElementById("save-settings-btn").addEventListener("click", () => {
  appState.apiKeyOverride = document.getElementById("settings-api-key").value.trim();
  const r = parseInt(document.getElementById("settings-retries").value, 10);
  appState.maxRetries = Number.isNaN(r) ? 2 : Math.max(0, Math.min(3, r));
  document.getElementById("settings-modal").classList.remove("open");
});

/* Load Overview & Charts */
async function loadOverview() {
  const res = await fetch("/api/overview");
  const data = await res.json();
  appState.overview = data;

  const statusPill = document.getElementById("api-status-pill");
  if (data.api_key_configured || appState.apiKeyOverride) {
    statusPill.className = "status-badge green";
    statusPill.innerHTML = '<span class="pulse-dot"></span> Gemini Connected';
  } else {
    statusPill.className = "status-badge red";
    statusPill.innerHTML = '● Missing API Key';
  }
  document.getElementById("active-dataset-pill").textContent = `🗄 ${data.dataset_label}`;

  // KPI Grid
  const kpiGrid = document.getElementById("kpi-grid");
  kpiGrid.innerHTML = (data.kpis || [])
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label">${escapeHtml(k.label)}</div>
        <div class="kpi-value">${escapeHtml(k.value)}</div>
        <div class="kpi-sub">${escapeHtml(k.sub)}</div>
      </div>`
    )
    .join("");

  // Sidebar Schema List & Studio Schema Tree
  document.getElementById("sidebar-schema-list").innerHTML = (data.tables || [])
    .map(
      (t) => `
      <div class="schema-mini-item">
        <span class="schema-mini-name">${escapeHtml(t.name)}</span>
        <span class="schema-mini-meta">${t.rows} rows · ${t.columns.length} cols</span>
      </div>`
    )
    .join("");

  document.getElementById("studio-schema-tree").innerHTML = (data.tables || [])
    .map(
      (t) => `
      <div style="margin-bottom:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <strong class="mono" style="color:#a5b4fc;font-size:13px;">${escapeHtml(t.name)}</strong>
          <span class="mini-pill">${t.rows} rows</span>
        </div>
        ${t.columns
          .map(
            ([col, typ]) => `
            <div style="display:flex;justify-content:space-between;font-size:12px;padding:3px 6px;border-radius:6px;background:rgba(19,28,49,0.5);margin-bottom:3px;">
              <span class="mono" style="color:#e2e8f0;">${escapeHtml(col)}</span>
              <span style="color:var(--text-muted);">${escapeHtml(typ)}</span>
            </div>`
          )
          .join("")}
      </div>`
    )
    .join("");

  // Data Tab Previews
  const previewBlocks = Object.entries(data.previews || {}).map(
    ([name, tbl]) => `
    <div style="margin-bottom:14px;">
      <div class="mono" style="font-size:12.5px;font-weight:700;color:#a5b4fc;margin-bottom:6px;">${escapeHtml(name)}</div>
      ${renderHtmlTable(tbl.columns, tbl.rows)}
    </div>`
  );
  document.getElementById("data-tab-previews").innerHTML = previewBlocks.join("");

  // Audit Tab
  document.getElementById("audit-schema-ddl").textContent = data.schema_context || "";
  renderAuditLogs(data.audit_logs || []);

  // Dashboard Charts
  const retailArea = document.getElementById("retail-dashboard-area");
  const csvArea = document.getElementById("csv-dashboard-area");

  if (data.charts && data.charts.kind === "retail") {
    retailArea.style.display = "block";
    csvArea.style.display = "none";
    renderDashboardCharts(data.charts);
  } else {
    retailArea.style.display = "none";
    csvArea.style.display = "block";
    if (data.charts && data.charts.kind === "csv") {
      document.getElementById("csv-preview-title").textContent = `Table: ${data.charts.table} (Top 25 rows)`;
      document.getElementById("csv-preview-table").innerHTML = renderHtmlTable(
        data.charts.columns,
        data.charts.preview
      );
    }
  }
}

function renderHtmlTable(columns, rows) {
  if (!columns || !columns.length) return `<div style="padding:12px;color:var(--text-muted);">No rows returned.</div>`;
  const thead = `<thead><tr>${columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
  const tbody = `<tbody>${(rows || [])
    .slice(0, 30)
    .map(
      (row) =>
        `<tr>${columns.map((c) => `<td>${escapeHtml(row[c])}</td>`).join("")}</tr>`
    )
    .join("")}</tbody>`;
  return `<div class="table-wrap"><table>${thead}${tbody}</table></div>`;
}

function renderAuditLogs(logs) {
  const tbody = document.getElementById("audit-log-tbody");
  if (!logs.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--text-muted);text-align:center;padding:18px;">No queries executed yet — try asking the AI Copilot or running SQL Studio.</td></tr>`;
    return;
  }
  tbody.innerHTML = logs
    .map((l) => {
      const cls = l.status === "PASS" ? "pass" : "blocked";
      return `
        <tr>
          <td class="mono">${escapeHtml(l.timestamp)}</td>
          <td>${escapeHtml(l.source)}</td>
          <td style="max-width:340px;">
            <div style="font-weight:600;">${escapeHtml(l.query)}</div>
            ${l.sql ? `<div class="mono" style="font-size:11px;color:#93c5fd;margin-top:3px;">${escapeHtml(l.sql)}</div>` : ""}
          </td>
          <td><span class="mini-pill ${cls}">${escapeHtml(l.status)}</span></td>
          <td class="mono">${escapeHtml(l.model)}</td>
          <td>${l.latency_ms} ms</td>
          <td>${l.tokens}</td>
        </tr>`;
    })
    .join("");
}

function destroyChart(id) {
  if (appState.chartInstances[id]) {
    appState.chartInstances[id].destroy();
    delete appState.chartInstances[id];
  }
}

function renderDashboardCharts(charts) {
  if (typeof Chart === "undefined") return;

  Chart.defaults.color = "#94a3b8";
  Chart.defaults.font.family = "'Plus Jakarta Sans', 'Inter', sans-serif";

  // 1. Monthly Revenue & Profit
  destroyChart("monthly");
  const ctxM = document.getElementById("chart-monthly").getContext("2d");
  const revGrad = ctxM.createLinearGradient(0, 0, 0, 280);
  revGrad.addColorStop(0, "rgba(99, 102, 241, 0.38)");
  revGrad.addColorStop(1, "rgba(99, 102, 241, 0.0)");

  appState.chartInstances.monthly = new Chart(ctxM, {
    type: "line",
    data: {
      labels: charts.monthly.map((m) => m.month),
      datasets: [
        {
          label: "Revenue ($)",
          data: charts.monthly.map((m) => m.revenue),
          borderColor: "#6366f1",
          backgroundColor: revGrad,
          fill: true,
          tension: 0.35,
          borderWidth: 2.5,
          pointRadius: 4,
          pointBackgroundColor: "#8b5cf6",
        },
        {
          label: "Profit ($)",
          data: charts.monthly.map((m) => m.profit),
          borderColor: "#06b6d4",
          borderWidth: 2.5,
          tension: 0.35,
          pointRadius: 4,
          pointBackgroundColor: "#06b6d4",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "top", labels: { boxWidth: 10, usePointStyle: true } } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: "rgba(148,163,184,0.1)" } },
      },
    },
  });

  // 2. Category Doughnut
  destroyChart("category");
  appState.chartInstances.category = new Chart(document.getElementById("chart-category"), {
    type: "doughnut",
    data: {
      labels: charts.categories.map((c) => c.category),
      datasets: [
        {
          data: charts.categories.map((c) => c.profit),
          backgroundColor: ["#6366f1", "#06b6d4", "#10b981", "#f59e0b"],
          borderColor: "#0d1322",
          borderWidth: 3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "66%",
      plugins: { legend: { position: "bottom", labels: { padding: 14, usePointStyle: true } } },
    },
  });

  // 3. Regional Revenue Bar
  destroyChart("region");
  appState.chartInstances.region = new Chart(document.getElementById("chart-region"), {
    type: "bar",
    data: {
      labels: charts.regions.map((r) => r.region),
      datasets: [
        {
          label: "Revenue ($)",
          data: charts.regions.map((r) => r.revenue),
          backgroundColor: "#6366f1",
          borderRadius: 7,
        },
        {
          label: "Profit ($)",
          data: charts.regions.map((r) => r.profit),
          backgroundColor: "#10b981",
          borderRadius: 7,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "top", labels: { boxWidth: 10, usePointStyle: true } } },
      scales: {
        x: { grid: { display: false } },
        y: { grid: { color: "rgba(148,163,184,0.1)" } },
      },
    },
  });

  // 4. Top Products Table
  document.getElementById("top-products-tbody").innerHTML = (charts.top_products || [])
    .map(
      (p) => `
      <tr>
        <td style="font-weight:600;">${escapeHtml(p.product_name)}</td>
        <td><span class="mini-pill">${escapeHtml(p.category)}</span></td>
        <td>${p.units_sold}</td>
        <td>${formatMoney(p.revenue)}</td>
        <td style="color:#34d399;font-weight:700;">${formatMoney(p.profit)}</td>
      </tr>`
    )
    .join("");
}

/* SQL Studio Execution */
document.querySelectorAll("#tab-studio .chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("sql-editor").value = chip.dataset.sql;
  });
});

document.getElementById("run-sql-btn").addEventListener("click", async () => {
  const sql = document.getElementById("sql-editor").value;
  const statusEl = document.getElementById("sql-studio-status");
  const resultsEl = document.getElementById("sql-studio-results");
  statusEl.innerHTML = `<span class="mini-pill">Running...</span>`;

  const res = await fetch("/api/sql", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sql }),
  });
  const data = await res.json();

  if (data.ok) {
    statusEl.innerHTML = `<span class="mini-pill pass">✅ PASS · ${data.latency_ms} ms · ${data.rows.length} rows</span> <span style="font-size:12px;color:var(--text-muted);margin-left:8px;">${escapeHtml(data.guardrail_message)}</span>`;
    resultsEl.innerHTML = renderHtmlTable(data.columns, data.rows);
  } else {
    statusEl.innerHTML = `<span class="mini-pill blocked">🛡️ ${escapeHtml(data.guardrail_status)}</span> <span style="font-size:12.5px;color:#fda4af;margin-left:8px;">${escapeHtml(data.guardrail_message)}</span>`;
    resultsEl.innerHTML = "";
  }
  loadOverview();
});

/* CSV Upload & Reset */
const dropzone = document.getElementById("csv-dropzone");
const csvInput = document.getElementById("csv-file-input");

dropzone.addEventListener("click", () => csvInput.click());
dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files.length) uploadCsvFile(e.dataTransfer.files[0]);
});
csvInput.addEventListener("change", () => {
  if (csvInput.files.length) uploadCsvFile(csvInput.files[0]);
});

async function uploadCsvFile(file) {
  const msgEl = document.getElementById("upload-status-msg");
  msgEl.innerHTML = `<span class="mini-pill">Uploading ${escapeHtml(file.name)}...</span>`;
  const form = new FormData();
  form.append("file", file);

  const res = await fetch("/api/upload-csv", { method: "POST", body: form });
  const data = await res.json();
  if (res.ok && data.ok) {
    msgEl.innerHTML = `<span class="mini-pill pass">✅ Loaded table \`${escapeHtml(data.table_name)}\` (${data.row_count} rows)</span>`;
    await loadOverview();
  } else {
    msgEl.innerHTML = `<span class="mini-pill blocked">❌ ${escapeHtml(data.detail || "Upload failed")}</span>`;
  }
}

document.getElementById("restore-retail-btn").addEventListener("click", async () => {
  await fetch("/api/reset-db", { method: "POST" });
  document.getElementById("upload-status-msg").innerHTML = `<span class="mini-pill pass">↺ Restored Retail Analytics DB</span>`;
  await loadOverview();
});

/* Floating AI Copilot Chat */
function appendUserMessage(text) {
  const body = document.getElementById("chat-body");
  const div = document.createElement("div");
  div.className = "msg-user";
  div.textContent = text;
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
}

function appendTypingIndicator() {
  const body = document.getElementById("chat-body");
  const div = document.createElement("div");
  div.className = "msg-bot";
  div.id = "chat-typing";
  div.innerHTML = `<div class="typing-dots"><span></span><span></span><span></span> <span style="width:auto;height:auto;background:none;color:var(--text-secondary);font-size:12px;animation:none;">Planning SQL & checking guardrails...</span></div>`;
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
  return div;
}

function downloadCsv(columns, rows, filename) {
  const header = columns.join(",");
  const lines = rows.map((r) =>
    columns.map((c) => `"${String(r[c] ?? "").replaceAll('"', '""')}"`).join(",")
  );
  const blob = new Blob([[header, ...lines].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function appendBotResult(data) {
  const body = document.getElementById("chat-body");
  const card = document.createElement("div");
  card.className = "msg-bot";

  const isPass = data.guardrail_status === "PASS";
  const pillCls = isPass ? "pass" : "blocked";
  const statusText = isPass ? "✅ VERIFIED" : `🛡️ ${escapeHtml(data.guardrail_status)}`;
  const cid = ++appState.chatCounter;

  const hasChart =
    data.ok &&
    typeof Chart !== "undefined" &&
    data.chart_type &&
    data.chart_type !== "none" &&
    data.columns &&
    data.columns.length >= 2 &&
    data.rows &&
    data.rows.length > 1;

  card.innerHTML = `
    <div class="msg-telemetry">
      <span class="mini-pill ${pillCls}">${statusText}</span>
      <span class="mini-pill">${escapeHtml(data.model_used || "gemini")}</span>
      <span class="mini-pill">↻ ${data.retries} retries</span>
      <span class="mini-pill">⏱ ${data.latency_ms} ms</span>
      <span class="mini-pill">⊞ ${data.total_tokens} tok</span>
    </div>
    <div style="color:${data.ok ? "#f1f5f9" : "#fecdd3"};font-weight:500;">${escapeHtml(data.answer)}</div>
    ${hasChart ? `<div class="msg-chart-wrap"><canvas id="inline-chart-${cid}"></canvas></div>` : ""}
    ${data.rows && data.rows.length ? `<div style="margin-top:8px;">${renderHtmlTable(data.columns, data.rows.slice(0, 8))}</div>` : ""}
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
      ${data.sql_query ? `<button class="chip" id="toggle-sql-${cid}">View SQL</button>` : ""}
      ${data.rows && data.rows.length ? `<button class="chip" id="dl-csv-${cid}">⬇ CSV</button>` : ""}
    </div>
    ${data.sql_query ? `<pre class="msg-sql-box" id="sql-box-${cid}" style="display:none;">${escapeHtml(data.sql_query)}</pre>` : ""}
  `;

  body.appendChild(card);
  body.scrollTop = body.scrollHeight;

  if (data.sql_query) {
    document.getElementById(`toggle-sql-${cid}`).addEventListener("click", (e) => {
      const box = document.getElementById(`sql-box-${cid}`);
      const hidden = box.style.display === "none";
      box.style.display = hidden ? "block" : "none";
      e.target.textContent = hidden ? "Hide SQL" : "View SQL";
    });
  }

  if (data.rows && data.rows.length) {
    document.getElementById(`dl-csv-${cid}`).addEventListener("click", () => {
      downloadCsv(data.columns, data.rows, `querylens_${cid}.csv`);
    });
  }

  if (hasChart) {
    const xCol = data.columns.includes(data.x_column) ? data.x_column : data.columns[0];
    let yCol = data.columns.includes(data.y_column) ? data.y_column : null;
    if (!yCol) {
      yCol = data.columns.find((c) => typeof data.rows[0][c] === "number") || data.columns[1];
    }
    const labels = data.rows.map((r) => String(r[xCol]));
    const values = data.rows.map((r) => Number(r[yCol]) || 0);
    const chartType = data.chart_type === "pie" ? "doughnut" : data.chart_type === "line" ? "line" : "bar";

    new Chart(document.getElementById(`inline-chart-${cid}`), {
      type: chartType,
      data: {
        labels,
        datasets: [
          {
            label: yCol,
            data: values,
            backgroundColor: chartType === "doughnut" ? ["#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#ec4899"] : "rgba(99, 102, 241, 0.78)",
            borderColor: chartType === "line" ? "#06b6d4" : "#6366f1",
            borderWidth: 2,
            borderRadius: chartType === "bar" ? 6 : 0,
            tension: 0.35,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: chartType === "doughnut", position: "bottom" } },
        scales: chartType === "doughnut" ? {} : {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 6 } },
          y: { grid: { color: "rgba(148,163,184,0.1)" } },
        },
      },
    });
  }
}

async function sendCopilotQuery(question) {
  const trimmed = (question || "").trim();
  if (!trimmed) return;

  toggleChat(true);
  appendUserMessage(trimmed);
  const typing = appendTypingIndicator();
  const model = document.getElementById("chat-model-select").value;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: trimmed,
        model,
        max_retries: appState.maxRetries,
        chat_history: appState.chatHistory.slice(-3),
        api_key: appState.apiKeyOverride || null,
      }),
    });
    const data = await res.json();
    typing.remove();
    appendBotResult(data);

    if (data.ok) {
      appState.chatHistory.push({ question: data.question, sql: data.sql_query });
    }
    loadOverview();
  } catch (err) {
    typing.remove();
    appendBotResult({
      ok: false,
      guardrail_status: "ERROR",
      answer: `Network error: ${err.message}`,
      retries: 0,
      latency_ms: 0,
      total_tokens: 0,
      rows: [],
      columns: [],
    });
  }
}

window.askCopilot = function (question) {
  sendCopilotQuery(question);
};

document.getElementById("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = document.getElementById("chat-input");
  const q = input.value;
  input.value = "";
  sendCopilotQuery(q);
});

document.querySelectorAll(".quick-q").forEach((btn) => {
  btn.addEventListener("click", () => sendCopilotQuery(btn.dataset.q));
});

loadOverview();
