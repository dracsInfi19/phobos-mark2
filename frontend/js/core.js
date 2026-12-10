/* Phobos - shared state, helpers and dashboard */
window.CD = (function () {
  const state = {
    meta: null,
    ports: [],
    boardId: null,
    items: [],
    uid: 1,
    plan: null,
    planLoading: false,
    tab: "dashboard",
    monitorBaud: 115200,
    serialBoardId: "",
    ws: null,
    serialOpen: false,
    serialPort: null,
    serialIssues: [],
    libCategory: "All",
    libSearch: "",
    healthTree: null,
    healthNode: null,
    healthHistory: [],
    buildBusy: false,
    toolbox: null,
    cloudMode: false,
    cloudNote: "",
  };

  const COLORS = ["#49d7ff", "#b18aff", "#3ddc97", "#f6c453", "#ff6b81", "#76a9ff", "#f08bb4", "#8be9bd", "#ffa46b", "#9ad0ff"];
  const SEV_LABEL = { critical: "Critical", warning: "Warning", info: "Note" };
  const SEV_MARK = { critical: "!", warning: "!", info: "i" };
  const PAGES = {
    dashboard: ["Dashboard", "Find out why your board, sensor or upload is failing."],
    setup: ["Setup Check", "Pin, voltage and power validation before you wire anything."],
    serial: ["Serial Doctor", "Live serial monitor with automatic failure diagnosis."],
    code: ["Code Doctor", "Static checks for common sketch bugs, plus an upload error decoder."],
    library: ["Library Guide", "The right library for every supported component."],
    health: ["Board Health", "A guided triage for a board that will not cooperate."],
  };

  function $(sel, root) {
    if (!sel) return null;
    if (typeof sel !== "string") return sel;
    // Accept "id", "#id" and plain CSS selectors so every module can share this.
    const scope = root || document;
    if (/^#?[A-Za-z][\w-]*$/.test(sel)) {
      const id = sel[0] === "#" ? sel.slice(1) : sel;
      return scope.getElementById ? scope.getElementById(id) : scope.querySelector("#" + id);
    }
    return scope.querySelector(sel);
  }
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  async function api(path, opts) {
    const res = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, opts || {}));
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-json error */ }
    if (!res.ok) {
      const msg = (data && (data.error || data.detail)) || res.statusText || "Request failed";
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return data;
  }

  function toast(message, type) {
    const box = $("toasts");
    if (!box) return;
    const node = document.createElement("div");
    node.className = "toast " + (type || "");
    node.textContent = message;
    box.appendChild(node);
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transform = "translateY(6px)";
      setTimeout(() => node.remove(), 220);
    }, 4200);
  }

  function debounce(fn, wait) {
    let timer = null;
    return function () {
      const args = arguments;
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(null, args), wait);
    };
  }

  function boardById(id) {
    return (state.meta && state.meta.boards.find((b) => b.id === id)) || null;
  }

  function componentById(id) {
    return (state.meta && state.meta.components.find((c) => c.id === id)) || null;
  }

  function colorFor(index) {
    return COLORS[index % COLORS.length];
  }

  function badge(sev) {
    const s = sev || "info";
    return `<span class="badge ${s}">${SEV_LABEL[s] || s}</span>`;
  }

  function issueCard(issue) {
    const sev = issue.severity || "warning";
    const fixes = (issue.fixes || []);
    const line = issue.line ? `<span class="issue-line-badge">line ${issue.line}</span>` : "";
    const matched = issue.matched
      ? `<div class="issue-matched">${esc(issue.matched)}</div>` : "";
    const fixList = fixes.length
      ? `<ul class="issue-fixes">${fixes.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>` : "";
    return `<article class="issue-card ${sev}">
      <div class="issue-head">
        <span class="issue-title">${esc(issue.title || "Issue")}</span>
        <div class="head-actions">${line}${badge(sev)}</div>
      </div>
      ${issue.explanation ? `<p class="issue-explanation">${esc(issue.explanation)}</p>` : ""}
      ${matched}${fixList}
    </article>`;
  }

  function setTab(tab) {
    if (!PAGES[tab]) return;
    state.tab = tab;
    $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + tab));
    const page = PAGES[tab];
    $("pageTitle").textContent = page[0];
    $("pageSub").textContent = page[1];
    try { history.replaceState(null, "", "#" + tab); } catch (e) { /* ignore */ }
    if (tab === "setup" && window.CD.setup) window.CD.setup.refresh();
    if (tab === "library" && window.CD.library) window.CD.library.refresh();
    if (tab === "health" && window.CD.health) window.CD.health.refresh();
  }

  function initNav() {
    $$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => setTab(btn.dataset.tab)));
    document.addEventListener("click", (ev) => {
      const target = ev.target.closest("[data-goto]");
      if (target) {
        ev.preventDefault();
        setTab(target.dataset.goto);
      }
    });
  }

  function renderPortChip() {
    const chip = $("portChip");
    const dot = $("portChipDot");
    const text = $("portChipText");
    if (!chip) return;
    if (state.cloudMode) {
      dot.className = "dot warn";
      text.textContent = "Hosted demo - no USB";
      chip.title = state.cloudNote || "USB serial is only available when Phobos runs on your own laptop.";
      return;
    }
    if (state.serialOpen && state.serialPort) {
      dot.className = "dot live";
      text.textContent = state.serialPort + " connected";
      chip.title = "Serial session active - click to open Serial Doctor";
    } else if (state.ports.length) {
      dot.className = "dot ok";
      text.textContent = state.ports.length + (state.ports.length === 1 ? " port: " : " ports: ") + state.ports[0].device;
      chip.title = state.ports.map((p) => `${p.device} - ${p.description}`).join("\n");
    } else {
      dot.className = "dot bad";
      text.textContent = "No serial port found";
      chip.title = "Check the USB cable and driver";
    }
  }

  function renderDashboardPorts() {
    const box = $("dashPorts");
    if (!box) return;
    if (state.cloudMode) {
      box.innerHTML = `<div class="empty-state small"><strong>Hosted demo: no USB access</strong>
        <span>${esc(state.cloudNote || "USB serial is unavailable here.")}</span>
        <span>Wiring checks, code lint, pasted-log diagnosis and the library guide still work.</span></div>`;
      return;
    }
    if (!state.ports.length) {
      box.innerHTML = `<div class="empty-state small"><strong>No USB serial device found</strong>
        <span>The board may use a charge-only cable, be unpowered, or need a CH340/CP210x driver.</span>
        <button class="link-btn" data-goto="health">Run board health check</button></div>`;
      return;
    }
    box.innerHTML = state.ports.map((p) => {
      const cands = (p.candidates || []).slice(0, 2).map((c) =>
        `<span class="tag ${c.confidence >= 0.9 ? "hot" : ""}">${esc(c.name)} ${Math.round(c.confidence * 100)}%</span>`
      ).join("");
      const num = (p.device || "").replace(/^COM/i, "").replace(/^\/dev\//, "");
      return `<div class="port-item">
        <div class="port-icon">${esc(num.slice(0, 4) || "USB")}</div>
        <div>
          <strong>${esc(p.device)}</strong>
          <div class="port-meta">${esc(p.description || "USB serial device")}${p.vid ? ` - ${esc(p.vid)}:${esc(p.pid)}` : ""}</div>
          ${cands ? `<div class="port-candidates">${cands}</div>` : `<div class="port-candidates"><span class="tag">Board not identified - pick it manually</span></div>`}
        </div>
      </div>`;
    }).join("");
  }

  function renderToolbox() {
    const box = $("dashToolbox");
    const mini = $("toolboxBadge");
    const tb = state.meta ? state.meta.toolbox : null;
    if (state.cloudMode) {
      if (mini) {
        mini.innerHTML = `<span class="dot warn"></span><span>Hosted demo - no build tools</span>`;
        mini.title = state.cloudNote || "Run Phobos locally to compile and upload.";
      }
      if (box) {
        box.innerHTML = `<div class="tool-row"><span class="dot warn"></span><strong>Hosted demo</strong></div>
           <div class="muted small">Compile and upload need arduino-cli on your own machine.</div>
           <div class="muted small">Wiring, code lint, log diagnosis and libraries work here.</div>
           <button class="link-btn" data-goto="code">Open Code Doctor</button>`;
      }
      return;
    }
    if (mini && tb) {
      mini.innerHTML = tb.installed
        ? `<span class="dot ok"></span><span>arduino-cli ready</span>`
        : `<span class="dot warn"></span><span>arduino-cli not installed</span>`;
      mini.title = tb.installed ? (tb.path || "") : "Compile and upload from Phobos needs arduino-cli";
    }
    if (!box || !tb) return;
    box.innerHTML = tb.installed
      ? `<div class="tool-row"><span class="dot ok"></span><strong>arduino-cli ready</strong></div>
         <div class="muted small">One-click compile and upload are available in Code Doctor.</div>
         ${tb.version ? `<code>${esc(tb.version)}</code>` : ""}`
      : `<div class="tool-row"><span class="dot warn"></span><strong>arduino-cli not installed</strong></div>
         <div class="muted small">Everything except one-click build/upload still works.</div>
         <code>winget install --id ArduinoSA.CLI -e</code>
         <button class="link-btn" data-goto="code">Open Code Doctor</button>`;
  }

  function renderStats() {
    if (!state.meta) return;
    const values = [state.meta.board_count, state.meta.component_count, state.meta.rule_count + state.meta.code_rule_count];
    $$("#dashStats .stat-value").forEach((node, i) => { node.textContent = values[i]; });
  }

  function fillBoardSelect(id, placeholder) {
    const sel = $(id);
    if (!sel || !state.meta) return;
    const prev = sel.value;
    sel.innerHTML = (placeholder ? `<option value="">${esc(placeholder)}</option>` : "") +
      state.meta.boards.map((b) => `<option value="${esc(b.id)}">${esc(b.name)}</option>`).join("");
    if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }

  function fillPortSelect(id, emptyLabel) {
    const sel = $(id);
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">${esc(emptyLabel || "Select port")}</option>` +
      state.ports.map((p) => {
        const desc = p.description ? ` - ${p.description}` : "";
        const vid = p.vid ? ` (${p.vid}:${p.pid})` : "";
        return `<option value="${esc(p.device)}">${esc(p.device + desc + vid)}</option>`;
      }).join("");
    if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
    else if (state.ports.length && !sel.value) sel.value = state.ports[0].device;
  }

  async function refreshPorts(silent) {
    if (state.cloudMode) {
      state.ports = [];
      renderPortChip();
      renderDashboardPorts();
      fillPortSelect("portSelect", "Not available in the hosted demo");
      fillPortSelect("buildPort", "Not available in the hosted demo");
      renderToolbox();
      document.dispatchEvent(new CustomEvent("cd:ports"));
      if (!silent) toast(state.cloudNote || "USB serial is only available when Phobos runs locally.", "bad");
      return;
    }
    try {
      const data = await api("/api/ports");
      state.ports = data.ports || [];
      renderPortChip();
      renderDashboardPorts();
      fillPortSelect("portSelect", "Select a port");
      fillPortSelect("buildPort", "Select port");
      document.dispatchEvent(new CustomEvent("cd:ports"));
      if (!silent) {
        toast(state.ports.length ? `${state.ports.length} serial port(s) found` : "No serial port found - check the cable and driver", state.ports.length ? "ok" : "bad");
      }
    } catch (err) {
      if (!silent) toast("Could not list serial ports: " + err.message, "bad");
    }
  }

  function applyMode(meta) {
    state.cloudMode = !!(meta && (meta.cloud || meta.mode === "cloud"));
    state.cloudNote = (meta && meta.cloud_note) || "";
    if (state.cloudMode) {
      const foot = $("privacyNote");
      if (foot) foot.textContent = "Hosted demo: readings stay in your browser. USB serial needs the local app.";
      const off = $("offlineNote");
      if (off) off.textContent = "Hosted demo - USB needs localhost";
      const banner = document.createElement("div");
      banner.className = "cloud-banner";
      banner.innerHTML = `<span class="dot warn"></span>
        <span><strong>Hosted demo.</strong> This deployment cannot reach a USB port. Wiring checks,
        code lint, pasted-log diagnosis, the library guide and the health tree still work.
        For live serial and upload, run <code>python app.py</code> on your laptop.</span>`;
      const main = document.querySelector(".main");
      const header = main && main.querySelector(".topbar");
      if (main) main.insertBefore(banner, header || main.firstChild);
    }
    renderPortChip();
    renderToolbox();
    renderDashboardPorts();
  }

  function initCommon() {
    initNav();
    const chip = $("portChip");
    if (chip) chip.addEventListener("click", () => setTab("serial"));
    ["refreshPortsBtn", "dashRefresh"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", () => refreshPorts(false));
    });
    renderPortChip();
  }

  return {
    state, $, $$, esc, api, toast, debounce, badge, issueCard, setTab,
    boardById, componentById, colorFor, renderPortChip, renderDashboardPorts,
    renderToolbox, renderStats, fillBoardSelect, fillPortSelect, refreshPorts,
    applyMode, initCommon, SEV_LABEL, SEV_MARK,
  };
})();
