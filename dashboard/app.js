/**
 * AEGIS GRC console: loads the registers from the backend, draws the views and saves changes.
 * Animation and focus helpers are in motion.js, chart drawing is in charts.js.
 */

// --- STATE ---
const state = {
    backendConnected: false,
    currentRole: "Admin", // Admin, Control Owner, Auditor
    activeView: "overview",
    activeTheme: "ALL",
    searchQuery: "",
    activeHeatmapFilter: null,
    expandedControlId: null,
    drawerDraft: null, // Unsaved edits in the open control: { id, notes, status }

    // Overview
    chartTheme: "ALL",
    queueReversed: false,
    activityGroup: "all",
    activityPage: 0,

    // Datasets
    controls: [],
    pimsControls: [],
    risks: [],
    fairResults: null,
    aiSystems: [],
    dsarRequests: [],
    ropaActivities: [],
    vendors: [],
    findings: [],
    auditLogs: [],
    evidenceArtifacts: []
};

// --- SHARED HELPERS ---
const $ = id => document.getElementById(id);

const USER_NAME = "sec_engineer@aegis.corp";
const OFFLINE_CONTROLS_KEY = "aegis_controls_27001";
const CLOSED_FINDING_STATUS = "Remediated & Closed";
const DAY_MS = 24 * 60 * 60 * 1000;

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function showToast(message, title = "Aegis GRC") {
    $("toast-title").textContent = title;
    $("toast-message").textContent = message;
    bootstrap.Toast.getOrCreateInstance($("grc-toast")).show();
}

function emptyRow(columns, message) {
    return `<tr><td colspan="${columns}" class="empty">${escapeHtml(message)}</td></tr>`;
}

/** Fill a table body from a list, or show a message when the list is empty. */
function renderRows(bodyId, items, columns, emptyMessage, toHtml) {
    $(bodyId).innerHTML = items.map(toHtml).join("") || emptyRow(columns, emptyMessage);
}

function pill(text, tone = "") {
    return `<span class="pill${tone && ` pill-${tone}`}">${escapeHtml(text)}</span>`;
}

const STATUS_STYLES = {
    PASSED: { label: "Passed", tone: "good", icon: "check-circle" },
    WARNING: { label: "Warning", tone: "warn", icon: "warning" },
    FAILED: { label: "Failed", tone: "bad", icon: "x-circle" },
    EXEMPT: { label: "Exempt", tone: "", icon: "minus-circle" }
};

function statusBadge(status) {
    const { label, tone, icon } = STATUS_STYLES[status] || { label: status, tone: "warn", icon: "warning" };
    return `<span class="pill${tone && ` pill-${tone}`}"><i class="ph-fill ph-${icon}"></i>${escapeHtml(label)}</span>`;
}

function idTag(id) {
    return `<span class="id-tag">${escapeHtml(id)}</span>`;
}

function isReadOnly() {
    return state.currentRole === "Auditor";
}

/** Controls that count towards compliance: in the SoA and not exempt. */
function getApplicableControls() {
    return state.controls.filter(c => c.soa_included && c.status !== "EXEMPT");
}

/** Days until a due date (YYYY-MM-DD), or days overdue, as a badge. */
function deadlineBadge(dueDate) {
    const now = new Date();
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const daysLeft = Math.round((Date.parse(dueDate) - today) / DAY_MS);
    return daysLeft < 0 ? pill(`${-daysLeft}d overdue`, "bad") : pill(`${daysLeft}d left`, "warn");
}

// --- BACKEND API ---
/** Call the API and return its JSON. Throws an Error carrying the server's message on failure. */
async function api(path, { method = "GET", body } = {}) {
    const headers = { "X-User-Role": state.currentRole, "X-User-Name": USER_NAME };
    if (body) headers["Content-Type"] = "application/json";

    const res = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
}

function setBackendConnected(connected) {
    state.backendConnected = connected;
    const badge = $("backend-status-badge");
    const label = connected ? "Connected" : "Offline";
    badge.className = `connection ${connected ? "online" : "offline"}`;
    badge.title = connected ? "Connected to the SQLite backend" : "Only controls are available. Changes stay in this browser.";
    badge.innerHTML = `<span class="connection-dot"></span>${label}`;
}

// --- LOADING ---
async function init() {
    setupEventListeners();
    initDataIngestion();
    switchView(viewFromAddress());
    await refreshData();
}

async function refreshData() {
    try {
        await loadBackendData();
        setBackendConnected(true);
    } catch (e) {
        console.warn("[AEGIS] Backend unavailable, loading bundled controls:", e);
        setBackendConnected(false);
        await loadOfflineData();
    }
    renderAll();
}

/** SQLite stores booleans as 0/1, while the bundled JSON uses true/false. */
function normalizeControl(control) {
    return { ...control, soa_included: Boolean(control.soa_included ?? true) };
}

/** Order by ID the way people count, so A.5.2 comes before A.5.10. */
function byId(a, b) {
    return a.id.localeCompare(b.id, "en", { numeric: true });
}

async function loadBackendData() {
    const [controls, risks, dsar, ropa, vendors, ai, auditLogs, findings, evidence] = await Promise.all([
        api("/api/controls"),
        api("/api/risks"),
        api("/api/privacy/dsar"),
        api("/api/privacy/ropa"),
        api("/api/vendors"),
        api("/api/ai-governance"),
        api("/api/audit-trail"),
        api("/api/findings"),
        api("/api/evidence")
    ]);

    const normalized = controls.map(normalizeControl).sort(byId);
    state.controls = normalized.filter(c => c.framework === "ISO-27001");
    state.pimsControls = normalized.filter(c => c.framework === "ISO-27701");
    state.risks = risks;
    state.dsarRequests = dsar;
    state.ropaActivities = ropa;
    state.vendors = vendors;
    state.aiSystems = ai.systems;
    state.auditLogs = auditLogs;
    state.findings = findings;
    state.evidenceArtifacts = evidence;
}

/** Only the control catalogues are available offline. Other views show their empty states. */
async function loadOfflineData() {
    Object.assign(state, {
        risks: [], dsarRequests: [], ropaActivities: [], vendors: [],
        aiSystems: [], auditLogs: [], findings: [], evidenceArtifacts: []
    });
    try {
        const saved = localStorage.getItem(OFFLINE_CONTROLS_KEY);
        const controls = saved ? JSON.parse(saved) : await api("/controls/iso27001_2022.json");
        state.controls = controls.map(normalizeControl).sort(byId);
        state.pimsControls = (await api("/controls/iso27701_2025.json")).map(normalizeControl);
    } catch (err) {
        console.error("[AEGIS] Could not load bundled controls:", err);
    }
}

// --- EVENTS ---
function setupEventListeners() {
    $("role-switcher").addEventListener("change", e => {
        state.currentRole = e.target.value;
        showToast(isReadOnly() ? "You can look at everything but not change it." : "You can edit records and run checks.", `Acting as ${state.currentRole}`);
        renderAll();
    });

    // Navigation
    document.querySelectorAll(".nav-item").forEach(item => item.addEventListener("click", () => openView(item.dataset.view)));
    $("view-home").addEventListener("click", () => openView("overview"));
    $("view-prev").addEventListener("click", () => openNeighbour(-1));
    $("view-next").addEventListener("click", () => openNeighbour(1));
    $("nav-toggle").addEventListener("click", toggleSideMenu);
    $("scrim").addEventListener("click", closeMobileMenu);
    document.addEventListener("keydown", e => { if (e.key === "Escape") closeMobileMenu(); });
    addEventListener("popstate", () => switchView(viewFromAddress()));

    // Controls ledger
    setupTabs("theme-tabs", tab => { state.activeTheme = tab.dataset.theme; renderControlsList(); });
    $("grc-search").addEventListener("input", e => {
        state.searchQuery = e.target.value.toLowerCase().trim();
        openView("iso27001");
        renderControlsList();
    });
    $("filter-clear-btn").addEventListener("click", resetAllFilters);
    $("grc-controls-container").addEventListener("click", e => {
        const row = e.target.closest(".control-row");
        if (row && !String(getSelection())) toggleExpandControl(row.dataset.id);
    });

    // Statement of Applicability
    $("soa-table-container").addEventListener("change", e => {
        if (e.target.matches("select")) saveSoaRow(e.target.closest("tr"));
    });
    $("soa-table-container").addEventListener("focusout", e => {
        if (e.target.matches("input") && !isRendering) saveSoaRow(e.target.closest("tr"));
    });
    $("soa-table-container").addEventListener("keydown", e => {
        if (e.key === "Enter" && e.target.matches("input")) e.target.blur();
    });

    // Overview
    setupTabs("chart-tabs", tab => { state.chartTheme = tab.dataset.theme; renderRiskChart({ animate: true }); });
    setupTabs("activity-tabs", tab => { state.activityGroup = tab.dataset.group; state.activityPage = 0; renderActivities(); });
    $("btn-open-ledger").addEventListener("click", () => openView("iso27001"));
    $("btn-evidence-trail").addEventListener("click", openAuditTrailModal);
    $("queue-sort").addEventListener("click", e => {
        state.queueReversed = e.currentTarget.classList.toggle("reversed");
        updateRemediationQueue();
    });
    $("sidebar-gaps-container").addEventListener("click", e => {
        const row = e.target.closest(".queue-row");
        if (row) showControl(row.dataset.id);
    });
    $("grid-5x5-container").addEventListener("click", e => {
        const cell = e.target.closest(".matrix-cell");
        if (cell) toggleHeatmapFilter(Number(cell.dataset.l), Number(cell.dataset.i));
    });

    // Top bar
    $("btn-trigger-sync").addEventListener("click", e => runChecks({ target: "all" }, e.currentTarget));
    $("btn-view-audit-trail").addEventListener("click", openAuditTrailModal);
    $("btn-export-csv").addEventListener("click", exportCsv);
    $("btn-export-oscal").addEventListener("click", exportOscal);
    $("btn-export-soa").addEventListener("click", exportSoaReport);

    // Forms
    $("btn-add-risk").addEventListener("click", () => openRecordForm("risk"));
    $("btn-add-dsar").addEventListener("click", () => openRecordForm("dsar"));
    $("record-form").addEventListener("submit", submitRecordForm);
    $("fair-form").addEventListener("submit", e => { e.preventDefault(); executeFairSimulation(); });
    $("findings-table-container").addEventListener("click", e => {
        const button = e.target.closest("button[data-id]");
        if (button) resolveFinding(button.dataset.id);
    });
}

function setupTabs(id, onSelect) {
    $(id).addEventListener("click", e => {
        const tab = e.target.closest("button");
        if (!tab) return;
        selectTab(id, tab);
        onSelect(tab);
    });
}

function selectTab(id, selected) {
    for (const tab of $(id).children) {
        tab.classList.toggle("active", tab === selected);
        tab.setAttribute("aria-pressed", tab === selected);
    }
}

// --- VIEWS ---
/** Every view, in menu order, with the functions that draw it. Only the open view is drawn. */
const VIEWS = {
    "overview": {
        title: "Overview",
        render: [updateKPIs, renderRiskChart, updateRemediationQueue, renderActivities, renderEvidenceVault, render5x5Heatmap, renderCoverage]
    },
    "risk-register": { title: "Risk Register", render: [renderRisksTable] },
    "fair-sim": { title: "FAIR Simulation", render: [startFairSimulation] },
    "findings": { title: "Audit Findings", render: [renderFindingsTable] },
    "iso27001": { title: "ISO 27001:2022", render: [renderControlsList] },
    "iso27701": { title: "ISO 27701:2025", render: [renderPimsControls] },
    "soa": { title: "Statement of Applicability", render: [renderSoATable] },
    "ai-governance": { title: "AI Governance", render: [renderAiSystems] },
    "privacy-hub": { title: "Privacy Hub", render: [renderDsarTable, renderRopaTable] },
    "vendor-risk": { title: "Vendor Risk", render: [renderVendorTable] },
    "data-ingestion": { title: "Data Ingestion", render: [] }
};
const outdatedViews = new Set();

function renderAll() {
    Object.keys(VIEWS).forEach(name => outdatedViews.add(name));
    updateFindingsBadge();
    renderActiveView();
}

function renderActiveView() {
    if (!outdatedViews.delete(state.activeView)) return;
    keepFocus(() => {
        for (const render of VIEWS[state.activeView].render) {
            try { render(); }
            catch (e) { console.error(`[AEGIS] ${render.name} failed:`, e); }
        }
    });
}

function viewFromAddress() {
    const name = location.hash.slice(1);
    return name in VIEWS ? name : "overview";
}

/** Open a view and add it to the browser history, so the back button returns here. */
function openView(name) {
    closeMobileMenu();
    if (name === state.activeView) return;
    history.pushState(null, "", `#${name}`);
    switchView(name);
}

function openNeighbour(step) {
    const names = Object.keys(VIEWS);
    openView(names[(names.indexOf(state.activeView) + step + names.length) % names.length]);
}

function switchView(name) {
    hideTooltip();
    state.activeView = name;
    document.querySelectorAll(".view-pane").forEach(pane => pane.classList.toggle("d-none", pane.id !== `pane-${name}`));
    document.querySelectorAll(".nav-item").forEach(item => {
        const isActive = item.dataset.view === name;
        item.classList.toggle("active", isActive);
        if (isActive) item.setAttribute("aria-current", "page");
        else item.removeAttribute("aria-current");
    });
    $("page-title").textContent = VIEWS[name].title;
    document.title = `${VIEWS[name].title} | Aegis GRC`;
    scrollTo(0, 0);
    renderActiveView();
}

/** Below 768px the menu slides over the page. Above that it shrinks to icons. */
function toggleSideMenu() {
    const root = document.documentElement;
    if (matchMedia("(max-width: 767px)").matches) {
        root.classList.add("nav-open");
        document.querySelector(".nav-item.active").focus();
        return;
    }
    slideAfterLayout($("app-main"), () => root.classList.toggle("nav-collapsed"));
    localStorage.setItem("aegis-leftnav-collapsed", root.classList.contains("nav-collapsed") ? "1" : "0");
}

function closeMobileMenu() {
    if (!document.documentElement.classList.contains("nav-open")) return;
    document.documentElement.classList.remove("nav-open");
    $("nav-toggle").focus();
}

function updateFindingsBadge() {
    const open = state.findings.filter(f => f.status !== CLOSED_FINDING_STATUS).length;
    $("nav-findings-count").textContent = open;
    $("nav-findings-count").hidden = open === 0;
}

// --- 5x5 DEFENSIBLE RISK METHODOLOGY ---
// Mirrors backend/risk.py. Keep the two in step.
const CONTROL_EFFECTIVENESS = { PASSED: 0.75, EXEMPT: 0.50, WARNING: 0.35, FAILED: 0 };
const HIGH_RISK_SCORE = 12;

function getControlRisk(control) {
    const { inherent_likelihood: likelihood, inherent_impact: impact } = control;
    const effectiveness = CONTROL_EFFECTIVENESS[control.status] ?? 0;
    const resL = Math.max(1, Math.round(likelihood * (1 - effectiveness * 0.65)));
    const resI = Math.max(1, Math.round(impact * (1 - effectiveness * 0.45)));
    return { inhScore: likelihood * impact, resL, resI, resScore: resL * resI };
}

function getRiskTier(score) {
    if (score >= 20) return "critical";
    if (score >= HIGH_RISK_SCORE) return "high";
    if (score >= 6) return "medium";
    return "low";
}

const RISK_BADGES = {
    critical: { label: "Critical", tone: "bad" },
    high: { label: "High", tone: "bad" },
    medium: { label: "Medium", tone: "warn" },
    low: { label: "Low", tone: "good" }
};

/** A score with its tier, and optionally the likelihood and impact behind it. */
function riskBadge(score, likelihood, impact) {
    const { label, tone } = RISK_BADGES[getRiskTier(score)];
    return `${pill(`${score} ${label}`, tone)}${likelihood ? `<small>${likelihood} × ${impact}</small>` : ""}`;
}

// --- OVERVIEW: KEY FIGURES ---
function updateKPIs() {
    const applicable = getApplicableControls();
    const passed = applicable.filter(c => c.status === "PASSED");
    const gaps = getOpenGaps();
    const residual = controls => controls.map(c => getControlRisk(c).resScore);
    const elevated = residual(applicable).filter(score => score >= HIGH_RISK_SCORE).length;
    const statusPoints = { PASSED: 100, WARNING: 50 };
    const points = applicable.reduce((sum, c) => sum + (statusPoints[c.status] || 0), 0);

    animateCounter($("metric-compliance-pct"), applicable.length ? points / applicable.length : 0, value => `${value}%`);
    animateCounter($("metric-active-controls"), state.controls.length + state.pimsControls.length);
    animateCounter($("metric-residual-risk"), elevated);
    animateCounter($("metric-open-gaps"), gaps.length);

    $("metric-compliance-note").textContent = `${passed.length} of ${applicable.length} pass`;
    $("metric-controls-note").textContent = `${state.controls.length} + ${state.pimsControls.length}`;
    $("metric-residual-note").textContent = `of ${applicable.length}`;
    $("metric-gaps-note").textContent = `${gaps.filter(c => c.status === "FAILED").length} failed`;

    const all = [...state.controls, ...state.pimsControls];
    drawSparkline($("spark-compliance"), residual(passed), "Passing controls by residual risk score, 1 to 25");
    drawSparkline($("spark-controls"), all.map(c => getControlRisk(c).inhScore), "All controls by inherent risk score, 1 to 25");
    drawSparkline($("spark-residual"), residual(applicable), "Applicable controls by residual risk score, 1 to 25");
    drawSparkline($("spark-gaps"), residual(gaps), "Open gaps by residual risk score, 1 to 25");
}

// --- OVERVIEW: CONTROL RISK CHART ---
let chartHasAppeared = false;

function renderRiskChart({ animate = false } = {}) {
    const items = getApplicableControls()
        .filter(c => state.chartTheme === "ALL" || c.theme === state.chartTheme)
        .map(c => {
            const { inhScore, resScore } = getControlRisk(c);
            return {
                id: c.id, title: c.title, isGap: c.status !== "PASSED",
                status: STATUS_STYLES[c.status].label, inherent: inhScore, residual: resScore
            };
        });

    const residuals = items.map(item => item.residual);
    const total = values => values.reduce((sum, value) => sum + value, 0);
    const inherentTotal = total(items.map(item => item.inherent));
    const count = items.length || 1;

    $("chart-average").textContent = (total(residuals) / count).toFixed(1);
    $("chart-reduction").textContent = `${Math.round((1 - total(residuals) / (inherentTotal || 1)) * 100)}%`;
    $("chart-highest").textContent = items.length ? Math.max(...residuals) : "0";
    $("chart-lowest").textContent = items.length ? Math.min(...residuals) : "0";
    $("chart-elevated").textContent = residuals.filter(score => score >= HIGH_RISK_SCORE).length;

    drawRangeChart($("risk-chart"), items, {
        threshold: HIGH_RISK_SCORE,
        onSelect: showControl,
        animate: animate || !chartHasAppeared
    });
    chartHasAppeared ||= items.length > 0;
}

// --- OVERVIEW: REMEDIATION QUEUE ---
/** Applicable controls that are not passing, failed ones first and then by residual risk. */
function getOpenGaps() {
    return getApplicableControls()
        .filter(c => c.status !== "PASSED")
        .sort((a, b) => (b.status === "FAILED") - (a.status === "FAILED")
            || getControlRisk(b).resScore - getControlRisk(a).resScore);
}

function updateRemediationQueue() {
    const gaps = getOpenGaps();
    const shown = (state.queueReversed ? gaps.reverse() : gaps).slice(0, 9);

    $("sidebar-gaps-container").innerHTML = shown.map(gap => {
        const { inhScore, resScore } = getControlRisk(gap);
        const reduction = Math.round((1 - resScore / inhScore) * 100);
        return `
            <button class="queue-row${gap.status === "FAILED" ? " failed" : ""}" data-id="${escapeHtml(gap.id)}" data-focus-key="queue-${escapeHtml(gap.id)}"
                title="${STATUS_STYLES[gap.status].label}: ${escapeHtml(gap.title)}. Residual score ${resScore}, down from ${inhScore}.">
                <i class="ph-fill ph-${STATUS_STYLES[gap.status].icon}"></i>
                <span>${escapeHtml(gap.id)}<small>${escapeHtml(gap.title)}</small></span>
                <span>${resScore}</span>
                <span class="queue-change">${reduction}%${reduction ? `<img src="assets/trend-good.svg" alt="lower">` : ""}</span>
            </button>`;
    }).join("") || `<p class="empty">No open gaps.</p>`;
}

// --- OVERVIEW: LATEST ACTIVITIES ---
const ACTIVITIES_PER_PAGE = 8;

function activityGroup({ action }) {
    if (/^(AUTO_|COLLECT_)/.test(action)) return "checks";
    if (/(CONTROL|SOA)$/.test(action)) return "controls";
    return "records";
}

/** "CREATE_DSAR" becomes "Create DSAR". */
function actionLabel(action) {
    const words = action.toLowerCase().replace(/_/g, " ").replace(/\b(dsar|soa)\b/g, word => word.toUpperCase());
    return words[0].toUpperCase() + words.slice(1);
}

function formatDateTime(timestamp) {
    return new Date(timestamp).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function renderActivities() {
    const logs = state.auditLogs.filter(log => state.activityGroup === "all" || activityGroup(log) === state.activityGroup);
    const pages = Math.ceil(logs.length / ACTIVITIES_PER_PAGE);
    state.activityPage = Math.min(state.activityPage, Math.max(pages - 1, 0));
    const start = state.activityPage * ACTIVITIES_PER_PAGE;

    renderRows("activity-rows", logs.slice(start, start + ACTIVITIES_PER_PAGE), 3, "No activity yet.", log => {
        const change = log.new_value in STATUS_STYLES ? STATUS_STYLES[log.new_value].label : "";
        return `
            <tr>
                <td>${formatDateTime(log.timestamp)}</td>
                <td title="${escapeHtml(log.user)}">${escapeHtml(actionLabel(log.action))}${change && `<small>to ${change}</small>`}</td>
                <td class="text-end" title="${escapeHtml(log.target_id)}">${idTag(log.target_id)}</td>
            </tr>`;
    });
    renderPagination($("activity-pages"), state.activityPage, pages, page => {
        state.activityPage = page;
        keepFocus(renderActivities);
    });
}

function renderPagination(node, current, pages, onSelect) {
    node.innerHTML = "";
    if (pages < 2) return;
    const addButton = (content, page, label, disabled = false) => {
        const button = document.createElement("button");
        button.className = `square-button${label === `Page ${current + 1}` ? " active" : ""}`;
        button.innerHTML = content;
        button.disabled = disabled;
        button.dataset.focusKey = label;
        button.setAttribute("aria-label", label);
        button.addEventListener("click", () => onSelect(page));
        node.append(button);
    };
    addButton(`<img src="assets/arrow-right.svg" alt="" class="flip">`, current - 1, "Previous activities", current === 0);
    for (let page = 0; page < pages; page++) addButton(page + 1, page, `Page ${page + 1}`);
    addButton(`<img src="assets/arrow-right.svg" alt="">`, current + 1, "Next activities", current === pages - 1);
}

// --- OVERVIEW: EVIDENCE VAULT ---
function renderEvidenceVault() {
    $("evidence-vault-container").innerHTML = state.evidenceArtifacts.slice(0, 3).map(artifact => {
        const name = (artifact.check_id || artifact.artifact_id || "").replace(/_AUDIT$/, "").replace(/_/g, " ");
        const hash = artifact.sha256_fingerprint || "";
        return `
            <article class="evidence-card">
                <time>${artifact.timestamp ? formatDateTime(artifact.timestamp) : ""}</time>
                <h3>${escapeHtml(name)} ${statusBadge(artifact.status)}</h3>
                <p title="${escapeHtml(artifact.summary)}">${escapeHtml(artifact.summary)}</p>
                <span class="hash" title="SHA-256 ${escapeHtml(hash)}">${escapeHtml(hash.slice(0, 20))}</span>
                <img src="assets/card-corner.svg" alt="">
                <b>${artifact.integrity_verified ? "Hash verified" : "Hash mismatch"}</b>
            </article>`;
    }).join("") || `<p class="empty">No evidence yet. Run checks to collect some.</p>`;
}

// --- OVERVIEW: RISK MATRIX AND COVERAGE ---
function render5x5Heatmap() {
    const selected = state.activeHeatmapFilter;
    const cells = [];
    for (let l = 5; l >= 1; l--) {
        for (let i = 1; i <= 5; i++) {
            const count = state.controls.filter(c => c.inherent_likelihood === l && c.inherent_impact === i).length;
            const isSelected = selected?.l === l && selected?.i === i;
            const label = `Likelihood ${l}, impact ${i}, score ${l * i}: ${count} controls`;
            cells.push(`
                <button class="matrix-cell tier-${getRiskTier(l * i)}${isSelected ? " selected" : ""}" data-l="${l}" data-i="${i}"
                    data-focus-key="cell-${l}-${i}" aria-pressed="${isSelected}" aria-label="${label}" title="${label}">
                    <small>${l * i}</small>${count || ""}
                </button>`);
        }
    }
    $("grid-5x5-container").innerHTML = cells.join("");
}

function toggleHeatmapFilter(l, i) {
    const current = state.activeHeatmapFilter;
    state.activeHeatmapFilter = current?.l === l && current?.i === i ? null : { l, i };
    render5x5Heatmap();
    outdatedViews.add("iso27001");
    if (state.activeHeatmapFilter) openView("iso27001");
}

function renderCoverage() {
    const counts = { PASSED: 0, WARNING: 0, FAILED: 0, EXEMPT: 0 };
    const included = state.controls.filter(c => c.soa_included);
    included.forEach(c => counts[c.status]++);
    const applicable = included.length - counts.EXEMPT;
    const percent = applicable ? Math.round((counts.PASSED / applicable) * 100) : 0;

    animateCounter($("framework-percent"), percent, value => `${value}%`);
    $("progress-circle").style.strokeDashoffset = 100 - percent;
    $("coverage-list").innerHTML = Object.entries(counts)
        .map(([status, count]) => `<div><dt>${statusBadge(status)}</dt><dd>${count}</dd></div>`)
        .join("") + `<div><dt>Left out of SoA</dt><dd>${state.controls.length - included.length}</dd></div>`;
}

// --- ISO 27001 CONTROLS ---
function getFilteredControls() {
    const { activeTheme, searchQuery, activeHeatmapFilter: cell } = state;
    return state.controls.filter(c => {
        const searchable = [c.id, c.title, c.objective, c.notes || ""].join("\n").toLowerCase();
        return (activeTheme === "ALL" || c.theme === activeTheme)
            && searchable.includes(searchQuery)
            && (!cell || (c.inherent_likelihood === cell.l && c.inherent_impact === cell.i));
    });
}

function renderControlsList() {
    outdatedViews.delete("iso27001");
    const controls = getFilteredControls();
    const { activeTheme, searchQuery, activeHeatmapFilter: cell, expandedControlId } = state;

    const filters = [];
    if (activeTheme !== "ALL") filters.push(activeTheme);
    if (searchQuery) filters.push(`"${searchQuery}"`);
    if (cell) filters.push(`likelihood ${cell.l} and impact ${cell.i}`);
    $("filter-banner").hidden = filters.length === 0;
    $("filter-banner-text").textContent = `Showing ${filters.join(", ")}`;
    $("ledger-count").textContent = `${controls.length} of ${state.controls.length}`;

    renderRows("grc-controls-container", controls, 5, "No controls match these filters.", ctrl => controlRow(ctrl, ctrl.id === expandedControlId));
    const expanded = controls.find(ctrl => ctrl.id === expandedControlId);
    if (expanded) findControlRow(expandedControlId).after(createControlDrawer(expanded, true));
}

function findControlRow(id) {
    return $("grc-controls-container").querySelector(`.control-row[data-id="${CSS.escape(id)}"]`);
}

function controlRow(ctrl, expanded) {
    const { inhScore, resScore, resL, resI } = getControlRisk(ctrl);
    const id = escapeHtml(ctrl.id);
    return `
        <tr class="control-row${expanded ? " expanded" : ""}" data-id="${id}">
            <td>
                <button class="control-title" aria-expanded="${expanded}" data-focus-key="control-${id}">
                    <i class="ph-fill ph-caret-right"></i>${idTag(ctrl.id)}<span>${escapeHtml(ctrl.title)}</span>
                </button>
                <small>${escapeHtml(ctrl.objective)}</small>
            </td>
            <td>${escapeHtml(ctrl.owner)}<small>${escapeHtml(ctrl.frequency)}</small></td>
            <td>${escapeHtml(ctrl.evidence_source)}</td>
            <td>${statusBadge(ctrl.status)}</td>
            <td>${inhScore} → <strong>${resScore}</strong><small>${resL} × ${resI}</small></td>
        </tr>`;
}

const STATUS_OPTIONS = {
    PASSED: "Passed (compliant)",
    WARNING: "Warning (gap identified)",
    FAILED: "Failed (non-conformity)",
    EXEMPT: "Exempt (compensating controls)"
};

function createControlDrawer(ctrl, open) {
    const disabled = isReadOnly() ? "disabled" : "";
    const draft = state.drawerDraft?.id === ctrl.id ? state.drawerDraft : ctrl;
    const { soc2 = [], nist_csf: nist = [] } = ctrl.mappings || {};
    const mappings = [
        soc2.length && `SOC 2: ${soc2.join(", ")}`,
        nist.length && `NIST CSF 2.0: ${nist.join(", ")}`,
        ctrl.control_type && `ISO 27002: ${ctrl.control_type}`
    ].filter(Boolean);
    const options = Object.entries(STATUS_OPTIONS)
        .map(([value, label]) => `<option value="${value}" ${draft.status === value ? "selected" : ""}>${label}</option>`)
        .join("");

    const row = document.createElement("tr");
    row.className = `drawer-row${open ? " open" : ""}`;
    row.innerHTML = `
        <td colspan="5"><div class="drawer-clip"><div class="drawer">
            <div>
                <label class="field-label">Evidence and implementation notes
                    <textarea class="field" data-focus-key="drawer-notes" ${disabled}>${escapeHtml(draft.notes)}</textarea>
                </label>
                <div class="drawer-actions">
                    <button class="button button-primary drawer-save" data-focus-key="drawer-save" ${disabled}>Save changes</button>
                    <button class="button drawer-test" data-focus-key="drawer-test" ${disabled}><i class="ph-light ph-arrows-clockwise"></i>Check this control</button>
                </div>
            </div>
            <div>
                <label class="field-label">Status
                    <select class="field" data-focus-key="drawer-status" ${disabled}>${options}</select>
                </label>
                <div class="mapping-list">${mappings.map(text => pill(text, "info")).join("")}</div>
                <small>Last reviewed ${escapeHtml(ctrl.last_reviewed || "date not recorded")}</small>
            </div>
        </div></div></td>`;

    const notes = row.querySelector("textarea");
    const status = row.querySelector("select");
    row.addEventListener("input", () => { state.drawerDraft = { id: ctrl.id, notes: notes.value, status: status.value }; });
    row.querySelector(".drawer-save").addEventListener("click", () => updateControl(ctrl.id, { notes: notes.value, status: status.value }));
    row.querySelector(".drawer-test").addEventListener("click", e => runChecks({ control_id: ctrl.id }, e.currentTarget));
    return row;
}

/** Open or close one control in place, so the rest of the table is left alone. */
function toggleExpandControl(id) {
    const previous = state.expandedControlId;
    state.expandedControlId = previous === id ? null : id;
    state.drawerDraft = null;

    if (previous) setRowExpanded(previous, false);
    if (state.expandedControlId) setRowExpanded(id, true);
}

function setRowExpanded(id, expanded) {
    const row = findControlRow(id);
    if (!row) return;
    row.classList.toggle("expanded", expanded);
    row.querySelector(".control-title").setAttribute("aria-expanded", expanded);

    const existing = row.nextElementSibling?.matches(".drawer-row") ? row.nextElementSibling : null;
    if (!expanded) {
        if (!existing) return;
        existing.classList.remove("open");
        afterMotion(existing, () => { if (!existing.classList.contains("open")) existing.remove(); });
        return;
    }
    existing?.remove(); // Still closing from an earlier click
    const drawer = createControlDrawer(state.controls.find(c => c.id === id), false);
    row.after(drawer);
    drawer.getBoundingClientRect(); // Lay out closed first, so opening animates
    drawer.classList.add("open");
}

/** Open the ledger at one control. */
function showControl(id) {
    state.expandedControlId = id;
    state.drawerDraft = null;
    clearFilters();
    outdatedViews.add("iso27001");
    openView("iso27001");
    const row = findControlRow(id);
    row?.scrollIntoView({ block: "center" });
    row?.querySelector(".control-title").focus({ preventScroll: true });
}

function clearFilters() {
    Object.assign(state, { searchQuery: "", activeHeatmapFilter: null, activeTheme: "ALL" });
    $("grc-search").value = "";
    selectTab("theme-tabs", $("theme-tabs").firstElementChild);
}

function resetAllFilters() {
    clearFilters();
    renderControlsList();
    outdatedViews.add("overview"); // Clears the selected matrix cell
}

function updateControl(controlId, updates) {
    return saveControl(controlId, `/api/controls/${controlId}`, updates);
}

/** Save to the backend, or to this browser when offline. The screen only changes once the save succeeds. */
async function saveControl(controlId, endpoint, updates) {
    try {
        if (state.backendConnected) {
            await api(endpoint, { method: "PUT", body: updates });
            if (state.drawerDraft?.id === controlId && "notes" in updates) state.drawerDraft = null;
            await refreshData();
        } else {
            Object.assign(state.controls.find(c => c.id === controlId), updates);
            localStorage.setItem(OFFLINE_CONTROLS_KEY, JSON.stringify(state.controls));
            state.drawerDraft = null;
            renderAll();
        }
        showToast(`${controlId} was updated.`, "Saved");
    } catch (e) {
        renderAll();
        showToast(`${controlId}: ${e.message}`, "Not saved");
    }
}

// --- ISO 27701 PRIVACY CONTROLS ---
function renderPimsControls() {
    renderRows("pims-controls-container", state.pimsControls, 5, "No privacy controls loaded.", ctrl => `
        <tr>
            <td>${idTag(ctrl.id)} <strong>${escapeHtml(ctrl.title)}</strong>
                <small>${escapeHtml(ctrl.objective)}</small><small>${escapeHtml(ctrl.transition_note || ctrl.notes)}</small></td>
            <td>${escapeHtml(ctrl.role || ctrl.theme)}</td>
            <td>${escapeHtml(ctrl.owner)}</td>
            <td>${statusBadge(ctrl.status)}</td>
            <td>${ctrl.inherent_impact} of 5</td>
        </tr>`);
}

// --- STATEMENT OF APPLICABILITY ---
function renderSoATable() {
    const disabled = isReadOnly() ? "disabled" : "";
    renderRows("soa-table-container", state.controls, 5, "No controls loaded.", ctrl => {
        const id = escapeHtml(ctrl.id);
        return `
            <tr data-id="${id}">
                <td>${idTag(ctrl.id)}</td>
                <td>${escapeHtml(ctrl.title)}<small>${escapeHtml(ctrl.theme)}</small></td>
                <td>
                    <select class="field" aria-label="Is ${id} applicable?" data-focus-key="soa-applicable-${id}" ${disabled}>
                        <option value="1" ${ctrl.soa_included ? "selected" : ""}>Included</option>
                        <option value="0" ${ctrl.soa_included ? "" : "selected"}>Excluded</option>
                    </select>
                </td>
                <td><input class="field" aria-label="Justification for ${id}" data-focus-key="soa-reason-${id}"
                    value="${escapeHtml(ctrl.soa_justification)}" title="${escapeHtml(ctrl.soa_justification)}" ${disabled}></td>
                <td>${statusBadge(ctrl.status)}</td>
            </tr>`;
    });
}

function saveSoaRow(row) {
    const ctrl = state.controls.find(c => c.id === row.dataset.id);
    const updates = {
        soa_included: row.querySelector("select").value === "1",
        soa_justification: row.querySelector("input").value
    };
    if (updates.soa_included === ctrl.soa_included && updates.soa_justification === (ctrl.soa_justification ?? "")) return;
    saveControl(ctrl.id, `/api/soa/${ctrl.id}`, updates);
}

// --- RISK REGISTER ---
function renderRisksTable() {
    renderRows("risks-table-container", state.risks, 7, "No risks logged yet.", r => `
        <tr>
            <td>${idTag(r.id)}</td>
            <td>${escapeHtml(r.title)}</td>
            <td>${escapeHtml(r.category)}</td>
            <td>${riskBadge(r.inherent_score, r.inherent_likelihood, r.inherent_impact)}</td>
            <td>${escapeHtml(r.control_id)}<small>${((r.control_effectiveness || 0) * 100).toFixed(0)}% effective</small></td>
            <td>${escapeHtml(r.treatment)}</td>
            <td>${riskBadge(r.residual_score, r.residual_likelihood, r.residual_impact)}</td>
        </tr>`);
}

// --- FAIR SIMULATION ---
/** Run once with the default inputs when the view is first opened. */
function startFairSimulation() {
    if (state.backendConnected && !state.fairResults) executeFairSimulation();
}

async function executeFairSimulation() {
    if (!state.backendConnected) {
        showToast("Start the server to run the simulation.", "Backend needed");
        return;
    }

    const button = $("btn-run-fair");
    button.disabled = true;
    $("fair-histogram").classList.add("loading");
    try {
        const params = new URLSearchParams({
            tef: $("fair-param-tef").value,
            strength: $("fair-param-strength").value,
            loss: $("fair-param-loss").value
        });
        state.fairResults = await api(`/api/fair-simulation?${params}`);
        renderFairVisuals(state.fairResults);
    } catch (e) {
        showToast(e.message, "Simulation failed");
    } finally {
        button.disabled = false;
        $("fair-histogram").classList.remove("loading");
    }
}

function renderFairVisuals(res) {
    const dollars = value => `$${value.toLocaleString()}`;
    animateCounter($("fair-mean-ale"), res.mean_ale, dollars);
    animateCounter($("fair-p10"), res.percentile_10, dollars);
    animateCounter($("fair-median"), res.median_50, dollars);
    animateCounter($("fair-p90-var"), res.percentile_90_var, dollars);
    $("fair-hist-max").textContent = dollars(Math.round(res.max_simulated_loss));
    drawHistogram($("fair-histogram"), res.histogram_bins);
}

// --- AI GOVERNANCE ---
function renderAiSystems() {
    renderRows("ai-systems-table", state.aiSystems, 5, "No AI systems registered.", s => {
        const tier = s.eu_ai_act_tier;
        const tone = ["High Risk", "Prohibited"].includes(tier) ? "bad" : tier.includes("Transparency") ? "warn" : "";
        return `
            <tr>
                <td><strong>${escapeHtml(s.name)}</strong><small>${escapeHtml(s.purpose)}</small></td>
                <td>${escapeHtml(s.model_type)}</td>
                <td>${pill(tier, tone)}</td>
                <td>${s.human_in_loop ? "Human in the loop" : pill("None", "bad")}</td>
                <td>${pill(s.status, s.status === "Operational" ? "good" : "warn")}</td>
            </tr>`;
    });
}

// --- PRIVACY HUB ---
function renderDsarTable() {
    renderRows("dsar-table-container", state.dsarRequests, 7, "No requests logged yet.", d => `
        <tr>
            <td>${idTag(d.id)}</td>
            <td><strong>${escapeHtml(d.subject_name)}</strong></td>
            <td>${escapeHtml(d.request_type)}</td>
            <td>${escapeHtml(d.submission_date)}</td>
            <td>${escapeHtml(d.due_date)} ${d.status === "Completed" ? "" : deadlineBadge(d.due_date)}</td>
            <td>${pill(d.status, d.status === "Completed" ? "good" : "")}</td>
            <td>${escapeHtml(d.dpo_assigned)}</td>
        </tr>`);
}

function renderRopaTable() {
    renderRows("ropa-table-container", state.ropaActivities, 6, "No processing activities recorded.", r => `
        <tr>
            <td><strong>${escapeHtml(r.activity_name)}</strong></td>
            <td>${escapeHtml(r.department)}</td>
            <td>${escapeHtml(r.controller_role)}</td>
            <td>${escapeHtml(r.legal_basis)}</td>
            <td>${escapeHtml(r.retention_period)}</td>
            <td>${escapeHtml(r.cross_border_transfer)}</td>
        </tr>`);
}

// --- VENDOR RISK ---
function renderVendorTable() {
    renderRows("vendor-table-container", state.vendors, 7, "No vendors assessed yet.", v => {
        const certifications = [v.soc2_certified && "SOC 2", v.iso27001_certified && "ISO 27001"].filter(Boolean).join(", ");
        return `
            <tr>
                <td><strong>${escapeHtml(v.name)}</strong></td>
                <td>${escapeHtml(v.category)}</td>
                <td>${escapeHtml(v.tier)}</td>
                <td>${v.sig_score} of 100</td>
                <td>${certifications || pill("None", "bad")}</td>
                <td>${v.dpa_signed ? pill("Signed", "good") : pill("Not signed", "bad")}</td>
                <td>${pill(v.status, v.status === "Approved" ? "good" : "warn")}</td>
            </tr>`;
    });
}

// --- AUDIT FINDINGS ---
const FINDING_TONES = { "Major Non-Conformity": "bad", "Minor Non-Conformity": "warn", "Opportunity for Improvement": "info" };

function renderFindingsTable() {
    renderRows("findings-table-container", state.findings, 6, "No audit findings recorded.", f => {
        const isClosed = f.status === CLOSED_FINDING_STATUS;
        const id = escapeHtml(f.id);
        return `
            <tr>
                <td>${idTag(f.id)}<small>${escapeHtml(f.control_id)}</small></td>
                <td><strong>${escapeHtml(f.title)}</strong><small>${escapeHtml(f.description)}</small><small>${escapeHtml(f.audit_standard)}</small></td>
                <td>${pill(f.finding_type, FINDING_TONES[f.finding_type] || "warn")}</td>
                <td>${escapeHtml(f.root_cause)}<small>Action: ${escapeHtml(f.corrective_action)}</small></td>
                <td>${escapeHtml(f.due_date)} ${isClosed ? "" : deadlineBadge(f.due_date)}<small>${pill(isClosed ? "Closed" : f.status, isClosed ? "good" : "")}</small></td>
                <td>${escapeHtml(f.owner)}${isClosed || isReadOnly() ? "" : `
                    <small><button class="button button-small" data-id="${id}" data-focus-key="finding-${id}">Mark fixed</button></small>`}</td>
            </tr>`;
    });
}

async function resolveFinding(findingId) {
    try {
        await api(`/api/findings/${findingId}`, { method: "PUT", body: { status: CLOSED_FINDING_STATUS } });
        await refreshData();
        showToast(`${findingId} is now closed.`, "Finding closed");
    } catch (e) {
        showToast(`${findingId}: ${e.message}`, "Not saved");
    }
}

// --- AUTOMATED CHECKS ---
/** Run checks on the backend and report what they actually found. */
async function runChecks(request, button) {
    if (isReadOnly()) {
        showToast("Auditors cannot run checks.", "Read-only role");
        return;
    }
    if (!state.backendConnected) {
        showToast("Start the server to run checks.", "Backend needed");
        return;
    }

    button.disabled = true;
    button.classList.add("busy");
    try {
        const { results } = await api("/api/checks/run", { method: "POST", body: request });
        await refreshData();
        const allPassed = results.every(r => r.status === "PASSED");
        showToast(
            results.map(r => `${r.check_id.replace(/_/g, " ")}: ${STATUS_STYLES[r.status]?.label ?? r.status}`).join("\n"),
            allPassed ? "All checks passed" : "Checks found issues"
        );
    } catch (e) {
        showToast(e.message, "Checks did not finish");
    } finally {
        button.disabled = false;
        button.classList.remove("busy");
    }
}

// --- AUDIT TRAIL ---
async function openAuditTrailModal() {
    $("audit-trail-rows").innerHTML = emptyRow(5, "Loading");
    bootstrap.Modal.getOrCreateInstance($("auditTrailModal")).show();
    try {
        renderRows("audit-trail-rows", await api("/api/audit-trail"), 5, "No audit entries yet.", l => `
            <tr>
                <td>${escapeHtml(l.timestamp.substring(0, 19).replace("T", " "))}</td>
                <td>${escapeHtml(l.user)}<small>${escapeHtml(l.role)}</small></td>
                <td>${escapeHtml(actionLabel(l.action))}</td>
                <td>${idTag(l.target_id)}</td>
                <td class="hash">${escapeHtml(l.entry_hash)}</td>
            </tr>`);
    } catch (e) {
        $("audit-trail-rows").innerHTML = emptyRow(5, `Audit trail unavailable: ${e.message}`);
    }
}

// --- RECORD FORMS ---
const SCALE = [1, 2, 3, 4, 5];
const RECORD_FORMS = {
    risk: {
        title: "Log Risk",
        endpoint: "/api/risks",
        fields: () => [
            { name: "title", label: "Risk description", required: true },
            { name: "category", label: "Category", value: "General Security", required: true },
            { name: "inherent_likelihood", label: "Inherent likelihood (1 to 5)", options: SCALE, value: 3 },
            { name: "inherent_impact", label: "Inherent impact (1 to 5)", options: SCALE, value: 3 },
            { name: "control_id", label: "Mitigating control", options: [...state.controls, ...state.pimsControls].map(c => c.id) },
            { name: "treatment", label: "Treatment", options: ["Mitigate", "Transfer", "Avoid", "Accept"] },
            { name: "owner", label: "Owner", value: USER_NAME, required: true }
        ]
    },
    dsar: {
        title: "Log Data Subject Request",
        endpoint: "/api/privacy/dsar",
        fields: () => [
            { name: "subject_name", label: "Person", required: true },
            {
                name: "request_type", label: "Request type", options: [
                    "Right of Access (Article 15)",
                    "Right to Rectification (Article 16)",
                    "Right to Erasure (Article 17)",
                    "Right to Restriction (Article 18)",
                    "Right to Data Portability (Article 20)",
                    "Right to Object (Article 21)"
                ]
            },
            { name: "submission_date", label: "Date received (blank for today)", type: "date" }
        ]
    }
};

function recordField({ name, label, options, value = "", type = "text", required }) {
    const input = options
        ? `<select class="field" name="${name}">${options.map(o => `<option ${o === value ? "selected" : ""}>${escapeHtml(o)}</option>`).join("")}</select>`
        : `<input class="field" type="${type}" name="${name}" value="${escapeHtml(value)}" ${required ? "required" : ""}>`;
    return `<label class="field-label">${label}${input}</label>`;
}

function openRecordForm(kind) {
    if (isReadOnly() || !state.backendConnected) {
        showToast(isReadOnly() ? "Auditors cannot add records." : "Start the server to add records.", "Not available");
        return;
    }
    $("record-form").dataset.kind = kind;
    $("record-form-title").textContent = RECORD_FORMS[kind].title;
    $("record-form-fields").innerHTML = RECORD_FORMS[kind].fields().map(recordField).join("");
    bootstrap.Modal.getOrCreateInstance($("recordModal")).show();
}

async function submitRecordForm(event) {
    event.preventDefault();
    const { endpoint } = RECORD_FORMS[event.target.dataset.kind];
    try {
        await api(endpoint, { method: "POST", body: Object.fromEntries(new FormData(event.target)) });
        bootstrap.Modal.getOrCreateInstance($("recordModal")).hide();
        await refreshData();
        showToast("The record was added.", "Saved");
    } catch (e) {
        showToast(e.message, "Not saved");
    }
}

// --- EXPORTS ---
/** Build RFC 4180 CSV. Text that a spreadsheet would run as a formula is made inert. */
function toCsv(rows) {
    const cell = value => {
        let text = String(value ?? "");
        if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
        return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
    };
    return rows.map(row => row.map(cell).join(",")).join("\r\n");
}

function exportCsv() {
    const headers = ["Framework", "Control ID", "Title", "Theme", "Owner", "Frequency", "Evidence Source", "Assurance Status", "Inherent Risk Score", "Residual Risk Score", "SoA Included", "Justification"];
    const rows = state.controls.map(c => {
        const risk = getControlRisk(c);
        return [
            "ISO-27001:2022", c.id, c.title, c.theme, c.owner, c.frequency, c.evidence_source, c.status,
            risk.inhScore, risk.resScore, c.soa_included ? "Yes" : "No", c.soa_justification
        ];
    });
    downloadBlob(toCsv([headers, ...rows]), "aegis_grc_iso27001_ledger.csv", "text/csv");
    showToast("Downloaded RFC-4180 CSV compliance ledger.", "CSV Exported");
}

async function exportOscal() {
    try {
        const catalog = await api("/controls/oscal_catalog.json");
        downloadBlob(JSON.stringify(catalog, null, 2), "aegis_grc_oscal_catalog.json", "application/json");
        showToast("Exported NIST OSCAL v1.1.0 JSON catalog.", "OSCAL Exported");
    } catch (e) {
        showToast(`Could not load the OSCAL catalog: ${e.message}`, "Export Failed");
    }
}

function exportSoaReport() {
    const cell = text => String(text ?? "").replace(/\|/g, "\\|").replace(/\s*\n\s*/g, " ");
    const lines = [
        "# CloudSphere Analytics Inc. - Statement of Applicability (SoA) Report",
        `Generated: ${new Date().toISOString()}`,
        "Standard: ISO/IEC 27001:2022 (Annex A 93 Controls)",
        "",
        "| ID | Title | Theme | Applicable | Justification | Assurance Status |",
        "|---|---|---|---|---|---|",
        ...state.controls.map(c =>
            `| ${c.id} | ${cell(c.title)} | ${c.theme} | ${c.soa_included ? "Yes" : "No"} | ${cell(c.soa_justification)} | ${c.status} |`)
    ];
    downloadBlob(lines.join("\n"), "aegis_statement_of_applicability.md", "text/markdown");
    showToast("Exported Statement of Applicability Markdown document.", "SoA Exported");
}

function downloadBlob(content, filename, mimeType) {
    const url = URL.createObjectURL(new Blob([content], { type: `${mimeType};charset=utf-8` }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --- DATA INGESTION ---
let currentIngestedResults = [];

function initDataIngestion() {
    const fileInput = $("ingest-file-upload");
    const dropzone = $("dropzone-csv");

    dropzone.addEventListener("dragover", e => {
        e.preventDefault();
        dropzone.classList.add("drag-active");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-active"));
    dropzone.addEventListener("drop", e => {
        e.preventDefault();
        dropzone.classList.remove("drag-active");
        readCsvFile(e.dataTransfer.files[0]);
    });
    fileInput.addEventListener("change", async () => {
        await readCsvFile(fileInput.files[0]);
        fileInput.value = ""; // Lets the same file be chosen again
    });

    $("btn-load-sample-csv").addEventListener("click", loadSampleFindings);
    $("btn-export-ingested-report").addEventListener("click", exportIngestedReportCsv);
    $("ingest-form").addEventListener("submit", e => {
        e.preventDefault();
        const finding = $("ingest-text-input").value.trim();
        if (finding) analyzeRows([{ finding, likelihood: 4, impact: 4, status: "FAILED" }]);
    });
}

async function readCsvFile(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
        showToast("Please choose a .csv spreadsheet file.", "Invalid Format");
        return;
    }
    await processUploadedCsv(await file.text());
}

async function loadSampleFindings() {
    try {
        const resp = await fetch("/data/real_vulnerabilities_dataset.csv");
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        await processUploadedCsv(await resp.text());
    } catch (err) {
        showToast(`Failed to load sample dataset: ${err.message}`, "Load Error");
    }
}

/** Parse RFC 4180 CSV, including empty cells, escaped quotes and line breaks inside quotes. */
function parseCsv(text) {
    const rows = [];
    let row = [], cell = "", quoted = false;

    const endCell = () => { row.push(cell.trim()); cell = ""; };
    const endRow = () => {
        endCell();
        if (row.some(Boolean)) rows.push(row);
        row = [];
    };

    for (let i = 0; i < text.length; i++) {
        const char = text[i];
        if (quoted) {
            if (char !== '"') cell += char;
            else if (text[i + 1] === '"') { cell += '"'; i++; }
            else quoted = false;
        }
        else if (char === '"') quoted = true;
        else if (char === ",") endCell();
        else if (char === "\n") endRow();
        else if (char !== "\r") cell += char;
    }
    endRow();
    return rows;
}

async function processUploadedCsv(csvText) {
    const [headers, ...records] = parseCsv(csvText.replace(/^\uFEFF/, ""));
    if (records.length === 0) {
        showToast("CSV file is empty or contains only headers.", "Invalid File");
        return;
    }
    await analyzeRows(records.map(cells => Object.fromEntries(headers.map((h, i) => [h, cells[i] ?? ""]))));
}

/** The backend picks out the finding, score and status columns (analyzer/assess_spreadsheet.py). */
async function analyzeRows(rows) {
    showToast(`Analyzing ${rows.length} findings with NLP Control Classifier...`, "Processing");
    try {
        const { results, skipped } = await api("/api/analyze-spreadsheet", { method: "POST", body: { rows } });
        if (results.length === 0) {
            throw new Error("No finding text found. Name the column Finding_Text, Description or Threat.");
        }
        currentIngestedResults = results;
        renderIngestResults(results);
        const skippedNote = skipped ? ` ${skipped} rows without finding text were skipped.` : "";
        showToast(`Assessed ${results.length} findings.${skippedNote}`, "Assessment Complete");
    } catch (err) {
        showToast(err.message, "Analysis Error");
    }
}

function renderIngestResults(results) {
    const count = test => results.filter(test).length;
    $("ingest-summary-row").hidden = false;
    $("btn-export-ingested-report").disabled = false;
    animateCounter($("stat-ingest-total"), results.length);
    animateCounter($("stat-ingest-high"), count(r => r.inherent_score >= HIGH_RISK_SCORE));
    animateCounter($("stat-ingest-gaps"), count(r => r.control_status !== "PASSED"));
    animateCounter($("stat-ingest-safe"), count(r => r.residual_score < HIGH_RISK_SCORE));

    renderRows("ingest-table-body", results, 7, "No findings.", r => `
        <tr>
            <td>${idTag(r.finding_id)}</td>
            <td>${escapeHtml(r.finding_text)}</td>
            <td>${escapeHtml(r.predicted_control_id)}<small>${escapeHtml(r.control_name)}</small><small>${r.model_confidence}% confidence</small></td>
            <td>${riskBadge(r.inherent_score, r.inherent_likelihood, r.inherent_impact)}</td>
            <td>${escapeHtml(r.gap_detected)}<small>${r.control_effectiveness_pct}% effective</small></td>
            <td>${riskBadge(r.residual_score)}</td>
            <td>${escapeHtml(r.recommendation)}</td>
        </tr>`);
}

function exportIngestedReportCsv() {
    const columns = {
        Finding_ID: "finding_id",
        Finding_Description: "finding_text",
        Predicted_ISO27001_Control: "predicted_control_id",
        Control_Name: "control_name",
        ML_Confidence_Pct: "model_confidence",
        Inherent_Likelihood: "inherent_likelihood",
        Inherent_Impact: "inherent_impact",
        Inherent_Score: "inherent_score",
        Inherent_Risk_Tier: "inherent_tier",
        Control_Status: "control_status",
        Control_Gap_Assessment: "gap_detected",
        Control_Effectiveness_Pct: "control_effectiveness_pct",
        Residual_Score: "residual_score",
        Residual_Risk_Tier: "residual_tier",
        Remediation_Playbook: "recommendation"
    };
    const rows = currentIngestedResults.map(r => Object.values(columns).map(key => r[key]));
    downloadBlob(toCsv([Object.keys(columns), ...rows]), "remediated_grc_audit_assessment.csv", "text/csv");
    showToast("Exported remediated assessment report as CSV.", "CSV Exported");
}

window.addEventListener("DOMContentLoaded", init);
