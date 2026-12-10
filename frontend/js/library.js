/* Phobos - library guide */
window.CD.library = (function () {
  const S = window.CD.state;
  const $ = window.CD.$;
  const esc = window.CD.esc;
  let category = "All";
  let search = "";
  let initialized = false;

  function init() {
    if (initialized) return;
    initialized = true;
    bind();
    renderCategories();
    render();
  }

  function bind() {
    $("#libSearch").addEventListener("input", (ev) => {
      search = ev.target.value.toLowerCase();
      render();
    });
    $("#libCategories").addEventListener("click", (ev) => {
      const chip = ev.target.closest(".chip");
      if (!chip) return;
      category = chip.dataset.cat;
      renderCategories();
      render();
    });
    $("#libGrid").addEventListener("click", async (ev) => {
      const btn = ev.target.closest("[data-copy]");
      if (!btn) return;
      const comp = window.CD.componentById(btn.dataset.copy);
      if (!comp || !comp.lib_deps || !comp.lib_deps.length) return;
      try {
        await navigator.clipboard.writeText(comp.lib_deps.join("\n"));
        window.CD.toast("PlatformIO lib_deps copied", "ok");
      } catch (err) {
        window.CD.toast("Clipboard blocked by the browser", "bad");
      }
    });
  }

  function renderCategories() {
    if (!S.meta) return;
    const cats = ["All", ...S.meta.categories];
    $("#libCategories").innerHTML = cats.map((c) =>
      `<button class="chip ${c === category ? "active" : ""}" data-cat="${esc(c)}">${esc(c)}</button>`).join("");
  }

  function render() {
    const box = $("#libGrid");
    if (!S.meta || !box) return;
    const list = S.meta.components.filter((c) => {
      if (category !== "All" && c.category !== category) return false;
      if (!search) return true;
      const hay = [c.name, c.interface, c.category, c.id,
        ...(c.libraries || []).map((l) => l.name + " " + (l.author || ""))].join(" ").toLowerCase();
      return hay.includes(search);
    });
    if (!list.length) {
      box.innerHTML = `<div class="lib-empty">No component matches that search. Try "DHT", "OLED" or "servo".</div>`;
      return;
    }
    box.innerHTML = list.map((c) => {
      const libs = (c.libraries || []).map((l) => `
        <div class="lib-row">
          <strong>${esc(l.name)}</strong>
          <span>${esc(l.author || "")}${l.builtin ? " - built in" : ""}</span>
          ${l.note ? `<span class="lib-deps">${esc(l.note)}</span>` : ""}
        </div>`).join("");
      const deps = (c.lib_deps || []).length
        ? `<div class="lib-row"><strong>PlatformIO</strong><span class="lib-deps">lib_deps = ${c.lib_deps.map(esc).join(", ")}</span></div>`
        : "";
      const mistakes = (c.mistakes || []).length
        ? `<details><summary>Common mistakes (${c.mistakes.length})</summary><ul>${c.mistakes.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details>`
        : "";
      const notes = (c.notes || []).map((n) => `<div class="lib-notes">${esc(n)}</div>`).join("");
      const copy = (c.lib_deps || []).length
        ? `<button class="btn tiny" data-copy="${esc(c.id)}">Copy lib_deps</button>`
        : `<span class="tag">No library needed</span>`;
      return `<article class="lib-card">
        <div>
          <h3>${esc(c.name)}</h3>
          <div class="lib-sub">${esc(c.category)} - ${esc(c.interface)} - ${c.voltage[0]}-${c.voltage[1]}V</div>
        </div>
        <div class="lib-tagline">
          <span class="tag">${esc(c.category)}</span>
          <span class="tag">${c.voltage[0]}-${c.voltage[1]}V</span>
          ${c.pullup ? `<span class="tag">pull-up</span>` : ""}
          ${c.external ? `<span class="tag">external power</span>` : ""}
        </div>
        <div class="lib-libs">${libs || `<div class="lib-notes">No external library required - use the built-in core functions.</div>`}${deps}</div>
        ${notes}${mistakes}
        <div class="lib-actions">${copy}</div>
      </article>`;
    }).join("");
  }

  function refresh() {
    if (!initialized) init();
    else render();
  }

  return { init, refresh };
})();
