/* Phobos - setup / wiring checker */
window.CD.setup = (function () {
  const S = window.CD.state;
  const $ = window.CD.$;
  const esc = window.CD.esc;
  let category = "All";
  let search = "";
  let autoPlan = null;
  let pendingReplan = false;
  let initialized = false;

  function init() {
    if (initialized) return;
    initialized = true;
    autoPlan = window.CD.debounce(planNow, 320);
    renderBoards();
    renderCategories();
    renderPicker();
    renderSelected();
    bind();
    if (S.boardId) {
      const selected = document.querySelector(`#boardGrid .board-card[data-id="${S.boardId}"]`);
      if (selected) selected.classList.add("active");
      renderBoardSummary();
    }
  }

  function bind() {
    $("#boardGrid").addEventListener("click", (ev) => {
      const card = ev.target.closest(".board-card");
      if (!card) return;
      if (S.boardId === card.dataset.id) return;
      S.boardId = card.dataset.id;
      S.items.forEach((item) => { item.overrides = {}; });
      try { localStorage.setItem("cd.board", S.boardId); } catch (e) { /* ignore */ }
      document.querySelectorAll("#boardGrid .board-card").forEach((c) =>
        c.classList.toggle("active", c.dataset.id === S.boardId));
      renderBoardSummary();
      renderSelected();
      planNow();
      if (window.CD.code) window.CD.code.syncBoard(S.boardId);
    });

    $("#componentSearch").addEventListener("input", (ev) => {
      search = ev.target.value.toLowerCase();
      renderPicker();
    });

    $("#categoryFilter").addEventListener("click", (ev) => {
      const chip = ev.target.closest(".chip");
      if (!chip) return;
      category = chip.dataset.cat;
      renderCategories();
      renderPicker();
    });

    $("#componentPicker").addEventListener("click", (ev) => {
      const item = ev.target.closest(".picker-item");
      if (!item) return;
      addComponent(item.dataset.id);
    });

    $("#selectedItems").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".sel-remove");
      if (!btn) return;
      const uid = Number(btn.dataset.uid);
      S.items = S.items.filter((i) => i.uid !== uid);
      renderPicker();
      renderSelected();
      if (S.items.length) autoPlan();
      else clearPlan();
    });

    $("#clearSetup").addEventListener("click", () => {
      S.items = [];
      S.plan = null;
      renderPicker();
      renderSelected();
      clearPlan();
    });

    $("#planBtn").addEventListener("click", planNow);

    $("#wiringTable").addEventListener("change", (ev) => {
      const sel = ev.target.closest(".pin-select");
      if (!sel) return;
      const uid = Number(sel.dataset.uid);
      const item = S.items.find((i) => i.uid === uid);
      if (!item) return;
      const signal = sel.dataset.signal;
      if (sel.value) item.overrides[signal] = sel.value;
      else delete item.overrides[signal];
      autoPlan();
    });

    $("#copyWiring").addEventListener("click", copyWiring);
    $("#downloadReport").addEventListener("click", downloadReport);
  }

  function renderBoards() {
    const box = $("#boardGrid");
    if (!S.meta) return;
    box.innerHTML = S.meta.boards.map((b) => `
      <button class="board-card ${b.id === S.boardId ? "active" : ""}" data-id="${esc(b.id)}">
        <strong>${esc(b.short)}</strong>
        <span class="bc-meta">${esc(b.mcu)} - ${b.logic_voltage}V logic</span>
        <span class="bc-v">${esc(b.family_label)}</span>
      </button>`).join("");
  }

  function renderBoardSummary() {
    const box = $("#boardSummary");
    const board = window.CD.boardById(S.boardId);
    if (!board) {
      box.textContent = "No board selected yet.";
      return;
    }
    const pins = Object.keys(board.pins).length;
    box.innerHTML = `<strong>${esc(board.name)}</strong> - ${esc(board.mcu)} - ${board.logic_voltage}V logic - ${pins} mapped pins
      ${board.boot_note ? `<br><span class="small">${esc(board.boot_note)}</span>` : ""}`;
  }

  function renderCategories() {
    const box = $("#categoryFilter");
    if (!S.meta) return;
    const cats = ["All", ...S.meta.categories];
    box.innerHTML = cats.map((c) =>
      `<button class="chip ${c === category ? "active" : ""}" data-cat="${esc(c)}">${esc(c)}</button>`).join("");
  }

  function renderPicker() {
    const box = $("#componentPicker");
    if (!S.meta) return;
    const list = S.meta.components.filter((c) => {
      if (category !== "All" && c.category !== category) return false;
      if (!search) return true;
      return (c.name + " " + c.interface + " " + c.id + " " + (c.category || "")).toLowerCase().includes(search);
    });
    if (!list.length) {
      box.innerHTML = `<div class="picker-empty">No component matches that search.</div>`;
      return;
    }
    box.innerHTML = list.map((c) => {
      const count = S.items.filter((i) => i.componentId === c.id).length;
      return `<button class="picker-item ${count ? "added" : ""}" data-id="${esc(c.id)}" title="${esc(c.interface)}">
        <span>${esc(c.name)}${count > 1 ? ` <em>(x${count})</em>` : count ? " (added)" : ""}</span>
        <span class="p-plus">${count ? "+" : "+"}</span>
      </button>`;
    }).join("");
  }

  function addComponent(id) {
    if (!S.meta) return;
    const comp = window.CD.componentById(id);
    if (!comp) return;
    if (S.items.length >= 24) {
      window.CD.toast("That is already a lot of components. Remove one first.", "bad");
      return;
    }
    S.items.push({ uid: S.uid++, componentId: id, overrides: {} });
    renderPicker();
    renderSelected();
    if (!S.boardId) window.CD.toast("Now pick the board you are using.", "");
    autoPlan();
  }

  function renderSelected() {
    const box = $("#selectedItems");
    if (!S.items.length) {
      box.innerHTML = `<p class="muted">Add at least one component to check the wiring.</p>`;
      $("#planBtn").disabled = true;
      return;
    }
    $("#planBtn").disabled = !S.boardId || S.planLoading;
    box.innerHTML = S.items.map((item, index) => {
      const comp = window.CD.componentById(item.componentId);
      if (!comp) return "";
      return `<div class="sel-item">
        <span class="sel-dot" style="background:${window.CD.colorFor(index)}"></span>
        <span class="sel-body">
          <strong>${esc(comp.name)}</strong>
          <span>${esc(comp.interface)} - ${comp.voltage[0]}-${comp.voltage[1]}V</span>
        </span>
        <button class="sel-remove" data-uid="${item.uid}" title="Remove">x</button>
      </div>`;
    }).join("");
  }

  async function planNow() {
    if (!S.boardId) {
      window.CD.toast("Pick your board first.", "bad");
      window.CD.setTab("setup");
      return;
    }
    if (!S.items.length) {
      clearPlan();
      return;
    }
    if (S.planLoading) {
      pendingReplan = true;
      return;
    }
    S.planLoading = true;
    const btn = $("#planBtn");
    btn.disabled = true;
    btn.textContent = "Checking wiring...";
    try {
      const payload = {
        board_id: S.boardId,
        items: S.items.map((i) => ({ component_id: i.componentId, overrides: i.overrides || {} })),
      };
      const plan = await window.CD.api("/api/wiring/plan", {
        method: "POST", body: JSON.stringify(payload),
      });
      S.plan = plan;
      renderPlan(plan);
    } catch (err) {
      window.CD.toast("Wiring check failed: " + err.message, "bad");
    } finally {
      S.planLoading = false;
      btn.disabled = false;
      btn.textContent = "Check wiring";
      if (pendingReplan) {
        pendingReplan = false;
        planNow();
      }
    }
  }

  function clearPlan() {
    S.plan = null;
    const summary = $("#planSummary");
    summary.className = "plan-summary card empty";
    summary.innerHTML = `<div class="empty-state"><strong>Wiring verdict appears here</strong>
      <span>Pick a board and components, then Phobos assigns pins and flags voltage, power and address conflicts.</span></div>`;
    $("#pinMapCard").hidden = true;
    $("#wiringCard").hidden = true;
    $("#warnings").innerHTML = "";
  }

  function renderPlan(plan) {
    const s = plan.summary;
    const summary = $("#planSummary");
    const level = s.critical ? "critical" : s.warning ? "warning" : "ok";
    const icon = level === "ok" ? "OK" : "!";
    const message = s.critical
      ? `${s.critical} critical issue${s.critical > 1 ? "s" : ""} must be fixed before powering up.`
      : s.warning
        ? `No blocking faults, but ${s.warning} warning${s.warning > 1 ? "s" : ""} need a look.`
        : "No electrical conflicts detected. The wiring is safe to build.";
    summary.className = "plan-summary card";
    summary.innerHTML = `<div class="verdict ${level}">
        <div class="verdict-icon">${icon}</div>
        <div><strong>${esc(message)}</strong>
        <p>${s.connections} connections checked on ${esc(plan.board.name)} - ${esc(plan.board.mcu)}.</p></div>
      </div>
      <div class="summary-counts">
        <span class="summary-count critical"><b>${s.critical}</b> critical</span>
        <span class="summary-count warning"><b>${s.warning}</b> warnings</span>
        <span class="summary-count info"><b>${s.info}</b> notes</span>
      </div>`;

    $("#pinMapCard").hidden = false;
    $("#wiringCard").hidden = false;
    renderPinMap(plan);
    renderWiring(plan);
    renderWarnings(plan);
    renderRails(plan);
    renderSelected();
  }

  function renderPinMap(plan) {
    const board = plan.board;
    const used = new Map();
    plan.items.forEach((item, index) => {
      const color = window.CD.colorFor(index);
      item.connections.forEach((c) => {
        if (!c.pin) return;
        if (!used.has(c.pin)) used.set(c.pin, []);
        used.get(c.pin).push({ color, name: item.name, signal: c.signal, type: c.type });
      });
    });
    const bad = new Set();
    plan.warnings.forEach((w) => {
      if (w.severity === "critical") (w.pins || []).forEach((p) => bad.add(p));
    });
    $("#pinMapHint").innerHTML = `${board.groups.length} groups - ${board.logic_voltage}V logic`;
    $("#pinMap").innerHTML = board.groups.map((group) => `
      <div class="pin-group">
        <span class="pin-group-name">${esc(group.name)}</span>
        <div class="pin-chips">${group.pins.map((pid) => {
          const info = board.pins[pid] || { caps: [], label: pid };
          const users = used.get(pid) || [];
          const isPower = info.caps.includes("power") || info.caps.includes("ground");
          let cls = "pin-chip";
          let style = "";
          if (users.length && !isPower) {
            cls += " used";
            style = `background:${users[0].color};border-color:${users[0].color}`;
          }
          if (isPower && users.length) cls += " power";
          if (bad.has(pid)) cls += " bad";
          const tip = [
            `${info.label || pid}${info.code != null ? " (code " + info.code + ")" : ""}`,
            (info.caps || []).join(", "),
            info.note || "",
            users.length ? "Used by: " + users.map((u) => `${u.name} ${u.signal}`).join(", ") : "Free",
          ].filter(Boolean).join(" | ");
          return `<span class="${cls}" style="${style}" title="${esc(tip)}">${esc(info.label || pid)}</span>`;
        }).join("")}</div>
      </div>`).join("");
  }

  function renderWiring(plan) {
    const board = plan.board;
    const bad = new Set();
    plan.warnings.forEach((w) => {
      if (w.severity === "critical" || w.severity === "warning") (w.pins || []).forEach((p) => bad.add(p));
    });
    $("#wiringTable").innerHTML = plan.items.map((item, index) => {
      const color = window.CD.colorFor(index);
      const rows = item.connections.map((c) => {
        const noteBits = [];
        if (c.note) noteBits.push(c.note);
        if (c.type === "power" && c.rail) noteBits.push("powered from " + c.rail);
        if (c.drives_5v) noteBits.push("5V output");
        const note = noteBits.join(" - ");
        let pinCell;
        if (c.type === "power" || c.type === "ground") {
          pinCell = `<span class="pin-fixed ${bad.has(c.pin) ? "pin-warn" : ""}">${esc(c.pin || "?")}</span>`;
        } else {
          const allowed = c.allowed_pins || [];
          const opts = allowed.slice();
          if (c.pin && !opts.includes(c.pin)) opts.unshift(c.pin);
          pinCell = `<select class="pin-select ${bad.has(c.pin) ? "pin-warn" : ""}"
              data-uid="${S.items[index] ? S.items[index].uid : ""}" data-signal="${esc(c.signal)}">
            ${opts.map((pid) => {
              const info = board.pins[pid] || { label: pid };
              return `<option value="${esc(pid)}" ${pid === c.pin ? "selected" : ""}>${esc(info.label || pid)}</option>`;
            }).join("")}
          </select>`;
        }
        return `<tr><td class="sig">${esc(c.signal)}</td><td>${pinCell}</td><td class="conn-note">${esc(note)}</td></tr>`;
      }).join("");
      const libs = (item.libraries || []).map((l) => esc(l.name)).join(", ");
      return `<div class="wiring-block">
        <div class="wiring-head">
          <span class="sel-dot" style="background:${color};width:8px;height:8px;border-radius:50%"></span>
          <strong>${esc(item.name)}</strong>
          <span class="tag">${esc(item.interface || "")}</span>
        </div>
        <table class="wiring-table">
          <thead><tr><th>Signal</th><th>Board pin</th><th>Note</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        ${item.pullup ? `<div class="conn-note" style="margin-top:6px">Pull-up: ${esc(item.pullup)}</div>` : ""}
        ${libs ? `<div class="conn-note" style="margin-top:4px">Libraries: ${libs}</div>` : ""}
      </div>`;
    }).join("");
  }

  function renderWarnings(plan) {
    const box = $("#warnings");
    if (!plan.warnings.length) {
      box.innerHTML = `<div class="warn-card info"><div class="warn-head">${window.CD.badge("info")}<strong>Nothing electrical to fix</strong></div>
        <p>This combination passed the pin, voltage, address and power checks.</p></div>`;
      return;
    }
    box.innerHTML = plan.warnings.map((w) => `
      <div class="warn-card ${w.severity}">
        <div class="warn-head">${window.CD.badge(w.severity)}<strong>${esc(w.title)}</strong></div>
        <p>${esc(w.detail)}</p>
        ${w.fix ? `<div class="warn-fix"><b>Fix:</b> ${esc(w.fix)}</div>` : ""}
      </div>`).join("");
  }

  function renderRails(plan) {
    const usage = plan.rail_usage || {};
    const rows = Object.entries(usage).map(([rid, u]) => {
      const ratio = u.max_ma ? Math.min(100, (u.used_ma / u.max_ma) * 100) : 0;
      const cls = ratio > 100 ? "bad" : ratio > 75 ? "warn" : "";
      return `<div class="rail-row">
        <span class="rail-label">${esc(rid)} ${u.voltage}V</span>
        <span class="rail-bar"><span class="rail-fill ${cls}" style="width:${Math.max(ratio, 2)}%"></span></span>
        <span class="rail-val">${Math.round(u.used_ma)}/${u.max_ma} mA</span>
      </div>`;
    }).join("");
    $("#railUsage").innerHTML = rows
      ? `<div class="pin-group-name" style="margin-top:4px">Power budget</div>${rows}` : "";
  }

  function wiringText(plan) {
    const lines = [`Wiring - ${plan.board.name}`];
    plan.items.forEach((item) => {
      lines.push("", item.name);
      item.connections.forEach((c) => {
        lines.push(`  ${c.signal} -> ${c.pin || "UNASSIGNED"}`);
      });
    });
    return lines.join("\n");
  }

  async function copyWiring() {
    if (!S.plan) return;
    try {
      await navigator.clipboard.writeText(wiringText(S.plan));
      window.CD.toast("Wiring copied to clipboard", "ok");
    } catch (e) {
      window.CD.toast("Clipboard blocked by the browser", "bad");
    }
  }

  function downloadReport() {
    if (!S.plan) return;
    const blob = new Blob([S.plan.report_md || wiringText(S.plan)], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `wiring-${S.plan.board.id}.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function refresh() {
    if (!initialized) init();
    if (S.plan) renderPlan(S.plan);
    else if (S.items.length && S.boardId) planNow();
  }

  return { init, refresh, planNow };
})();
