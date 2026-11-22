// SAHARA IRIS Autofill: the engine. Fills IRIS 2.0 screens from a SAHARA autofill plan
// (tax-Calculations/iris_autofill.py). It types values the way a person does, so Angular accepts them,
// and it never clicks Save, Submit or Start Return Filling.
//
// IRIS 2.0 facts it relies on (extension/IRIS_FIELD_MAP.md):
//   - every return line is  div.dataRow[id="<code>"]  with its amount boxes  input.amount-cell-input  in column order
//   - a locked (IRIS-calculated) box is  disabled
//   - left menu: mat-expansion-panel headers (Employment, Property, ...) with  button.data-tab-left-btn  items
//   - "+" pickers open a dialog in  .cdk-overlay-container  with  .source-card  items and an ADD button
(function (root) {
  "use strict";

  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const digits = (s) => (s || "").replace(/[^0-9]/g, "");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const FORBIDDEN = /^(submit|save|start return filling|pay|verify)$/i;

  const engine = {
    testMode: false, // jsdom has no layout, so visibility checks are skipped in tests
    stepDelay: 250,
    timeout: 8000,
    doc: root.document,
  };

  function visible(el) {
    if (!el) return false;
    if (engine.testMode) return !el.closest("[hidden], .hide");
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  async function waitFor(fn, what, timeout = engine.timeout) {
    const t0 = Date.now();
    for (;;) {
      const v = fn();
      if (v) return v;
      if (Date.now() - t0 > timeout) throw new Error("Timed out waiting for " + what);
      await sleep(100);
    }
  }

  function safeClick(el) {
    const text = norm(el.innerText || el.textContent);
    if (FORBIDDEN.test(text)) throw new Error("Refusing to click '" + text + "'");
    el.click();
  }

  // ── Typing a value so Angular sees it ──
  // IRIS amount boxes use a thousand-separator directive that reacts to key events, so a value set in one go
  // can show on screen without reaching the form model (seen live on 21 Nov 2026: tax deducted u/s 149 was
  // lost). So we type like a person: clear the box, then one digit at a time with keydown/keypress/input/keyup.
  function nativeSetter(input) {
    return (Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), "value") ||
      Object.getOwnPropertyDescriptor(root.HTMLInputElement.prototype, "value")).set;
  }

  function key(input, type, ch) {
    const code = ch ? ch.charCodeAt(0) : 8;
    const ev = new root.KeyboardEvent(type, { bubbles: true, cancelable: true, key: ch || "Backspace",
      code: ch ? "Digit" + ch : "Backspace" });
    for (const p of ["keyCode", "which", "charCode"]) {
      try { Object.defineProperty(ev, p, { get: () => (p === "charCode" && type !== "keypress" ? 0 : code) }); } catch (e) {}
    }
    return input.dispatchEvent(ev);
  }

  function inputEvent(input, data, inputType) {
    let ev;
    try { ev = new root.InputEvent("input", { bubbles: true, data, inputType }); }
    catch (e) { ev = new root.Event("input", { bubbles: true }); }
    input.dispatchEvent(ev);
  }

  // Seen live on 23 Nov 2026: focusing a box makes IRIS highlight and redraw its row, and keys typed in that
  // moment are lost (272400 arrived as 2,400). So: click, wait for the row to settle, type at a human pace,
  // check, and retry slower if IRIS did not keep the number.
  async function typeValue(input, value) {
    const v = String(Math.round(Number(value) || 0));
    const delays = engine.testMode ? [0] : [60, 120, 200];
    for (let attempt = 0; attempt < delays.length; attempt++) {
      if (await typeOnce(input, v, delays.at(attempt))) return true;
    }
    return false;
  }

  async function typeOnce(input, v, perKey) {
    const set = nativeSetter(input);
    input.dispatchEvent(new root.MouseEvent("mousedown", { bubbles: true }));
    input.focus();
    input.dispatchEvent(new root.MouseEvent("mouseup", { bubbles: true }));
    input.dispatchEvent(new root.MouseEvent("click", { bubbles: true }));
    input.dispatchEvent(new root.FocusEvent("focus"));
    input.dispatchEvent(new root.FocusEvent("focusin", { bubbles: true }));
    if (!engine.testMode) await sleep(350);             // let IRIS finish redrawing the row
    if (input.value) {                                    // clear what is there
      key(input, "keydown", null);
      set.call(input, "");
      inputEvent(input, null, "deleteContentBackward");
      key(input, "keyup", null);
    }
    for (const ch of v) {
      key(input, "keydown", ch);
      key(input, "keypress", ch);
      set.call(input, input.value + ch);
      inputEvent(input, ch, "insertText");
      key(input, "keyup", ch);
      if (!engine.testMode) await sleep(perKey);
    }
    input.dispatchEvent(new root.Event("change", { bubbles: true }));
    if (input.ownerDocument.activeElement === input) input.blur(); // real blur + focusout
    else {
      input.dispatchEvent(new root.FocusEvent("blur"));
      input.dispatchEvent(new root.FocusEvent("focusout", { bubbles: true }));
    }
    // Let IRIS react (formatting, auto-calculation), then check the box still holds our number
    await sleep(engine.testMode ? 0 : 450);
    return digits(input.value) === v;
  }

  // One-shot version, kept for tests and as a fallback
  function setValue(input, value) {
    const v = String(Math.round(Number(value) || 0));
    input.focus();
    nativeSetter(input).call(input, v);
    inputEvent(input, v, "insertText");
    input.dispatchEvent(new root.Event("change", { bubbles: true }));
    if (input.ownerDocument.activeElement === input) input.blur();
    return digits(input.value) === v;
  }

  function mark(input, ok) {
    input.style.outline = ok ? "2px solid #16a34a" : "2px solid #dc2626";
    input.style.backgroundColor = ok ? "#ecfdf5" : "#fef2f2";
    input.setAttribute("data-sahara", ok ? "filled" : "failed");
  }

  // ── Finding rows and cells ──
  const AUX = "app-amortization, app-depreciation"; // hidden helper tables that reuse row ids

  function rowsByCode(code) {
    return [...engine.doc.querySelectorAll('div.dataRow[id="' + code + '"]')].filter((r) => !r.closest(AUX));
  }

  function rowByCode(code) {
    const rows = rowsByCode(code);
    return rows.find(visible) || null;
  }

  function rowDesc(row) {
    return norm(row.querySelector(".row-description-text")?.textContent);
  }

  function rowsByDesc(desc) {
    const want = norm(desc).toLowerCase();
    return [...engine.doc.querySelectorAll("div.dataRow")]
      .filter((r) => !r.closest(AUX) && visible(r) && rowDesc(r).toLowerCase() === want);
  }

  function cellOf(row, col) {
    if (!row) return null;
    return row.querySelectorAll("input.amount-cell-input")[col] || null;
  }

  // ── Left menu ──
  function panelHeaders() {
    return [...engine.doc.querySelectorAll("mat-expansion-panel-header")];
  }

  async function gotoScreen(path) {
    const [section, item] = path;
    const header = await waitFor(
      () => panelHeaders().find((h) => norm(h.textContent).toLowerCase().startsWith(section.toLowerCase())),
      "menu section " + section);
    if (header.getAttribute("aria-expanded") !== "true") {
      safeClick(header);
      await sleep(engine.stepDelay);
    }
    const panel = header.closest("mat-expansion-panel");
    const btn = await waitFor(
      () => [...panel.querySelectorAll("button.data-tab-left-btn")].find((b) => norm(b.textContent) === item),
      "menu item " + item);
    if (!btn.classList.contains("active")) {
      safeClick(btn);
      await waitFor(() => btn.classList.contains("active") || engine.testMode, item + " to open");
      await sleep(engine.stepDelay * 2);
    }
  }

  // ── "+" pickers ──
  function addButtonFor(add) {
    const buttons = [...engine.doc.querySelectorAll("button.btn-section-add")]
      .filter((b) => visible(b) && norm(b.textContent) === add.button);
    if (!add.section) return buttons[0] || null;
    // Several "+ Section" buttons on one screen: take the one in the row titled with the section name
    return buttons.find((b) => rowDesc(b.closest("div.dataRow") || b) === add.section) || buttons[0] || null;
  }

  function overlay() {
    return engine.doc.querySelector(".cdk-overlay-container");
  }

  async function addViaPicker(add, report) {
    // Skip items whose rows are already on screen (filled before, or added by the user)
    // (an item listed twice, e.g. two properties under 236K, is picked once here; add a second row by hand)
    const missing = [...new Set(add.items)].filter((it) => rowsByDesc(it).length === 0);
    if (!missing.length) return;
    const btn = addButtonFor(add);
    if (!btn) {
      report.push({ ok: false, label: add.button, why: "button not found on this screen" });
      return;
    }
    safeClick(btn);
    const ov = await waitFor(() => overlay()?.querySelector(".source-card") && overlay(), add.button + " dialog");
    for (const item of missing) {
      const card = [...ov.querySelectorAll(".source-card")].find((c) => norm(c.textContent) === norm(item));
      if (!card) {
        report.push({ ok: false, label: item, why: "not offered in the " + add.button + " list" });
        continue;
      }
      const cb = card.querySelector("input[type=checkbox]");
      if (!cb || !cb.checked) card.click();
    }
    const addBtn = [...ov.querySelectorAll("button")].find((b) => norm(b.textContent).toUpperCase() === "ADD");
    if (!addBtn) throw new Error("No ADD button in the " + add.button + " dialog");
    // IRIS enables ADD only once something is ticked
    await waitFor(() => !addBtn.disabled, "the ADD button to enable", 3000);
    addBtn.click();
    if (!engine.testMode) await waitFor(() => !overlay()?.querySelector(".source-card"), "dialog to close");
    // New rows are created by Angular after the dialog closes; give them time to wire up before typing
    await sleep(engine.testMode ? 0 : 1200);
  }

  // ── One plan step: go to its screen, add picker rows, fill cells ──
  // Which input a plan cell points at, on the screen that is open now
  async function findInput(c, nth, wait = 3000) {
    let row;
    if (c.code) row = rowByCode(c.code);
    else row = await waitFor(() => rowsByDesc(c.find)[nth || 0], "row " + c.find, wait).catch(() => null);
    return cellOf(row, c.col);
  }

  function nthOf(step, c) {
    if (c.code) return 0;
    return step.cells.filter((x, i) => i < step.cells.indexOf(c) && x.find === c.find && x.col === c.col).length;
  }

  async function runStep(step, report, progress) {
    await gotoScreen(step.screen);
    if (step.add) await addViaPicker(step.add, report);
    for (const c of step.cells) {
      if (engine.stopRequested) throw new Error("Stopped by you");
      const input = await findInput(c, nthOf(step, c));
      const ref = { step, cell: c };
      if (!input) {
        report.push({ ok: false, label: c.label, value: c.value, why: "row not on this screen", ref });
      } else if (input.disabled) {
        mark(input, false);
        report.push({ ok: false, label: c.label, value: c.value, why: "IRIS has locked this box", ref });
      } else {
        const ok = await typeValue(input, c.value);
        mark(input, ok);
        report.push({ ok, label: c.label, value: c.value, why: ok ? "" : "IRIS did not keep the value", ref });
      }
      progress && progress(c);
    }
  }

  // "Show me": open the cell's screen, scroll to the box, flash it and copy the value, so the user can paste it
  async function reveal(ref) {
    await gotoScreen(ref.step.screen);
    const input = await findInput(ref.cell, nthOf(ref.step, ref.cell));
    if (!input) return false;
    if (input.scrollIntoView) input.scrollIntoView({ block: "center", behavior: "smooth" });
    input.style.outline = "3px solid #f59e0b";
    input.style.backgroundColor = "#fffbeb";
    try { input.focus(); } catch (e) {}
    try { await root.navigator.clipboard.writeText(String(Math.round(ref.cell.value))); } catch (e) {}
    return true;
  }

  // "Try again": one more, slower attempt at a single cell
  async function retry(ref) {
    await gotoScreen(ref.step.screen);
    const input = await findInput(ref.cell, nthOf(ref.step, ref.cell));
    if (!input || input.disabled) return false;
    const ok = await typeOnce(input, String(Math.round(ref.cell.value)), engine.testMode ? 0 : 250);
    mark(input, ok);
    return ok;
  }

  // ── Verify: revisit every screen and check each value is still there (i.e. reached IRIS's form) ──
  async function verifyAll(plan, onProgress) {
    const report = [];
    for (const step of plan.steps) {
      onProgress && onProgress(report, "Checking " + step.title);
      try {
        await gotoScreen(step.screen);
      } catch (e) {
        report.push({ ok: false, label: step.title, why: e.message });
        continue;
      }
      for (const c of step.cells) {
        const input = await findInput(c, nthOf(step, c), 800);
        const ok = !!input && digits(input.value) === String(Math.round(c.value));
        if (input) mark(input, ok);
        report.push({ ok, label: c.label, value: c.value, ref: { step, cell: c },
          why: ok ? "" : input ? "shows " + (input.value || "nothing") + " instead of " + Math.round(c.value).toLocaleString("en-PK")
            : "row not on screen" });
      }
    }
    onProgress && onProgress(report, "Verified");
    return report;
  }

  // ── First screen: income-source tiles and residency ──
  function onSourcesScreen() {
    return !!engine.doc.querySelector(".source-checkbox-wrapper");
  }

  async function fillSources(plan, report) {
    const tiles = [...engine.doc.querySelectorAll(".source-checkbox-wrapper")];
    for (const name of plan.sources) {
      const tile = tiles.find((t) => norm(t.querySelector(".source-checkbox__label")?.textContent) === name);
      if (!tile) {
        report.push({ ok: false, label: name, why: "tile not found" });
        continue;
      }
      if (!tile.classList.contains("source-checkbox-wrapper--checked")) {
        tile.click();
        await sleep(engine.stepDelay);
      }
      const ok = engine.testMode || tile.classList.contains("source-checkbox-wrapper--checked");
      report.push({ ok, label: "Income source: " + name, why: ok ? "" : "tile did not tick" });
    }
    const want = plan.resident ? "yes" : "no";
    const radio = engine.doc.querySelector('#sec-residential-status input[type=radio][value="' + want + '"]');
    if (radio && !radio.checked) {
      (radio.closest("mat-radio-button")?.querySelector("label") || radio).click();
      await sleep(engine.stepDelay);
    }
    report.push({ ok: !!radio, label: "Tax resident: " + want, why: radio ? "" : "residency question not found" });
  }

  // Fill every step, then re-open each screen and check (the verify result is what the user sees).
  // onProgress(info): {phase: "sources"|"fill"|"verify"|"done", done, total, title}
  async function fillAll(plan, onProgress) {
    engine.stopRequested = false;
    const fill = [];
    if (onSourcesScreen()) {
      await fillSources(plan, fill);
      onProgress && onProgress({ phase: "sources", done: 1, total: 1, title: "Income sources" });
      return { phase: "sources", report: fill };
    }
    const total = plan.steps.reduce((n, s) => n + s.cells.length, 0);
    let done = 0;
    for (const step of plan.steps) {
      onProgress && onProgress({ phase: "fill", done, total, title: step.title });
      try {
        await runStep(step, fill, () => { done++; onProgress && onProgress({ phase: "fill", done, total, title: step.title }); });
      } catch (e) {
        fill.push({ ok: false, label: step.title, why: e.message });
        if (engine.stopRequested) return { phase: "stopped", report: fill };
      }
    }
    const report = await verifyAll(plan, (r, title) => onProgress && onProgress({ phase: "verify", done: r.length, total, title }));
    for (const f of fill) if (!f.ref && !f.ok) report.push(f);   // picker/menu problems found while filling
    onProgress && onProgress({ phase: "done", done: total, total, title: "Done" });
    return { phase: "done", report };
  }

  Object.assign(engine, {
    norm, setValue, typeValue, verifyAll, reveal, retry, rowByCode, stopRequested: false, rowsByDesc, cellOf, gotoScreen, addViaPicker, addButtonFor,
    runStep, fillSources, fillAll, onSourcesScreen, safeClick,
  });
  root.SaharaFiller = engine;
})(typeof window !== "undefined" ? window : globalThis);
