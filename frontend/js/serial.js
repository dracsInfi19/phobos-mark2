/* Phobos - live serial monitor */
window.CD.serial = (function () {
  const S = window.CD.state;
  const $ = window.CD.$;
  const esc = window.CD.esc;
  let initialized = false;
  let pendingOpen = null;
  let seenIssues = new Set();
  let logLines = [];
  let boardTouched = false;

  function init() {
    if (initialized) return;
    initialized = true;
    window.CD.fillBoardSelect("serialBoardSelect", "Auto-detect");
    if (S.serialBoardId) $("#serialBoardSelect").value = S.serialBoardId;
    bind();
    document.addEventListener("cd:ports", onPorts);
    onPorts();
    renderState({ open: false });
  }

  function bind() {
    $("#connectBtn").addEventListener("click", toggleConnection);
    $("#serialBoardSelect").addEventListener("change", (ev) => {
      S.serialBoardId = ev.target.value;
      boardTouched = true;
    });
    $("#baudSelect").addEventListener("change", (ev) => {
      S.monitorBaud = Number(ev.target.value);
      const codeBaud = $("#codeBaud");
      if (codeBaud) codeBaud.value = String(S.monitorBaud);
    });
    $("#portSelect").addEventListener("change", (ev) => {
      S.serialPort = ev.target.value || null;
      if (!boardTouched) syncBoardFromPort(S.serialPort);
    });
    $("#clearLog").addEventListener("click", clearLog);
    $("#downloadLog").addEventListener("click", saveLog);
    window.addEventListener("beforeunload", () => {
      if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify({ action: "close" }));
    });
  }

  function onPorts() {
    if (S.cloudMode) {
      window.CD.fillPortSelect("portSelect", "Not available in the hosted demo");
      return;
    }
    window.CD.fillPortSelect("portSelect", "Select a port");
    const sel = $("#portSelect");
    S.serialPort = sel.value || null;
    if (!boardTouched && S.serialPort) syncBoardFromPort(S.serialPort);
  }

  function syncBoardFromPort(device) {
    const port = S.ports.find((p) => p.device === device);
    if (!port || !port.candidates || !port.candidates.length) return;
    const best = port.candidates[0];
    if (best.confidence >= 0.85) {
      S.serialBoardId = best.board_id;
      const sel = $("#serialBoardSelect");
      if (sel) sel.value = best.board_id;
      const pick = $("#portChipText");
      if (pick) pick.title = `Likely board: ${best.name}`;
    }
  }

  function toggleConnection() {
    if (S.cloudMode) {
      window.CD.toast(S.cloudNote || "USB serial needs the local app. Run python app.py on your laptop.", "bad");
      return;
    }
    if (S.serialOpen) {
      if (S.ws) S.ws.send(JSON.stringify({ action: "close" }));
      setButton("Disconnecting...", true);
      return;
    }
    const port = $("#portSelect").value;
    if (!port) {
      window.CD.toast("No serial port selected. Plug in the board and refresh ports.", "bad");
      window.CD.setTab("health");
      return;
    }
    const baud = Number($("#baudSelect").value || 115200);
    const boardId = $("#serialBoardSelect").value || null;
    S.serialBoardId = boardId || "";
    S.monitorBaud = baud;
    clearLog();
    pendingOpen = { action: "open", port, baud, board_id: boardId };
    const ws = ensureSocket();
    if (ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(pendingOpen));
      pendingOpen = null;
      setButton("Connecting...", true);
    } else {
      setButton("Connecting...", true);
    }
  }

  function ensureSocket() {
    if (S.cloudMode) return null;
    if (S.ws && (S.ws.readyState === WebSocket.OPEN || S.ws.readyState === WebSocket.CONNECTING)) return S.ws;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/serial`);
    S.ws = ws;
    ws.onopen = () => {
      if (pendingOpen) {
        ws.send(JSON.stringify(pendingOpen));
        pendingOpen = null;
      }
    };
    ws.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      handleMessage(msg);
    };
    ws.onclose = () => {
      S.ws = null;
      if (S.serialOpen) {
        S.serialOpen = false;
        renderState({ open: false });
        window.CD.toast("Serial connection closed", "");
      }
      setButton("Connect", false);
    };
    ws.onerror = () => {
      window.CD.toast("Serial websocket error - is the local server running?", "bad");
    };
    return ws;
  }

  function handleMessage(msg) {
    if (msg.type === "line") {
      appendLine(msg.text);
    } else if (msg.type === "history") {
      (msg.lines || []).forEach(appendLine);
    } else if (msg.type === "issue") {
      addIssue(msg);
    } else if (msg.type === "status") {
      const wasOpen = S.serialOpen;
      S.serialOpen = !!msg.open;
      S.serialPort = msg.port || S.serialPort;
      if (!msg.open) seenIssues = new Set();
      renderState(msg);
      if (msg.open && !wasOpen) {
        clearIssues();
        appendDim(`--- connected to ${msg.port} at ${msg.baud} baud ---`);
      }
      if (!msg.open && wasOpen) {
        appendDim("--- disconnected ---");
      }
      if (msg.error) {
        window.CD.toast("Port error: " + msg.error, "bad");
        addIssue({
          rule_id: "port-error", title: "Could not open the serial port",
          severity: "critical", category: "connection",
          explanation: msg.error,
          fixes: ["Close the Arduino Serial Monitor and any other serial program.",
                  "Replug the board and refresh the port list.",
                  "Install the CH340/CP210x driver if the port keeps disappearing."],
        });
      }
    }
  }

  function renderState(msg) {
    const box = $("#serialState");
    if (S.cloudMode) {
      box.innerHTML = `<span class="dot warn"></span><span>${esc("USB serial is unavailable in the hosted demo")}</span>`;
      setButton("Hosted demo", true);
      window.CD.renderPortChip();
      return;
    }
    const dot = msg.open ? "dot live" : "dot dim";
    let text = "Not connected";
    if (msg.open) {
      const board = window.CD.boardById(msg.board_id);
      text = `${msg.port} at ${msg.baud} baud${board ? " - " + board.short : ""}`;
    } else if (msg.error) {
      text = "Port error: " + msg.error;
    }
    box.innerHTML = `<span class="${dot}"></span><span>${esc(text)}</span>`;
    setButton(msg.open ? "Disconnect" : "Connect", false);
    window.CD.renderPortChip();
    if (msg.open) {
      const board = window.CD.boardById(msg.board_id);
      if (board) appendDim(`Board profile: ${board.name} (${board.mcu})`);
    }
  }

  function setButton(label, disabled) {
    const btn = $("#connectBtn");
    if (!btn) return;
    btn.textContent = label;
    btn.disabled = !!disabled;
    btn.classList.toggle("primary", label === "Connect" || label === "Connecting...");
  }

  function appendDim(text) {
    const line = document.createElement("div");
    line.className = "log-line dim";
    line.textContent = "--- " + text.replace(/^---\s*/, "");
    $("#serialLog").appendChild(line);
    trimLog();
    scrollLog();
    logLines.push(line.textContent);
  }

  function appendLine(text) {
    const log = $("#serialLog");
    const empty = log.querySelector(".terminal-empty");
    if (empty) empty.remove();
    const line = document.createElement("div");
    line.className = "log-line " + classify(text);
    line.textContent = text;
    log.appendChild(line);
    logLines.push(text);
    if (logLines.length > 4000) logLines.shift();
    trimLog();
    scrollLog();
  }

  function classify(text) {
    if (/brownout|guru meditation|panic|fatal|exception|not in sync|failed|error|Error|ERROR|abort\(\)|assert failed/.test(text)) return "err";
    if (/warn|WARN|timeout|timed out|retry|reset/i.test(text)) return "warn";
    if (/ready|connected|success|done|verified|OK|ok\b/.test(text)) return "ok";
    if (/^(rst:|ets |ESP-ROM|configsip|clk_drv|mode:|load:0x|entry 0x|boot:)/i.test(text)) return "dim";
    return "";
  }

  function trimLog() {
    const log = $("#serialLog");
    while (log.children.length > 1800) log.removeChild(log.firstChild);
  }

  function scrollLog() {
    if (!$("#autoScroll").checked) return;
    const log = $("#serialLog");
    log.scrollTop = log.scrollHeight;
  }

  function clearLog() {
    $("#serialLog").innerHTML = "";
    logLines = [];
  }

  function clearIssues() {
    seenIssues = new Set();
    S.serialIssues = [];
    $("#serialIssues").innerHTML = `<div class="empty-state small"><strong>No issues yet</strong>
      <span>Messages are checked automatically against the known ESP32, ESP8266 and AVR failure patterns.</span></div>`;
    updateIssueCount();
  }

  function addIssue(issue) {
    if (!issue || !issue.rule_id) return;
    if (seenIssues.has(issue.rule_id)) return;
    seenIssues.add(issue.rule_id);
    S.serialIssues.push(issue);
    const box = $("#serialIssues");
    const empty = box.querySelector(".empty-state");
    if (empty) empty.remove();
    const wrap = document.createElement("div");
    wrap.innerHTML = window.CD.issueCard(issue);
    box.prepend(wrap.firstElementChild);
    while (box.children.length > 30) box.removeChild(box.lastChild);
    updateIssueCount();
    if (issue.severity === "critical") {
      window.CD.toast(issue.title, "bad");
    }
  }

  function updateIssueCount() {
    const pill = $("#serialIssueCount");
    const count = S.serialIssues.length;
    pill.textContent = String(count);
    pill.className = "pill " + (S.serialIssues.some((i) => i.severity === "critical") ? "bad"
      : count ? "warn" : "");
  }

  function saveLog() {
    if (!logLines.length) {
      window.CD.toast("Nothing to save yet", "");
      return;
    }
    const blob = new Blob([logLines.join("\r\n")], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `serial-${(S.serialPort || "log").replace(/[^\w.-]/g, "_")}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return { init };
})();
