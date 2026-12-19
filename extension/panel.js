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
    .card{width:360px;max-height:80vh;display:flex;flex-direction:column;background:#fff;color:#1e293b;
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
    .f{margin:6px 0} .f label{display:block;font-size:12px;color:#334155} .f .h{font-size:11px;color:#94a3b8}
    .f input{width:100%;box-sizing:border-box;padding:5px 7px;border:1px solid #cbd5e1;border-radius:6px;font:13px system-ui}
    .f input.empty{border-color:#f59e0b;background:#fffbeb}
    .mini{position:fixed;right:18px;bottom:18px;background:#0f766e;color:#fff;border-radius:999px;padding:8px 14px;
      font:600 13px system-ui;cursor:pointer;box-shadow:0 6px 20px rgba(2,6,23,.3)}
  </style>
  <div class="card" id="card">
    <div class="head"><b>SAHARA · IRIS autofill</b><button class="x" id="min" title="Minimise">–</button></div>
    <div class="body">
      <div id="who" class="muted"></div>
      <div class="status" id="status"></div>
      <div class="row"><button class="go" id="go">Fill my return</button><button class="go" id="rest" hidden>2. Fill the rest</button></div>
      <div class="row"><button class="go sec" id="verify" title="Revisit every screen and check IRIS kept each value">Verify</button></div>
      <div class="muted">SAHARA types the figures and marks them green. It never presses Save or Submit.</div>
      <div id="result"></div>
      <div id="needs" hidden>
        <h4>IRIS also needs <span id="needcount"></span></h4>
        <div class="muted">SAHARA has your figures; IRIS's dialogs also ask for these. Leave one empty and SAHARA skips
          that line and lists it for you. Kept in this browser only.</div>
        <div id="fields"></div>
      </div>
      <h4>Left for you</h4><ul id="manual"></ul>
    </div>
  </div>
  <div class="mini" id="mini" hidden>SAHARA</div>`;
  document.documentElement.appendChild(host);

  const $ = (id) => shadow.getElementById(id);
  let plan = null;
  let details = {};

  function fmt(n) { return Number(n || 0).toLocaleString("en-PK"); }

  function render() {
    if (!plan) {
      $("who").textContent = "No SAHARA plan loaded.";
      $("status").textContent = "Click the SAHARA extension icon, sign in with your SAHARA account and press 'Load my 2026 plan' (or load the plan file there).";
      $("go").disabled = true;
      $("manual").innerHTML = "";
      return;
    }
    const e = plan.expect || {};
    $("who").textContent = `Tax year ${plan.tax_year} · return ${plan.return} · ` +
      (e.balance < 0 ? `refund Rs ${fmt(-e.balance)}` : e.balance > 0 ? `payable Rs ${fmt(e.balance)}` : "balanced");
    $("go").disabled = false;
    const first = window.SaharaFiller.onSourcesScreen();
    const assets = plan.steps.filter(window.SaharaFiller.isAssetStep).length;
    $("go").textContent = first ? "Tick my income sources" : "1. Add my assets";
    $("rest").hidden = first;
    $("verify").hidden = first;
    $("status").textContent = first
      ? "First: tick your income sources, then click Start Return Filling (purple button)."
      : `Then: 1. Add my assets (${assets} section${assets === 1 ? "" : "s"}: what you own and owe; press SAVE in each ` +
        `property dialog SAHARA opens). 2. Fill the rest (${plan.steps.length - assets} sections).`;
    $("manual").innerHTML = plan.manual.map((m) => `<li>${escape(m)}</li>`).join("");
    renderDetails();
  }

  // ── The details IRIS's dialogs need and SAHARA did not collect (plan schema 2) ──
  function renderDetails() {
    const asks = (plan && plan.details) || [];
    $("needs").hidden = !asks.length;
    if (!asks.length) return;
    const box = $("fields");
    if (box.dataset.for !== JSON.stringify(asks.map((d) => d.key))) {
      box.dataset.for = JSON.stringify(asks.map((d) => d.key));
      box.innerHTML = asks.map((d) => `<div class="f"><label for="d-${escape(d.key)}">${escape(d.ask)}${d.optional ? " (optional)" : ""}</label>
        <input id="d-${escape(d.key)}" data-key="${escape(d.key)}" autocomplete="off" spellcheck="false">
        ${d.hint ? `<div class="h">${escape(d.hint)}</div>` : ""}</div>`).join("");
      box.querySelectorAll("input").forEach((inp) => {
        const d = asks.find((x) => x.key === inp.dataset.key);
        inp.value = details[d.key] ?? d.default ?? "";
        inp.addEventListener("input", () => {
          details[d.key] = inp.value;
          chrome.storage.local.set({ details });
          countDetails();
        });
      });
    }
    countDetails();
  }

  function countDetails() {
    const inputs = [...$("fields").querySelectorAll("input")];
    let empty = 0;
    for (const i of inputs) { const e = !i.value.trim(); i.classList.toggle("empty", e); empty += e; }
    $("needcount").textContent = empty ? `(${empty} still empty)` : "(all filled)";
  }

  function currentDetails() {
    const out = {};
    $("fields").querySelectorAll("input").forEach((i) => (out[i.dataset.key] = i.value.trim()));
    return out;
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

  async function fill(part) {
    $("go").disabled = $("rest").disabled = true;
    try {
      let before = "";
      window.SaharaFiller.onPause = (paused) => {
        if (paused) { before = $("status").textContent;
          $("status").textContent = "Paused: IRIS's lists don't work while this tab is hidden. SAHARA carries on when you come back to this tab."; }
        else $("status").textContent = before;
      };
      const report = await window.SaharaFiller.fillAll(plan, showReport, currentDetails(), part);
      if (window.SaharaFiller.onSourcesScreen()) {
        showReport(report, "Sources ticked. Now click 'Start Return Filling' (minimise this panel if it covers it).");
      } else if (part === "assets") {
        showReport(report, "Assets added. Check the wealth statement (every property you were asked to SAVE should be " +
          "listed), then press 2. Fill the rest.");
      } else {
        showReport(report, "Filled. Now press Verify: SAHARA re-opens each screen to check IRIS kept every value.");
      }
    } catch (e) {
      $("status").textContent = "Stopped: " + e.message;
    } finally {
      $("go").disabled = $("rest").disabled = false;
    }
  }
  $("go").addEventListener("click", () => fill(window.SaharaFiller.onSourcesScreen() ? undefined : "assets"));
  $("rest").addEventListener("click", () => fill("rest"));
  $("verify").addEventListener("click", async () => {
    $("go").disabled = $("rest").disabled = $("verify").disabled = true;
    try {
      const report = await window.SaharaFiller.verifyAll(plan, showReport, currentDetails());
      const bad = report.filter((r) => !r.ok).length;
      showReport(report, bad ? `${bad} value(s) did not stay in IRIS: listed below.` :
        "All values confirmed in IRIS. Press CALCULATE and compare the tax with SAHARA.");
    } catch (e) {
      $("status").textContent = "Stopped: " + e.message;
    } finally {
      $("go").disabled = $("rest").disabled = $("verify").disabled = false;
    }
  });
  $("min").addEventListener("click", () => { $("card").hidden = true; $("mini").hidden = false; });
  $("mini").addEventListener("click", () => { $("card").hidden = false; $("mini").hidden = true; });

  chrome.storage.local.get(["plan", "details"], (v) => { plan = v.plan || null; details = v.details || {}; render(); });
  chrome.storage.onChanged.addListener((ch) => {
    if (ch.details && !ch.details.newValue) { details = {}; $("fields").dataset.for = ""; }
    if (ch.plan) { plan = ch.plan.newValue || null; $("fields").dataset.for = ""; render(); }
  });
  // IRIS is a single-page app: re-check which screen we are on when the URL changes
  let last = location.href;
  setInterval(() => { if (location.href !== last) { last = location.href; render(); } }, 700);
})();
