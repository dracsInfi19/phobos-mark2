/* Phobos - startup */
(async function boot() {
  const S = window.CD.state;
  try {
    window.CD.initCommon();
    const meta = await window.CD.api("/api/meta");
    S.meta = meta;
    S.toolbox = meta.toolbox;
    window.CD.applyMode(meta);
    let saved = null;
    try { saved = localStorage.getItem("cd.board"); } catch (e) { /* ignore */ }
    if (saved && meta.boards.some((b) => b.id === saved)) S.boardId = saved;

    window.CD.renderStats();
    window.CD.renderToolbox();

    window.CD.setup.init();
    window.CD.serial.init();
    window.CD.code.init();
    window.CD.library.init();
    window.CD.health.init();

    await window.CD.refreshPorts(true);

    let hash = (location.hash || "").replace("#", "");
    if (!["dashboard", "setup", "serial", "code", "library", "health"].includes(hash)) hash = "dashboard";
    window.CD.setTab(hash);

    setInterval(() => {
      if (!document.hidden && !S.serialOpen) window.CD.refreshPorts(true);
    }, 10000);
  } catch (err) {
    console.error(err);
    window.CD.toast("Could not start Phobos: " + err.message, "bad");
    const sub = document.getElementById("pageSub");
    if (sub) sub.textContent = "Startup failed - make sure the Python server is running.";
  }
})();
