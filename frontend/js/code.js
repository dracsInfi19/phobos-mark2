/* Phobos - static code checks and build/upload */
window.CD.code = (function () {
  const S = window.CD.state;
  const $ = window.CD.$;
  let initialized = false;

  const EXAMPLE = `#include <WiFi.h>

// Buggy teaching example: see how many problems Phobos finds.
DHT dht(4, DHT22);
Servo myServo;

void setup() {
  Serial.begin(9600);
  myServo.attach(13);
  pinMode(34, OUTPUT);
}

void loop() {
  float t = dht.readTemperature();
  Serial.println(t);
  analogWrite(34, 128);
  delay(1000);
  String msg = "temp: " + String(t);
}`;

  function init() {
    if (initialized) return;
    initialized = true;
    window.CD.fillBoardSelect("codeBoard", "Not selected");
    if (S.boardId) $("#codeBoard").value = S.boardId;
    bind();
    document.addEventListener("cd:ports", () => window.CD.fillPortSelect("buildPort", "Select port"));
    window.CD.fillPortSelect("buildPort", "Select port");
    renderToolboxNote();
    if (S.cloudMode) {
      const compileBtn = $("#compileBtn");
      const uploadBtn = $("#uploadBtn");
      compileBtn.disabled = uploadBtn.disabled = true;
      compileBtn.title = uploadBtn.title = "Needs the local app and arduino-cli";
      $("#buildOutput").textContent = "The hosted demo cannot compile or upload. Run Phobos locally for one-click builds.";
    }
  }

  function bind() {
    $("#lintBtn").addEventListener("click", lint);
    $("#analyzeErrorBtn").addEventListener("click", analyzeError);
    $("#loadExample").addEventListener("click", loadExample);
    $("#clearCode").addEventListener("click", () => {
      $("#codeInput").value = "";
      $("#codeIssues").innerHTML = "";
      $("#codeInput").focus();
    });
    $("#compileBtn").addEventListener("click", () => build(false));
    $("#uploadBtn").addEventListener("click", () => build(true));
    $("#codeBoard").addEventListener("change", (ev) => {
      if (!ev.target.value) return;
      S.boardId = ev.target.value;
      try { localStorage.setItem("cd.board", S.boardId); } catch (e) { /* ignore */ }
      if (window.CD.setup) window.CD.setup.refresh();
      renderToolboxNote();
    });
  }

  function syncBoard(id) {
    const sel = $("#codeBoard");
    if (sel && id) sel.value = id;
  }

  function renderToolboxNote() {
    const note = $("#toolboxNote");
    const tb = S.meta ? S.meta.toolbox : null;
    if (!note) return;
    if (S.cloudMode) {
      note.textContent = "Hosted demo - compile/upload need the local app";
      return;
    }
    note.innerHTML = tb && tb.installed
      ? `arduino-cli ready${tb.version ? " - " + window.CD.esc(tb.version) : ""}`
      : "arduino-cli not installed - static checks still work";
  }

  function loadExample() {
    $("#codeInput").value = EXAMPLE;
    if (!$("#codeBoard").value) {
      $("#codeBoard").value = "esp32-devkit-v1";
      S.boardId = "esp32-devkit-v1";
      if (window.CD.setup) window.CD.setup.refresh();
    }
    window.CD.toast("Loaded a deliberately buggy ESP32 example", "");
    lint();
  }

  async function lint() {
    const code = $("#codeInput").value;
    if (!code.trim()) {
      window.CD.toast("Paste a sketch first.", "bad");
      return;
    }
    const btn = $("#lintBtn");
    btn.disabled = true;
    btn.textContent = "Checking...";
    try {
      const data = await window.CD.api("/api/code/lint", {
        method: "POST",
        body: JSON.stringify({
          code,
          board_id: $("#codeBoard").value || null,
          monitor_baud: Number($("#codeBaud").value) || null,
        }),
      });
      renderIssues($("#codeIssues"), data.issues, "No common sketch bugs found");
    } catch (err) {
      window.CD.toast("Code check failed: " + err.message, "bad");
    } finally {
      btn.disabled = false;
      btn.textContent = "Check code";
    }
  }

  async function analyzeError() {
    const text = $("#errorInput").value;
    if (!text.trim()) {
      window.CD.toast("Paste the upload or compile error first.", "bad");
      return;
    }
    const btn = $("#analyzeErrorBtn");
    btn.disabled = true;
    btn.textContent = "Reading...";
    try {
      const data = await window.CD.api("/api/diagnose", {
        method: "POST",
        body: JSON.stringify({ text, board_id: $("#codeBoard").value || null }),
      });
      const box = $("#errorIssues");
      if (!data.issues.length) {
        box.innerHTML = `<div class="issue-card info">
          <div class="issue-head"><span class="issue-title">No known pattern matched</span>${window.CD.badge("info")}</div>
          <p class="issue-explanation">The text did not match a known failure signature. Look for the first line containing "error:" and paste only that part.</p>
          <ul class="issue-fixes"><li>Read the first error line, not the summary at the bottom.</li>
          <li>Check that the board selected matches the physical board.</li></ul></div>`;
      } else {
        renderIssues(box, data.issues, "No known pattern matched");
      }
    } catch (err) {
      window.CD.toast("Could not analyze the error: " + err.message, "bad");
    } finally {
      btn.disabled = false;
      btn.textContent = "Explain this error";
    }
  }

  function renderIssues(box, issues, okTitle) {
    if (!issues || !issues.length) {
      box.innerHTML = `<div class="issue-card info">
        <div class="issue-head"><span class="issue-title">${window.CD.esc(okTitle)}</span>${window.CD.badge("ok")}</div>
        <p class="issue-explanation">Nothing matched the known bug list. Cross-check the pin map and run the library example sketch next.</p>
      </div>`;
      return;
    }
    box.innerHTML = issues.map(window.CD.issueCard).join("");
  }

  async function build(upload) {
    if (S.buildBusy) return;
    if (S.cloudMode) {
      window.CD.toast("Compile and upload need the local app and arduino-cli.", "bad");
      return;
    }
    const code = $("#codeInput").value;
    if (!code.trim()) {
      window.CD.toast("Paste a sketch first.", "bad");
      return;
    }
    const boardId = $("#codeBoard").value;
    if (!boardId) {
      window.CD.toast("Select your board first.", "bad");
      return;
    }
    if (upload && !$("#buildPort").value) {
      window.CD.toast("Select the serial port for upload.", "bad");
      return;
    }
    S.buildBusy = true;
    const compileBtn = $("#compileBtn");
    const uploadBtn = $("#uploadBtn");
    compileBtn.disabled = uploadBtn.disabled = true;
    const statePill = $("#buildState");
    statePill.textContent = upload ? "building + uploading" : "building";
    statePill.className = "pill warn";
    $("#buildOutput").textContent = "Running arduino-cli...";
    $("#buildIssues").innerHTML = "";
    try {
      const data = await window.CD.api("/api/toolbox/build", {
        method: "POST",
        body: JSON.stringify({
          code,
          board_id: boardId,
          port: $("#buildPort").value || null,
          upload,
        }),
      });
      $("#buildOutput").textContent = data.output || "(no output)";
      statePill.textContent = data.ok ? (upload ? "uploaded" : "compiled") : (data.installed ? "failed" : "not installed");
      statePill.className = "pill " + (data.ok ? "ok" : "bad");
      if (data.issues && data.issues.length) {
        $("#buildIssues").innerHTML = data.issues.map(window.CD.issueCard).join("");
      }
      window.CD.toast(
        data.ok ? (upload ? "Upload finished" : "Compile finished") : "Build failed - see the decoded errors",
        data.ok ? "ok" : "bad");
    } catch (err) {
      statePill.textContent = "error";
      statePill.className = "pill bad";
      window.CD.toast("Build request failed: " + err.message, "bad");
    } finally {
      S.buildBusy = false;
      compileBtn.disabled = uploadBtn.disabled = false;
    }
  }

  return { init, syncBoard };
})();
