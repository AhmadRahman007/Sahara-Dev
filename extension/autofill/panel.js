// SAHARA IRIS Autofill: the panel shown on IRIS pages. Appears as soon as the user opens the portal with a
// SAHARA plan loaded, fills on one click, and lists what is left for the user. Never saves or submits.
(function () {
  "use strict";
  if (window.top !== window || document.getElementById("sahara-autofill-host")) return;

  const host = document.createElement("div");
  host.id = "sahara-autofill-host";
  host.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483647";
  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `
  <style>
    [hidden]{display:none!important}
    .row{display:flex;gap:6px} .row button{flex:1}
    button.sec{background:#e2e8f0;color:#0f172a}
    .card{width:330px;max-height:70vh;display:flex;flex-direction:column;background:#fff;color:#1e293b;
      font:13px/1.45 system-ui,Segoe UI,sans-serif;border-radius:12px;box-shadow:0 12px 40px rgba(2,6,23,.25);
      border:1px solid #e2e8f0;overflow:hidden}
    .head{background:#0f766e;color:#fff;padding:10px 12px;display:flex;align-items:center;gap:8px}
    .head b{font-size:14px;flex:1}
    .x{cursor:pointer;opacity:.8;background:none;border:0;color:#fff;font-size:16px}
    .body{padding:10px 12px;overflow:auto}
    .muted{color:#64748b;font-size:12px}
    button.go{width:100%;padding:9px;margin:8px 0 4px;border:0;border-radius:8px;background:#0f766e;color:#fff;
      font-weight:600;cursor:pointer}
    button.go:disabled{opacity:.6;cursor:wait}
    .status{margin:6px 0;font-weight:600}
    ul{margin:4px 0 8px;padding-left:18px} li{margin:2px 0}
    .ok{color:#15803d}.bad{color:#b91c1c}
    h4{margin:10px 0 2px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#475569}
    .mini{position:fixed;right:18px;bottom:18px;background:#0f766e;color:#fff;border-radius:999px;padding:8px 14px;
      font:600 13px system-ui;cursor:pointer;box-shadow:0 6px 20px rgba(2,6,23,.3)}
  </style>
  <div class="card" id="card">
    <div class="head"><b>SAHARA · IRIS autofill</b><button class="x" id="min" title="Minimise">–</button></div>
    <div class="body">
      <div id="who" class="muted"></div>
      <div class="status" id="status"></div>
      <div class="row"><button class="go" id="go">Fill my return</button><button class="go sec" id="verify" title="Revisit every screen and check IRIS kept each value">Verify</button></div>
      <div class="muted">SAHARA types the figures and marks them green. It never presses Save or Submit.</div>
      <div id="result"></div>
      <h4>Left for you</h4><ul id="manual"></ul>
    </div>
  </div>
  <div class="mini" id="mini" hidden>SAHARA</div>`;
  document.documentElement.appendChild(host);

  const $ = (id) => shadow.getElementById(id);
  let plan = null;

  function fmt(n) { return Number(n || 0).toLocaleString("en-PK"); }

  function render() {
    if (!plan) {
      $("who").textContent = "No SAHARA plan loaded.";
      $("status").textContent = "Open your SAHARA filing draft and click 'Send to IRIS', or load the plan file from the extension icon.";
      $("go").disabled = true;
      $("manual").innerHTML = "";
      return;
    }
    const e = plan.expect || {};
    $("who").textContent = `Tax year ${plan.tax_year} · return ${plan.return} · ` +
      (e.balance < 0 ? `refund Rs ${fmt(-e.balance)}` : e.balance > 0 ? `payable Rs ${fmt(e.balance)}` : "balanced");
    $("go").disabled = false;
    const first = window.SaharaFiller.onSourcesScreen();
    $("go").textContent = first ? "Tick my income sources" : "Fill my return";
    $("verify").hidden = first;
    $("status").textContent = first
      ? "Step 1 of 2: tick your income sources, then click Start Return Filling (purple button)."
      : `Step 2 of 2: ${plan.steps.length} sections to fill.`;
    $("manual").innerHTML = plan.manual.map((m) => `<li>${escape(m)}</li>`).join("");
  }

  function escape(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

  function showReport(report, status) {
    $("status").textContent = status;
    const ok = report.filter((r) => r.ok).length;
    const bad = report.filter((r) => !r.ok);
    $("result").innerHTML = `<div class="ok">${ok} filled</div>` +
      (bad.length ? `<div class="bad">${bad.length} need you:</div><ul>` +
        bad.map((r) => `<li class="bad">${escape(r.label)}: ${escape(r.why)}</li>`).join("") + "</ul>" : "");
  }

  $("go").addEventListener("click", async () => {
    $("go").disabled = true;
    try {
      const report = await window.SaharaFiller.fillAll(plan, showReport);
      if (window.SaharaFiller.onSourcesScreen()) {
        showReport(report, "Sources ticked. Now click 'Start Return Filling' (minimise this panel if it covers it).");
      } else {
        showReport(report, "Filled. Now press Verify: SAHARA re-opens each screen to check IRIS kept every value.");
      }
    } catch (e) {
      $("status").textContent = "Stopped: " + e.message;
    } finally {
      $("go").disabled = false;
    }
  });
  $("verify").addEventListener("click", async () => {
    $("go").disabled = $("verify").disabled = true;
    try {
      const report = await window.SaharaFiller.verifyAll(plan, showReport);
      const bad = report.filter((r) => !r.ok).length;
      showReport(report, bad ? `${bad} value(s) did not stay in IRIS: listed below.` :
        "All values confirmed in IRIS. Press CALCULATE and compare the tax with SAHARA.");
    } catch (e) {
      $("status").textContent = "Stopped: " + e.message;
    } finally {
      $("go").disabled = $("verify").disabled = false;
    }
  });
  $("min").addEventListener("click", () => { $("card").hidden = true; $("mini").hidden = false; });
  $("mini").addEventListener("click", () => { $("card").hidden = false; $("mini").hidden = true; });

  chrome.storage.local.get("plan", (v) => { plan = v.plan || null; render(); });
  chrome.storage.onChanged.addListener((ch) => { if (ch.plan) { plan = ch.plan.newValue || null; render(); } });
  // IRIS is a single-page app: re-check which screen we are on when the URL changes
  let last = location.href;
  setInterval(() => { if (location.href !== last) { last = location.href; render(); } }, 700);
})();
