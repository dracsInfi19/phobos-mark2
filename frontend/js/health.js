/* Phobos - guided board triage */
window.CD.health = (function () {
  const S = window.CD.state;
  const $ = window.CD.$;
  const esc = window.CD.esc;
  let initialized = false;
  let loading = false;

  function init() {
    if (initialized) return;
    initialized = true;
    $("#restartHealth").addEventListener("click", restart);
    $("#healthWizard").addEventListener("click", (ev) => {
      const option = ev.target.closest(".option-btn");
      if (option) {
        choose(option.dataset.next, option.dataset.label);
        return;
      }
      const again = ev.target.closest("[data-restart]");
      if (again) restart();
    });
  }

  async function ensureTree() {
    if (S.healthTree || loading) return;
    loading = true;
    try {
      S.healthTree = await window.CD.api("/api/health/tree");
      S.healthNode = S.healthTree.start;
      S.healthHistory = [];
      render();
    } catch (err) {
      $("#healthWizard").innerHTML = `<div class="empty-state"><strong>Could not load the triage tree</strong>
        <span>${esc(err.message)}</span></div>`;
    } finally {
      loading = false;
    }
  }

  function refresh() {
    if (!initialized) init();
    ensureTree();
    if (S.healthTree) render();
  }

  function choose(next, label) {
    if (!S.healthTree || !S.healthTree.nodes[next]) {
      window.CD.toast("That branch is missing from the knowledge base.", "bad");
      return;
    }
    S.healthHistory.push(label);
    S.healthNode = next;
    render();
  }

  function restart() {
    if (!S.healthTree) return;
    S.healthNode = S.healthTree.start;
    S.healthHistory = [];
    render();
  }

  function render() {
    if (!S.healthTree) {
      $("#healthWizard").innerHTML = `<div class="empty-state"><strong>Loading guided checks...</strong></div>`;
      return;
    }
    const node = S.healthTree.nodes[S.healthNode] || S.healthTree.nodes[S.healthTree.start];
    const box = $("#healthWizard");
    renderTrail();
    if (node.outcome) {
      box.innerHTML = renderOutcome(node.outcome);
      return;
    }
    box.innerHTML = `<div class="wizard">
      <div class="wizard-q">${esc(node.question)}</div>
      ${node.hint ? `<div class="wizard-hint">${esc(node.hint)}</div>` : ""}
      <div class="wizard-options">
        ${(node.options || []).map((o) =>
          `<button class="option-btn" data-next="${esc(o.next)}" data-label="${esc(o.label)}">${esc(o.label)}</button>`).join("")}
      </div>
      <button class="btn wizard-restart" data-restart="1">Start over</button>
    </div>`;
  }

  function renderTrail() {
    const trail = $("#healthTrail");
    if (!S.healthHistory.length) {
      trail.innerHTML = `<span class="trail-item last">Start</span>`;
      return;
    }
    const items = ["Start", ...S.healthHistory].slice(-6);
    trail.innerHTML = items.map((label, i) =>
      `<span class="trail-item ${i === items.length - 1 ? "last" : ""}">${esc(label.length > 30 ? label.slice(0, 28) + "..." : label)}</span>`).join("");
  }

  function renderOutcome(o) {
    const sev = o.severity || "warning";
    const causes = (o.likely_causes || []).length
      ? `<ul>${o.likely_causes.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`
      : `<p class="muted small">No specific cause list for this branch.</p>`;
    const steps = (o.steps || []).map((s) => `<li>${esc(s)}</li>`).join("");
    return `<div class="outcome">
      <div class="warn-head">${window.CD.badge(sev)}<h3>${esc(o.title)}</h3></div>
      <p class="outcome-summary">${esc(o.summary)}</p>
      <div class="outcome-cols">
        <div class="outcome-box"><h4>Likely causes</h4>${causes}</div>
        <div class="outcome-box"><h4>What to do</h4><ol>${steps}</ol></div>
      </div>
      <div class="head-actions">
        <button class="btn" data-restart="1">Start over</button>
        <button class="link-btn" data-goto="setup">Check my wiring</button>
        <button class="link-btn" data-goto="code">Check code / upload error</button>
        <button class="link-btn" data-goto="serial">Open serial monitor</button>
      </div>
    </div>`;
  }

  return { init, refresh };
})();
