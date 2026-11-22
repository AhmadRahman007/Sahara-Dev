// SAHARA IRIS Autofill: the panel on IRIS pages. Four steps: tick income sources, fill, check, and the user's own
// review. It never presses Save or Submit. It starts bottom-left (IRIS keeps its buttons on the right), can be
// dragged by its header, minimised to a small pill, and remembers both.
(function () {
  "use strict";
  if (window.top !== window || document.getElementById("sahara-autofill-host")) return;
  const F = window.SaharaFiller;

  const host = document.createElement("div");
  host.id = "sahara-autofill-host";
  host.style.cssText = "position:fixed;left:18px;bottom:18px;z-index:2147483647";
  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `
  <style>
    [hidden]{display:none!important}
    *{box-sizing:border-box}
    .card{width:360px;max-height:78vh;display:flex;flex-direction:column;background:#fff;color:#0f172a;
      font:13px/1.45 "Segoe UI",system-ui,sans-serif;border-radius:14px;overflow:hidden;position:relative;
      box-shadow:0 18px 50px rgba(2,6,23,.28);border:1px solid #e2e8f0}
    .head{background:#0f766e;color:#fff;padding:10px 12px;display:flex;align-items:center;gap:10px;cursor:move;user-select:none}
    .logo{width:28px;height:28px;border-radius:8px;background:#fff;color:#0f766e;font:800 16px/28px system-ui;text-align:center;flex:none}
    .ttl{flex:1;min-width:0}.ttl b{display:block;font-size:14px}.ttl span{font-size:11.5px;opacity:.85}
    .icon{background:rgba(255,255,255,.15);border:0;color:#fff;width:28px;height:28px;border-radius:8px;cursor:pointer;font-size:16px;line-height:1}
    .icon:hover{background:rgba(255,255,255,.28)}
    .body{padding:12px;overflow:auto}
    .sum{display:flex;justify-content:space-between;align-items:center;background:#f0fdfa;border:1px solid #ccfbf1;
      border-radius:10px;padding:10px 12px;margin-bottom:12px}
    .sum .big{font-size:18px;font-weight:700;color:#0f766e}.sum .big.pay{color:#b45309}
    .sum .small{font-size:11.5px;color:#475569}.sum .r{text-align:right}
    .steps{display:flex;gap:4px;margin-bottom:12px}
    .st{flex:1;text-align:center;font-size:11px;color:#64748b}
    .st i{display:block;height:4px;border-radius:4px;background:#e2e8f0;margin-bottom:4px}
    .st.done i{background:#5eead4}.st.now i{background:#0f766e}.st.now{color:#0f172a;font-weight:600}
    .msg{font-weight:600;font-size:14px;margin:2px 0 4px}
    .sub{color:#64748b;font-size:12px;margin:0 0 10px}
    .row{display:flex;gap:8px}
    button.go{flex:1;padding:10px;border:0;border-radius:10px;background:#0f766e;color:#fff;font:600 13.5px system-ui;cursor:pointer}
    button.go:hover{background:#115e59} button.go:disabled{opacity:.55;cursor:wait}
    button.ghost{background:#f1f5f9;color:#0f172a} button.ghost:hover{background:#e2e8f0}
    button.stop{background:#fee2e2;color:#991b1b;flex:0 0 auto;padding:10px 14px}
    .bar{height:8px;background:#e2e8f0;border-radius:8px;overflow:hidden;margin:10px 0 4px}
    .bar i{display:block;height:100%;width:0;background:#14b8a6;transition:width .25s}
    .barlbl{font-size:12px;color:#475569}
    .ok{color:#15803d;font-weight:600;margin:10px 0 6px}
    .issues{margin:10px 0 0;padding:0;list-style:none}
    .issues li{border:1px solid #fde68a;background:#fffbeb;border-radius:10px;padding:8px 10px;margin-bottom:6px}
    .issues .l{font-weight:600}.issues .w{font-size:12px;color:#92400e;margin:2px 0 6px}
    .mini-btn{border:1px solid #d6d3d1;background:#fff;border-radius:8px;padding:4px 9px;font:600 12px system-ui;cursor:pointer;margin-right:6px}
    .mini-btn:hover{background:#f5f5f4}
    h4{margin:14px 0 6px;font-size:11.5px;text-transform:uppercase;letter-spacing:.05em;color:#475569;display:flex;justify-content:space-between}
    .todo{list-style:none;margin:0;padding:0}
    .todo li{display:flex;gap:8px;align-items:flex-start;padding:6px 0;border-bottom:1px solid #f1f5f9}
    .todo input{margin-top:3px;accent-color:#0f766e;flex:none}
    .todo li.d span{color:#94a3b8;text-decoration:line-through}
    .foot{font-size:11.5px;color:#64748b;padding:8px 12px;border-top:1px solid #f1f5f9;background:#fafafa}
    .empty p{margin:0 0 8px;color:#475569}.empty a{color:#0f766e;font-weight:600}
    .toast{position:absolute;left:12px;right:12px;bottom:44px;background:#0f172a;color:#fff;border-radius:8px;padding:8px 10px;font-size:12px}
    .pill{display:inline-flex;align-items:center;gap:8px;background:#0f766e;color:#fff;border-radius:999px;padding:9px 14px;
      font:600 13px system-ui;cursor:pointer;user-select:none;box-shadow:0 8px 24px rgba(2,6,23,.3)}
    .dot{width:9px;height:9px;border-radius:50%;background:#99f6e4}.dot.warn{background:#fbbf24}.dot.good{background:#4ade80}
  </style>
  <div class="card" id="card">
    <div class="head" id="drag">
      <div class="logo">S</div>
      <div class="ttl"><b>SAHARA</b><span>IRIS autofill · tax year 2026</span></div>
      <button class="icon" id="min" title="Minimise">–</button>
    </div>
    <div class="body">
      <div id="noplan" class="empty" hidden>
        <p class="msg">No SAHARA plan loaded yet</p>
        <p>Open your filing in SAHARA and press <b>Send to IRIS</b> on the filing draft, or load a plan file from the
        SAHARA icon in Chrome's toolbar.</p>
        <p><a href="http://localhost:3000/dashboard" target="_blank" rel="noreferrer">Open SAHARA →</a></p>
      </div>
      <div id="main" hidden>
        <div class="sum"><div><div id="outcome" class="big"></div><div class="small" id="sumleft"></div></div>
          <div class="small r" id="sumright"></div></div>
        <div class="steps">
          <div class="st" data-s="1"><i></i>Sources</div><div class="st" data-s="2"><i></i>Fill</div>
          <div class="st" data-s="3"><i></i>Check</div><div class="st" data-s="4"><i></i>Your review</div>
        </div>
        <div class="msg" id="msg"></div>
        <div class="sub" id="sub"></div>
        <div class="row"><button class="go" id="go"></button><button class="go ghost" id="check" hidden>Check again</button>
          <button class="go stop" id="stop" hidden>Stop</button></div>
        <div id="prog" hidden><div class="bar"><i id="barfill"></i></div><div class="barlbl" id="barlbl"></div></div>
        <div id="result"></div>
        <h4><span>Before you submit</span><span id="todocount"></span></h4>
        <ul class="todo" id="todo"></ul>
      </div>
    </div>
    <div class="foot">SAHARA types figures and marks them green. It never presses Save or Submit.</div>
    <div class="toast" id="toast" hidden></div>
  </div>
  <div class="pill" id="pill" hidden title="Open SAHARA (drag to move)"><span class="dot" id="dot"></span>SAHARA ▲</div>`;
  document.documentElement.appendChild(host);

  const $ = (id) => shadow.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const rs = (n) => "Rs " + Math.round(Math.abs(Number(n) || 0)).toLocaleString("en-PK");
  const cellCount = () => plan.steps.reduce((n, s) => n + s.cells.length, 0);
  let plan = null, busy = false, last = null, done = {};

  // ── what the panel shows ──
  function stepNow() {
    if (F.onSourcesScreen()) return 1;
    if (!last || last.phase === "sources") return 2;
    return last.report.every((r) => r.ok) ? 4 : 3;
  }

  function render() {
    $("noplan").hidden = !!plan;
    $("main").hidden = !plan;
    if (!plan) { setDot(""); return; }
    const e = plan.expect || {};
    $("outcome").textContent = e.balance < 0 ? "Refund " + rs(e.balance) : e.balance > 0 ? "Payable " + rs(e.balance) : "Nothing to pay";
    $("outcome").className = "big" + (e.balance > 0 ? " pay" : "");
    $("sumleft").textContent = "Return " + plan.return + " · tax year " + plan.tax_year;
    $("sumright").innerHTML = "Taxable income<br><b>" + rs(e.taxable_income) + "</b>";
    const s = stepNow();
    shadow.querySelectorAll(".st").forEach((el) => {
      const n = Number(el.dataset.s);
      el.className = "st" + (n < s ? " done" : n === s ? " now" : "");
    });
    if (!busy) {
      if (s === 1) {
        $("msg").textContent = "Step 1: tick your income sources";
        $("sub").textContent = "SAHARA ticks them and answers the residency question; then you click Start Return Filling.";
        $("go").textContent = "Tick my income sources";
      } else if (!last || last.phase === "sources") {
        $("msg").textContent = "Step 2: fill your return";
        $("sub").textContent = plan.steps.length + " sections, " + cellCount() + " figures. SAHARA fills them, then checks each one.";
        $("go").textContent = "Fill my return";
      } else {
        $("go").textContent = "Fill again";
      }
      $("check").hidden = !(s > 1 && last && last.phase !== "sources");
    }
    renderTodo();
  }

  function renderTodo() {
    const items = plan.manual || [];
    $("todo").innerHTML = items.map((m, i) =>
      `<li class="${done[i] ? "d" : ""}"><input type="checkbox" data-i="${i}" ${done[i] ? "checked" : ""}><span>${esc(m)}</span></li>`).join("");
    $("todocount").textContent = items.filter((_, i) => done[i]).length + " of " + items.length + " done";
  }
  $("todo").addEventListener("change", (e) => {
    const i = e.target.dataset.i;
    if (i === undefined) return;
    done[i] = e.target.checked;
    chrome.storage.local.set({ todoDone: done });
    renderTodo();
  });

  function setDot(kind) { $("dot").className = "dot" + (kind ? " " + kind : ""); }

  function toast(t) {
    $("toast").textContent = t;
    $("toast").hidden = false;
    clearTimeout(toast.t);
    toast.t = setTimeout(() => ($("toast").hidden = true), 3200);
  }

  function showResult(res) {
    last = res;
    const bad = res.report.filter((r) => !r.ok);
    const good = res.report.length - bad.length;
    if (res.phase === "sources") {
      $("msg").textContent = bad.length ? "Some sources need you" : "Sources ticked ✓";
      $("sub").textContent = "Now click Start Return Filling (purple, bottom right), then open SAHARA from the pill.";
    } else if (res.phase === "stopped") {
      $("msg").textContent = "Stopped";
      $("sub").textContent = "Press Fill again to carry on. Figures already typed stay.";
    } else if (!bad.length) {
      $("msg").textContent = "All " + good + " figures confirmed in IRIS ✓";
      $("sub").textContent = "Press CALCULATE in IRIS and check its tax matches SAHARA, then work through the list below.";
    } else {
      $("msg").textContent = good + " confirmed · " + bad.length + " need you";
      $("sub").textContent = "Show me jumps to the box and copies the figure (just paste it). Try again types it once more, slowly.";
    }
    $("result").innerHTML = bad.length ? `<ul class="issues">${bad.map((r, i) =>
      `<li><div class="l">${esc(r.label)}</div><div class="w">${esc(r.why)}${r.value ? " · should be " + rs(r.value) : ""}</div>
       ${r.ref ? `<button class="mini-btn" data-show="${i}">Show me</button><button class="mini-btn" data-retry="${i}">Try again</button>` : ""}</li>`
    ).join("")}</ul>` : (res.phase === "done" ? `<div class="ok">✓ Every figure is in IRIS</div>` : "");
    $("result").querySelectorAll("[data-show]").forEach((b) => b.addEventListener("click", async () => {
      const r = bad.at(Number(b.dataset.show));
      minimise(true);
      const ok = await F.reveal(r.ref).catch(() => false);
      toast(ok ? "Copied " + rs(r.value) + ": click the orange box and paste (Ctrl+V)." : "Couldn't find that box. Open its screen and try again.");
    }));
    $("result").querySelectorAll("[data-retry]").forEach((b) => b.addEventListener("click", async () => {
      const r = bad.at(Number(b.dataset.retry));
      b.disabled = true;
      const ok = await F.retry(r.ref).catch(() => false);
      if (ok) { r.ok = true; showResult(last); toast("Done: " + r.label); }
      else { b.disabled = false; toast("IRIS still didn't keep it. Use Show me and paste it."); }
    }));
    setDot(res.phase === "done" && !bad.length ? "good" : bad.length ? "warn" : "");
    render();
  }

  // ── actions ──
  async function run(kind) {
    busy = true;
    $("go").disabled = $("check").disabled = true;
    $("stop").hidden = false;
    $("prog").hidden = false;
    $("barfill").style.width = "0%";
    $("result").innerHTML = "";
    const onProgress = (p) => {
      $("barfill").style.width = (p.total ? Math.round((Math.min(p.done, p.total) / p.total) * 100) : 0) + "%";
      $("barlbl").textContent = (p.phase === "verify" ? "Checking · " : p.phase === "fill" ? "Filling · " : "") + p.title +
        (p.total > 1 ? " (" + Math.min(p.done, p.total) + " of " + p.total + ")" : "");
    };
    try {
      if (kind === "check") {
        const report = await F.verifyAll(plan, (r, t) => onProgress({ phase: "verify", done: r.length, total: cellCount(), title: t }));
        showResult({ phase: "done", report });
      } else {
        const res = await F.fillAll(plan, onProgress);
        showResult(res);
        if (res.phase === "sources") setTimeout(() => minimise(true), 1800);   // out of the way of Start
      }
    } catch (e) {
      $("msg").textContent = "Stopped: " + e.message;
    } finally {
      busy = false;
      $("go").disabled = $("check").disabled = false;
      $("stop").hidden = true;
      $("prog").hidden = true;
      render();
    }
  }
  $("go").addEventListener("click", () => run("fill"));
  $("check").addEventListener("click", () => run("check"));
  $("stop").addEventListener("click", () => { F.stopRequested = true; $("barlbl").textContent = "Stopping after this figure…"; });

  // ── minimise, drag, remember ──
  const ui = { minimised: false, left: null, top: null };
  function applyUi() {
    $("card").hidden = ui.minimised;
    $("pill").hidden = !ui.minimised;
    if (ui.left !== null) {
      const w = host.offsetWidth || 140, h = host.offsetHeight || 44;
      host.style.left = Math.max(0, Math.min(window.innerWidth - w, ui.left)) + "px";
      host.style.top = Math.max(0, Math.min(window.innerHeight - h, ui.top)) + "px";
      host.style.bottom = "auto";
    }
  }
  function saveUi() { try { chrome.storage.local.set({ panelUi: ui }); } catch (e) {} }
  function minimise(on) { ui.minimised = on; applyUi(); saveUi(); }
  let drag = null, moved = false;
  function startDrag(e) {
    if (e.button !== 0 || (e.target.closest && e.target.closest("button"))) return;
    const r = host.getBoundingClientRect();
    drag = { dx: e.clientX - r.left, dy: e.clientY - r.top, x0: e.clientX, y0: e.clientY };
    moved = false;
    e.preventDefault();
  }
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    if (!moved && Math.abs(e.clientX - drag.x0) + Math.abs(e.clientY - drag.y0) < 5) return;   // a click, not a drag
    moved = true;
    ui.left = e.clientX - drag.dx;
    ui.top = e.clientY - drag.dy;
    applyUi();
  });
  window.addEventListener("mouseup", () => { if (drag) { drag = null; if (moved) saveUi(); } });
  $("drag").addEventListener("mousedown", startDrag);
  $("pill").addEventListener("mousedown", startDrag);
  $("min").addEventListener("click", () => minimise(true));
  $("pill").addEventListener("click", () => { if (!moved) minimise(false); });
  window.addEventListener("resize", applyUi);

  // ── data ──
  chrome.storage.local.get(["plan", "panelUi", "todoDone"], (v) => {
    plan = v.plan || null;
    done = v.todoDone || {};
    Object.assign(ui, v.panelUi || {});
    applyUi();
    render();
  });
  chrome.storage.onChanged.addListener((ch) => {
    if (!ch.plan) return;
    plan = ch.plan.newValue || null;
    last = null;
    done = {};
    chrome.storage.local.set({ todoDone: {} });
    render();
    if (plan) { minimise(false); toast("New plan received from SAHARA"); }
  });
  let url = location.href;   // IRIS is a single-page app: re-check the step when the address changes
  setInterval(() => { if (location.href !== url) { url = location.href; if (!busy) render(); } }, 700);
  window.SaharaPanel = { minimise };
})();
