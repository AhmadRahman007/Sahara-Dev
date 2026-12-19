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
  // Chrome slows a hidden tab down, and IRIS's lists and calendars then don't open or close (live 19 Dec 2026: the
  // user switched tabs and a property dialog's City stayed empty). Wait while the tab is hidden, then give IRIS a
  // moment once it is back.
  async function awake() {
    const d = engine.doc;
    if (!d || !d.hidden || engine.testMode) return;
    engine.onPause && engine.onPause(true);
    await new Promise((r) => {
      const go = () => { if (!d.hidden) { d.removeEventListener("visibilitychange", go); r(); } };
      d.addEventListener("visibilitychange", go);
    });
    engine.onPause && engine.onPause(false);
    await sleep(800);
  }
  const FORBIDDEN = /^(submit|save|start return filling|pay|verify)$/i;

  const engine = {
    testMode: false, // jsdom has no layout, so visibility checks are skipped in tests
    stepDelay: 250,
    timeout: 8000,
    userTimeout: 180000, // how long to wait for the user to press SAVE in an IRIS dialog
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

  // A dialog's own SUBMIT / SAVE only adds the line to the draft (Precious Possession, live 4 Dec 2026: the dialog
  // closed, a child row "Precious Possession - gold - gold" appeared, no message). It is pressed only when the
  // plan names it, and only inside the open dialog: the return's own Save / Submit stay refused.
  function dialogClick(btn, dlg) {
    const text = norm(btn.innerText || btn.textContent);
    if (!dlg || !dlg.contains(btn) || !btn.closest("mat-dialog-container") || /^(pay|verify)$/i.test(text)) {
      throw new Error("Refusing to click '" + text + "'");
    }
    btn.click();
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

  async function typeValue(input, value) {
    const v = String(Math.round(Number(value) || 0));
    const set = nativeSetter(input);
    input.focus();
    input.dispatchEvent(new root.FocusEvent("focus"));
    input.dispatchEvent(new root.FocusEvent("focusin", { bubbles: true }));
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
      if (!engine.testMode) await sleep(15);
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

  // Type a value, and if IRIS did not keep it (it redrew the row mid-typing: 272400 came out as 2,400 on 149,
  // live 4 Dec 2026) wait, find the box again and retry, finally in one go.
  // A line can sit inside a folded section (Property > Tax Deductions > "Adjustable Tax" is folded when the
  // screen opens). Its boxes are in the page but hidden, so IRIS never takes a value typed there (s.155 rent
  // stayed empty, live 19 Dec 2026). Unfold every closed section around the box first.
  const hasText = (t) => norm(engine.doc.body.textContent).toLowerCase().includes(norm(t).toLowerCase());

  async function unfold(input) {
    let opened = false;
    for (let p = input && input.closest("mat-expansion-panel"); p; p = p.parentElement && p.parentElement.closest("mat-expansion-panel")) {
      const h = [...p.children].find((c) => c.matches && c.matches("mat-expansion-panel-header"));
      if (h && h.getAttribute("aria-expanded") === "false") { safeClick(h); opened = true; }
    }
    if (opened) await sleep(engine.testMode ? 0 : 600);
    return opened;
  }

  function kept(input, value) {
    return !!input && digits(input.value) === String(Math.round(Number(value) || 0));
  }

  async function fillCell(getInput, value) {
    await awake();
    await unfold(getInput());
    for (let attempt = 0; attempt < 3; attempt++) {
      if (attempt) await sleep(engine.testMode ? 0 : 900);
      const input = getInput();
      if (!input) return { ok: false, input: null };
      if (input.disabled) return { ok: false, input, locked: true };
      const ok = attempt < 2 ? await typeValue(input, value) : setValue(input, value);
      if (attempt === 2) await sleep(engine.testMode ? 0 : 450);
      const now = getInput();
      if (ok && now && digits(now.value) === String(Math.round(Number(value) || 0))) return { ok: true, input: now };
    }
    return { ok: false, input: getInput() };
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

  // A line picked by its code plus values in its description (several properties share code 7109; the sold one
  // is the line holding its plot no. and sector)
  function rowHaving(code, keys, details) {
    const want = (keys || []).map((k) => bare(details?.[k])).filter((v) => v);
    if (!want.length) return null;
    const has = (r) => visible(r) && !r.closest(AUX) && cellOf(r, 0) && want.every((v) => bare(rowDesc(r)).includes(v));
    // by its code first; a property IRIS carried over from an earlier return may sit under another code
    return rowsByCode(code).find(has) || [...engine.doc.querySelectorAll("div.dataRow")].find(has) || null;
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

  // ── Dialog entries (plan schema 2) ──
  // Some IRIS lines are filled through a dialog: the section row stays locked, its Add icon (or "+ Attribute",
  // or a button such as "Add Employer Details") opens a dialog, and ADD creates a child row
  // (div.dataRow.section-detail-child-row, same id) whose boxes are editable. Seen live on 235 and 151 (3-4 Dec 2026).
  const CHILD = "section-detail-child-row";

  function isChild(row) {
    return row.classList.contains(CHILD);
  }

  function ownerRow(e) {
    const rows = e.code ? rowsByCode(e.code).filter(visible) : rowsByDesc(e.find);
    return rows.find((r) => !isChild(r)) || null;           // the owner comes first; its children follow it
  }

  // Tax screens mark child rows with a class; the wealth statement only extends the owner's description
  // ("Motor Vehicle(s) - LEA-123 - - Suzuki - Cultus", seen live 4 Dec 2026)
  function childRows(owner) {
    const base = rowDesc(owner);
    return [...engine.doc.querySelectorAll('div.dataRow[id="' + owner.id + '"]')]
      .filter((r) => r !== owner && !r.closest(AUX) && visible(r) &&
        (isChild(r) || (rowDesc(r) !== base && rowDesc(r).startsWith(base + " -"))));
  }

  function dialogEl() {
    return [...engine.doc.querySelectorAll("mat-dialog-container")].filter(visible).pop() || null;
  }

  // The values each dialog field gets: a fixed value, or a detail the user typed in the panel
  function resolveFields(e, details, asks) {
    const missing = [];
    for (const k of e.needs || []) {
      if (!String(details?.[k] ?? "").trim()) missing.push(asks?.[k]?.ask || k);
    }
    const fields = (e.dialog?.fields || []).map((f) => {
      let value = f.value ?? "";
      if (f.detail) {
        value = String(details?.[f.detail] ?? "").trim();
        if (!value && !asks?.[f.detail]?.optional) missing.push(asks?.[f.detail]?.ask || f.detail);
      }
      return { ...f, value: String(value) };
    });
    return { fields, missing };
  }

  // A child row this entry made before (a second run must not add it twice): its text holds the first field value
  // IRIS drops dashes and spaces (CNIC 61101-1234567-1 shows as "Gift - 6110112345671", live 4 Dec 2026),
  // so compare letters and digits only
  const bare = (s) => norm(s).toLowerCase().replace(/[^a-z0-9]/g, "");
  function existingChild(owner, fields) {
    const key = bare(fields.find((f) => f.value)?.value);
    if (!key) return null;
    return childRows(owner).find((r) => bare(r.textContent).includes(key)) || null;
  }

  function dialogControls(dlg) {
    return [...dlg.querySelectorAll("mat-form-field")].map((ff) => ({
      label: norm(ff.querySelector("mat-label, label")?.textContent).replace(/\s*\*\s*$/, ""),
      input: ff.querySelector("input, textarea"),
      select: ff.querySelector("mat-select"),
    }));
  }

  function setText(input, value) {
    input.focus();
    nativeSetter(input).call(input, value);
    inputEvent(input, value, "insertText");
    // Some IRIS dialogs read the box on a key event, not on input (the 12(7) "+ Attribute" rate stayed "-" after a
    // filled box and Add, live 19 Dec 2026): finish with the last key, as a typing person would
    const k = String(value).slice(-1);
    if (k) for (const t of ["keydown", "keypress", "keyup"]) {
      input.dispatchEvent(new root.KeyboardEvent(t, { key: k, code: /\d/.test(k) ? "Digit" + k : "", bubbles: true }));
    }
    input.dispatchEvent(new root.Event("change", { bubbles: true }));
    if (input.ownerDocument.activeElement === input) input.blur();
    else input.dispatchEvent(new root.FocusEvent("focusout", { bubbles: true }));
    return input.value === value;
  }

  async function chooseOption(select, value) {
    const want = norm(value).toLowerCase();
    const options = () => [...engine.doc.querySelectorAll(".cdk-overlay-container mat-option")].filter(visible);
    const match = () => options().find((o) => norm(o.textContent).toLowerCase() === want) ||
      options().find((o) => norm(o.textContent).toLowerCase().startsWith(want));
    safeClick(select.querySelector(".mat-mdc-select-trigger") || select);
    const opt = await waitFor(match, "'" + value + "' in the list", engine.testMode ? 300 : 6000).catch(() => null);
    if (!opt) {
      engine.doc.dispatchEvent(new root.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));  // close the list
      return false;
    }
    safeClick(opt);
    await sleep(engine.testMode ? 0 : 1200);       // the next list (district, city) loads from this choice
    return true;
  }

  function dialogButton(dlg, text) {
    return [...dlg.querySelectorAll("button")].find((b) => norm(b.textContent).toUpperCase() === text.toUpperCase());
  }

  function opener(e, owner) {
    if (e.open && typeof e.open === "object" && e.open.icon) {
      // an icon with a title on the line itself, e.g. Capital Gain 4042's "Select Property"
      return owner && [...owner.querySelectorAll("mat-icon[title]")].find((m) => m.getAttribute("title") === e.open.icon) || null;
    }
    if (e.open && typeof e.open === "object") {
      const want = norm(e.open.button).toLowerCase();
      return [...engine.doc.querySelectorAll("button, a")]
        .find((b) => visible(b) && norm(b.textContent).toLowerCase().replace(/^\+\s*/, "") === want) || null;
    }
    if (!owner) return null;
    if (e.open === "add-icon") {
      // ids seen: add-adjustable-tax-generic, add-balance-sheet-motor-vehicle, add-precious-possession, giftSimpleDlg ...
      return owner.querySelector('mat-icon[id^="add-"], mat-icon#giftSimpleDlg, mat-icon[title^="Add"]') || null;
    }
    return [...owner.querySelectorAll("button")].find((b) => norm(b.textContent) === e.open) || null;
  }

  // A date from the calendar: its toggle → the year list → the month → the day. The cells carry aria-labels
  // "2019", "March 2019", "15 March 2019" (live 6 Dec 2026, Angular Material datepicker).
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];
  async function pickDate(input, text) {
    const [d, m, y] = String(text).trim().split(/[\/\-.]/).map(Number);
    if (!d || !m || !y || m > 12) return false;
    const toggle = input.closest("mat-form-field")?.querySelector("mat-datepicker-toggle button");
    if (!toggle) return false;
    const pause = () => sleep(engine.testMode ? 0 : 350);
    safeClick(toggle);
    const cal = await waitFor(() => [...engine.doc.querySelectorAll("mat-calendar")].find(visible), "the calendar",
      engine.testMode ? 300 : 4000).catch(() => null);
    if (!cal) return false;
    const cell = (label) => [...cal.querySelectorAll("button.mat-calendar-body-cell")].find((b) =>
      b.getAttribute("aria-label") === label && !b.disabled && b.getAttribute("aria-disabled") !== "true");
    const close = () => engine.doc.dispatchEvent(new root.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    safeClick(cal.querySelector(".mat-calendar-period-button"));          // month view → the years
    await pause();
    for (let i = 0; i < 12 && !cell(String(y)); i++) {
      const years = [...cal.querySelectorAll("button.mat-calendar-body-cell")].map((b) => +b.getAttribute("aria-label"))
        .filter((n) => n);
      const btn = cal.querySelector(years.length && y < Math.min(...years) ? ".mat-calendar-previous-button"
        : ".mat-calendar-next-button");
      if (!btn || btn.disabled) break;
      btn.click();
      await pause();
    }
    for (const label of [String(y), MONTHS[m - 1] + " " + y, d + " " + MONTHS[m - 1] + " " + y]) {
      const b = cell(label);
      if (!b) { close(); return false; }
      b.click();
      await pause();
    }
    await waitFor(() => !cal.isConnected || !visible(cal), "the calendar to close", engine.testMode ? 300 : 3000)
      .catch(() => {});
    return !!input.value.trim();
  }

  // Fill a dialog's fields: typed boxes, lists picked by their text, lookups (IBAN / CNIC search icon)
  async function fillDialogFields(dlg, fields, e, report) {
    for (const f of fields) {
      await awake();
      // Looked up again for every field: picking a list can swap the boxes after it (live 19 Dec 2026: choosing the
      // land area unit replaces the Land Area box with one for that unit, formcontrolname "marla"; typing into the
      // box found before the pick went nowhere, silently)
      const controls = dialogControls(dlg);
      const typeable = controls.filter((c) => c.input && !c.select);
      // (by its label; IRIS sometimes adds a note to it, e.g. "Name (Unverified)" in the Gift dialog, 19 Dec 2026)
      const want = f.label != null ? norm(f.label).toLowerCase() : null;
      const c = want != null
        ? controls.find((x) => x.label.toLowerCase() === want) ||
          controls.find((x) => x.label.toLowerCase().startsWith(want + " ("))
        : typeable[f.pos];
      if (c && c.select) {
        // A list (property type, province, district ...): open it and click the option with that text.
        // Lists that depend on the one before (district after province) load after it is chosen.
        if (f.value && !(await chooseOption(c.select, f.value))) {
          report.push({ ok: false, label: e.label, why: "'" + f.value + "' is not in IRIS's list for '" + c.label + "'" });
        }
        await sleep(engine.testMode ? 0 : 400);   // let IRIS swap in the boxes that depend on this pick
        continue;
      }
      if (!c || !c.input) {
        report.push({ ok: false, label: e.label, why: "dialog field '" + (f.label ?? "#" + f.pos) + "' not found" });
        continue;
      }
      if (c.input.disabled || c.input.readOnly) {
        // Locked. Either IRIS fills it itself (name from CNIC, bank from IBAN), or it unlocks a moment after the box
        // before it is chosen (Land area after its unit, 19 Dec 2026): give it up to 3 s, never skip silently.
        if (!f.value) continue;
        await waitFor(() => !c.input.disabled && !c.input.readOnly, "'" + c.label + "' to unlock",
          engine.testMode ? 100 : 3000).catch(() => null);
        if (c.input.disabled || c.input.readOnly) {
          if (!c.input.value.trim()) {
            report.push({ ok: false, label: e.label, why: "IRIS kept '" + c.label + "' locked and empty, so " +
              (f.value || "it") + " could not be typed" });
          }
          continue;
        }
      }
      if (f.value && c.input.classList.contains("mat-datepicker-input")) {
        // IRIS's date boxes turn red on a typed DD/MM/YYYY; picked from the calendar they save (live 6 Dec 2026)
        if (!(await pickDate(c.input, f.value))) {
          report.push({ ok: false, label: e.label, why: "could not pick " + f.value + " for '" + c.label + "': pick it yourself" });
        }
        continue;
      }
      if (f.value) {
        setText(c.input, f.value);
        if (f.label != null && !f.lookup && !engine.testMode) {
          // Did it land in the box IRIS shows? (the box may have been swapped while typing): retry once, then say so
          await sleep(200);
          const now = () => dialogControls(dlg).find((x) => x.label.toLowerCase() === want) ||
            dialogControls(dlg).find((x) => x.label.toLowerCase().startsWith(want + " ("));
          let box = now();
          if (box?.input && !box.input.value.trim()) { setText(box.input, f.value); await sleep(200); box = now(); }
          if (box?.input && !box.input.value.trim()) {
            report.push({ ok: false, label: e.label, why: "typed " + f.value + " into '" + c.label + "' but IRIS's box " +
              "stayed empty: type it yourself" });
          }
        }
      }
      if (f.lookup) {
        // e.g. the CNIC box has a search icon: IRIS fetches the name from FBR's records
        const ff = c.input.closest("mat-form-field");
        const search = ff && [...ff.querySelectorAll("mat-icon, button")].find((x) => !x.contains(c.input));
        if (search) search.click();
        await sleep(engine.testMode ? 0 : 2500);
        // IRIS fills the locked boxes (account title and bank, or the name) from its records; give it up to 8 s.
        // Found nothing is not a stop: IRIS may still accept the line (19 Dec 2026: it took made-up numbers). Whether
        // the line goes in is decided by IRIS's own button below (it stays disabled if IRIS refuses).
        const locked = dialogControls(dlg).filter((x) => x.input && x.input !== c.input &&
          (x.input.disabled || x.input.readOnly));
        if (locked.length) {
          await waitFor(() => locked.some((x) => x.input.value.trim()), "IRIS's lookup",
            engine.testMode ? 200 : 8000).catch(() => false);
        }
      }
  }
  }

  async function runEntry(e, ctx, report) {
    const { details, asks, onProgress } = ctx;
    const { fields, missing } = resolveFields(e, details, asks);
    // A second dialog that follows the first (4042: Select Property → NEXT → the sale's Property Information)
    const nx = e.dialog?.next ? resolveFields({ dialog: e.dialog.next }, details, asks) : { fields: [], missing: [] };
    missing.push(...nx.missing);
    if (missing.length) {
      report.push({ ok: false, label: e.label, why: "skipped: needs " + missing.join("; ") });
      return;
    }
    const owner = e.target === "none" && e.open?.button ? null : ownerRow(e);
    if (e.target !== "none" && !owner) {
      report.push({ ok: false, label: e.label, why: "row not on screen" });
      return;
    }
    let target = e.target === "child" ? existingChild(owner, fields) : null;
    // A line with nothing typed in its dialog (rent: the property is picked from IRIS's list): its one child is it
    if (!target && e.target === "child" && e.reuse_any) target = childRows(owner)[0] || null;
    // Already added on an earlier run: a line on the page holds every value named in e.seen (plot no., sector ...)
    const seen = (e.seen || []).map((k) => bare(details?.[k])).filter((v) => v);
    // (only lines on the screen in front of us: a Capital Gain line naming the same plot is not the wealth line)
    if (seen.length && [...engine.doc.querySelectorAll("div.dataRow")].some((r) => !r.closest(AUX) && visible(r) &&
      seen.every((v) => bare(rowDesc(r)).includes(v)))) {
      report.push({ ok: true, label: e.label, why: "already on IRIS" });
      return;
    }
    if (e.done_when_filled && owner && [...owner.querySelectorAll("input.amount-cell-input")]
      .some((i) => (i.value || "").replace(/[^0-9]/g, "").replace(/^0+/, ""))) {
      // a line IRIS fills itself after the user's step (Capital Gain 4042): a value there means it was done
      report.push({ ok: true, label: e.label, why: "already on IRIS" });
      return;
    }
    if (e.target === "none") {
      // Nothing to type afterwards (the employer, a remittance): if its first value is already on the page,
      // it was added before; a second run must not add it again
      // The first value that is not a plain amount: an amount alone is too weak to tell (the remittance's 150000 is inside
      // gold's 1,500,000, live 6 Dec 2026), and so is a short value like plot no. "123"
      const key = bare(fields.find((f) => !/^[\d,.\s]*$/.test(f.value || "") && bare(f.value).length >= 6)?.value);
      // (an entry with its own "seen" check was already looked for above, on this screen only)
      if (!e.seen?.length && key && bare(engine.doc.body.textContent).includes(key)) {
        report.push({ ok: true, label: e.label, why: "already on IRIS" });
        return;
      }
    }
    if (!target) {
      const before = owner ? new Set(childRows(owner)) : new Set();
      // target "new": the dialog makes a line with another code (the property register's SAVE makes a 7109 line)
      const beforeNew = new Set(e.new_code ? rowsByCode(e.new_code) : []);
      const btn = opener(e, owner);
      if (!btn) {
        report.push({ ok: false, label: e.label, why: "no Add button for this line" });
        return;
      }
      await awake();
      safeClick(btn);
      const dlg = await waitFor(dialogEl, (e.dialog?.title || "the") + " dialog");
      await fillDialogFields(dlg, fields, e, report);
      let confirm = e.dialog?.confirm || "ADD";
      // "auto": press whichever button the dialog has (Gift, Adjustments in Inflows/Outflows: not all captured)
      if (confirm === "auto") confirm = ["ADD", "SAVE", "SUBMIT", "UPDATE"].find((t) => dialogButton(dlg, t)) || "user";
      // "Select Property" (rent 2001, Capital Gain 4042): each register property is a card titled "Constructed
      // Property, 10 Marla, House 24, Naval Anchorage, ..." (live 6 Dec 2026). SAHARA ticks the one holding the plan's
      // values (house no., sector) and presses ADD. Not found: the user picks (confirm stays "user").
      if (e.dialog?.pick) {
        const want = e.dialog.pick.map((k) => bare(details?.[k])).filter((v) => v);
        const card = want.length && [...dlg.querySelectorAll(".property-card")].find((c) =>
          want.every((v) => bare(c.querySelector(".property-title")?.textContent || c.textContent).includes(v)))
          // no match on house no. / sector (a detail typed differently): if only one property can still be picked,
          // it is that one
          || (() => { const free = [...dlg.querySelectorAll(".property-card:not(.property-card--disabled)")];
            return want.length && free.length === 1 ? free[0] : null; })();
        if (card && card.classList.contains("property-card--disabled")) {
          // already on this line (IRIS greys it out): close the list, nothing to add
          const x = [...dlg.querySelectorAll("button, mat-icon")].find((b) => /^close$/i.test(norm(b.textContent)));
          if (x) x.click();
          report.push({ ok: true, label: e.label, why: "already on IRIS" });
          return;
        }
        if (card) {
          (card.querySelector(".property-info") || card).click();
          if (!card.classList.contains("property-card--checked")) card.querySelector('input[type="checkbox"]')?.click();
          confirm = dialogButton(dlg, "NEXT") ? "NEXT" : "ADD";       // 4042's list has NEXT, rent's has ADD
        }
      }
      const okBtn = confirm !== "user" && dialogButton(dlg, confirm);
      if (okBtn) {
        // IRIS checks lookups (IBAN, CNIC) before it enables ADD
        await waitFor(() => !okBtn.disabled, "the " + confirm + " button to enable", engine.testMode ? 500 : 10000)
          .catch(() => { throw new Error(e.label + ": IRIS did not accept the dialog (it did not recognise the " +
            "number, or a required field is empty)"); });
        dialogClick(okBtn, dlg);
        // A SAVE that IRIS refuses (a red box, e.g. a district it doesn't list) leaves the dialog open: hand it to the
        // user to fix and press SAVE, instead of stalling or moving on as if it were saved (19 Dec 2026)
        if ((/^(SAVE|SUBMIT|UPDATE)$/i.test(confirm) || e.dialog?.confirm === "auto") && !engine.testMode) {
          const closed = await waitFor(() => !dlg.isConnected || !visible(dlg), "the dialog to close", 8000)
            .then(() => true, () => false);
          if (!closed) {
            okBtn.style.outline = "3px solid #f59e0b";
            onProgress && onProgress(report, "Your turn: IRIS did not accept the '" + (e.dialog?.title || "") +
              "' dialog for " + e.label + ". Fix the box IRIS marks in red and press " + confirm +
              " (or close it to skip this line). SAHARA continues after that.");
            await waitFor(() => !dlg.isConnected || !visible(dlg), "you to finish the dialog", engine.userTimeout);
          }
        }
        if (e.dialog?.next) {
          // The next dialog (4042, live 6 Dec 2026: "Property Information" with date of sale, percentage sold,
          // sale price and its own "Update" button)
          const nd = await waitFor(() => { const d = dialogEl(); return d && d !== dlg ? d : null; },
            (e.dialog.next.title || "the next") + " dialog");
          await fillDialogFields(nd, nx.fields, e, report);
          const nb = dialogButton(nd, e.dialog.next.confirm || "ADD");
          if (!nb) throw new Error(e.label + ": no " + e.dialog.next.confirm + " button in the " + e.dialog.next.title + " dialog");
          await waitFor(() => !nb.disabled, "the " + e.dialog.next.confirm + " button to enable", engine.testMode ? 500 : 10000)
            .catch(() => { throw new Error(e.label + ": IRIS did not accept the " + e.dialog.next.title + " dialog " +
              "(a required field is empty or not accepted)"); });
          dialogClick(nb, nd);
          if (!engine.testMode) await waitFor(() => !nd.isConnected || !visible(nd), "the dialog to close");
        }
        // After the pick IRIS may ask for more (the sale value on 4042): say what to type and wait
        if (e.dialog?.then) {
          await sleep(engine.testMode ? 30 : 1500);
          if (dialogEl()) {
            onProgress && onProgress(report, "Your turn (a step IRIS only lets you do yourself): " + e.dialog.then +
              " SAHARA continues after that.");
            await waitFor(() => !dialogEl(), "you to finish this step", engine.userTimeout);
          }
        }
      } else {
        // SAVE / SUBMIT inside a dialog, or a list the user must pick from: the user presses it
        const theirs = dialogButton(dlg, "SAVE") || dialogButton(dlg, "SUBMIT") || dialogButton(dlg, "ADD");
        if (theirs) theirs.style.outline = "3px solid #f59e0b";
        onProgress && onProgress(report, e.dialog?.prompt
          ? "Your turn (a step IRIS only lets you do yourself): " + e.dialog.prompt + " SAHARA continues after that."
          : "Your turn: check the '" + (e.dialog?.title || "") + "' dialog" +
            (dlg.querySelector("mat-select") ? ", pick from its list" : "") + " and press " +
            norm(theirs?.textContent || "its button") + ". SAHARA continues after that.");
        await waitFor(() => !dlg.isConnected || !visible(dlg), "you to press the dialog's button", engine.userTimeout);
        // A guided step can open a second dialog (e.g. the sale value after picking the property): wait for it too
        if (e.dialog?.prompt) {
          await sleep(engine.testMode ? 0 : 1500);
          await waitFor(() => !dialogEl(), "you to finish this step", engine.userTimeout);
        }
      }
      if (!engine.testMode) await waitFor(() => !dlg.isConnected || !visible(dlg), "the dialog to close");
      await sleep(engine.testMode ? 0 : 1200);
      if (e.target === "child") {
        target = await waitFor(() => childRows(owner).find((r) => !before.has(r)), "the new " + e.label + " row", 5000)
          .catch(() => null);
        if (!target) {
          report.push({ ok: false, label: e.label, why: "IRIS did not add the line after the dialog" });
          return;
        }
      } else if (e.target === "row") {
        target = owner;
      } else if (e.target === "new") {
        target = await waitFor(() => rowsByCode(e.new_code).find((r) => !beforeNew.has(r) && visible(r)),
          "the new " + e.label + " line", 5000).catch(() => null);
        if (!target) {
          report.push({ ok: false, label: e.label, why: "IRIS did not add the line after the dialog" });
          return;
        }
      }
    }
    if (e.target === "none" || !e.cells?.length) {
      report.push({ ok: true, label: e.label, why: "" });
      return;
    }
    const rowNow = () => (e.target === "row" ? ownerRow(e) : e.target === "new" ? target
      : owner && (existingChild(owner, fields) || (childRows(owner).includes(target) ? target : null))) || target;
    for (const c of e.cells) {
      if (!cellOf(target, c.col)) { report.push({ ok: false, label: c.label, why: "box not on the line" }); continue; }
      const r = await fillCell(() => cellOf(rowNow(), c.col), c.value);
      if (r.input) mark(r.input, r.ok);
      report.push({ ok: r.ok, label: c.label, value: c.value,
        why: r.ok ? "" : r.locked ? "IRIS has locked this box" : "IRIS did not keep the value" });
    }
  }

  // ── One plan step: go to its screen, add picker rows, fill cells, then the dialog lines ──
  // Folded sections in the screen itself (not the left menu): Employment > Tax Deductions > "Average Tax" holds
  // the 12(7) line, Property > Tax Deductions > "Adjustable Tax" the s.155 one. Open them before looking for lines.
  const MENU = ["employment", "property", "capital gain", "other sources", "tax chargeable", "116 - wealth",
    "business", "agriculture", "foreign"];
  async function unfoldScreen() {
    let opened = false;
    for (const h of panelHeaders()) {
      const p = h.closest("mat-expansion-panel");
      if (!p || p.querySelector("button.data-tab-left-btn") || h.getAttribute("aria-expanded") !== "false") continue;
      if (MENU.some((m) => norm(h.textContent).toLowerCase().startsWith(m))) continue;   // the left menu
      if (!visible(h)) continue;
      safeClick(h); opened = true;
    }
    if (opened) await sleep(engine.testMode ? 0 : 600);
  }

  async function runStep(step, report, ctx = {}) {
    await awake();
    await gotoScreen(step.screen);
    await unfoldScreen();
    for (const add of [step.add, ...(step.add_more || [])]) if (add) await addViaPicker(add, report);
    const seen = {};
    const typed = [];                               // cells SAHARA typed, re-checked once the screen settles
    const emptyLine = new Set();                    // a line whose first box IRIS did not keep
    for (const [ci, c] of step.cells.entries()) {
      if (c.code && emptyLine.has(c.code)) {
        report.push({ ok: false, label: c.label, why: "not typed: IRIS refuses it while the box before it is empty" });
        continue;
      }
      let row;
      if (c.code && c.has) row = rowHaving(c.code, c.has, ctx.details);
      else if (c.code) row = rowByCode(c.code);
      else {
        const k = norm(c.find) + "#" + c.col;
        const i = (seen[k] = (seen[k] ?? -1) + 1);
        row = await waitFor(() => rowsByDesc(c.find)[i], "row " + c.find, 3000).catch(() => null);
      }
      if (!row && soldAndGone(c)) {
        report.push({ ok: true, label: c.label, why: "IRIS took it out of the wealth statement after the sale" });
        continue;
      }
      if (!row || !cellOf(row, c.col)) {
        report.push({ ok: false, label: c.label, why: "row not on screen" });
        continue;
      }
      const k = c.code ? null : norm(c.find) + "#" + c.col;
      const idx = k ? seen[k] : 0;
      const again = () => cellOf(c.code && c.has ? rowHaving(c.code, c.has, ctx.details)
        : c.code ? rowByCode(c.code) : rowsByDesc(c.find)[idx], c.col);
      let r = await fillCell(again, c.value);
      // IRIS can redraw a line a moment after a box was typed and drop the value (s.155 rent, live 19 Dec 2026:
      // the box turned green, then went empty, so the tax beside it was refused: "enter the taxable value first").
      // Before typing the next box on the same line, wait for that and type it again.
      const next = step.cells[ci + 1];
      if (r.ok && next && next.code && next.code === c.code && !engine.testMode) {
        await sleep(1500);
        if (!kept(again(), c.value)) r = await fillCell(again, c.value);
        if (r.ok && !kept(again(), c.value)) r = { ok: false, input: again() };
      }
      if (r.input) mark(r.input, r.ok);
      report.push({ ok: r.ok, label: c.label, value: c.value,
        why: r.ok ? "" : r.locked ? "IRIS has locked this box" : "IRIS did not keep the value" });
      if (r.ok) typed.push({ c, again, entry: report[report.length - 1] });
      else if (c.code && next && next.code === c.code && !r.locked) emptyLine.add(c.code);
    }
    // Once the screen has settled, check every typed box once more and retype any IRIS emptied
    if (typed.length && !engine.testMode) {
      await sleep(1500);
      for (const t of typed) {
        if (kept(t.again(), t.c.value)) continue;
        const r = await fillCell(t.again, t.c.value);
        if (r.input) mark(r.input, r.ok);
        if (!r.ok) Object.assign(t.entry, { ok: false, why: "IRIS emptied the box after it was typed" });
      }
    }
    for (const e of step.entries || []) {
      ctx.onProgress && ctx.onProgress(report, e.label);
      try {
        await runEntry(e, ctx, report);
        // a line whose result shows only as text on the page (the 12(7) rate: "...Relevant Rate: 8.75"):
        // check IRIS shows it, so a rate that did not stick is reported, not counted as filled
        if (e.expect && !engine.testMode) {
          await sleep(1000);
          const last = report[report.length - 1];
          if (last && last.label === e.label && last.ok && !hasText(e.expect)) {
            Object.assign(last, { ok: false, why: `IRIS does not show "${e.expect}" after the dialog` });
          }
        }
      } catch (err) {
        report.push({ ok: false, label: e.label, why: err.message });
        const dlg = dialogEl();                     // never leave a half-filled dialog open over the next line
        const close = dlg && (dialogButton(dlg, "CLOSE") || dialogButton(dlg, "CANCEL"));
        if (close) close.click();
      }
    }
  }

  // ── Verify: revisit every screen and check each value is still there (i.e. reached IRIS's form) ──
  function checkCell(input, c, report) {
    const ok = !!input && digits(input.value) === String(Math.round(c.value));
    if (input) mark(input, ok);
    report.push({ ok, label: c.label, value: c.value,
      why: ok ? "" : input ? "shows " + (input.value || "nothing") + " instead of " + c.value : "line not on screen" });
  }

  function context(plan, details, onProgress) {
    const asks = Object.fromEntries((plan.details || []).map((d) => [d.key, d]));
    const merged = Object.fromEntries((plan.details || []).filter((d) => d.default).map((d) => [d.key, d.default]));
    for (const [k, v] of Object.entries(details || {})) if (String(v ?? "").trim()) merged[k] = v;
    return { details: merged, asks, onProgress };
  }

  // A line chosen from a detail the user typed: {"by": "vehicle_0_cc", "bands": [[850, "...Up to 850 cc..."], ...]}
  // picks the first band whose limit is at least the number typed (231B lines go by engine size). null = not known.
  function pickBand(item, details) {
    if (!item || typeof item !== "object") return item;
    const n = parseInt(String(details?.[item.by] ?? "").replace(/[^0-9]/g, ""), 10);
    if (!n) return null;
    const band = item.bands.find(([max]) => n <= max);
    return band ? band[1] : null;
  }

  // The plan with every engine-size item turned into its IRIS line; an entry whose line is not known yet
  // (no engine size typed) keeps a note of the detail it needs and is skipped with that reason
  function resolvePlan(plan, details) {
    const items = (a) => a && { ...a, items: a.items.map((i) => pickBand(i, details)).filter(Boolean) };
    return { ...plan, steps: plan.steps.map((st) => ({
      ...st,
      add: items(st.add),
      add_more: (st.add_more || []).map(items),
      entries: (st.entries || []).map((e) => (e.find && typeof e.find === "object")
        ? { ...e, find: pickBand(e.find, details) || undefined, needs: [e.find.by] } : e),
    })) };
  }

  async function verifyAll(plan, onProgress, details) {
    const report = [];
    const ctx = context(plan, details, onProgress);
    plan = resolvePlan(plan, ctx.details);
    for (const step of plan.steps) {
      onProgress && onProgress(report, "Checking " + step.title);
      try {
        await gotoScreen(step.screen);
      } catch (e) {
        report.push({ ok: false, label: step.title, why: e.message });
        continue;
      }
      const seen = {};
      for (const c of step.cells) {
        let row;
        if (c.code && c.has) row = rowHaving(c.code, c.has, ctx.details);
        else if (c.code) row = rowByCode(c.code);
        else {
          const k = norm(c.find) + "#" + c.col;
          row = rowsByDesc(c.find)[(seen[k] = (seen[k] ?? -1) + 1)];
        }
        if (!row && soldAndGone(c)) {
          report.push({ ok: true, label: c.label, why: "IRIS took it out of the wealth statement after the sale" });
          continue;
        }
        checkCell(cellOf(row, c.col), c, report);
      }
      for (const e of step.entries || []) {
        if (e.expect) {
          report.push(hasText(e.expect) ? { ok: true, label: e.label, value: e.expect }
            : { ok: false, label: e.label, why: `IRIS does not show "${e.expect}"` });
          continue;
        }
        if (!e.cells?.length) continue;
        const { fields, missing } = resolveFields(e, ctx.details, ctx.asks);
        if (missing.length) { report.push({ ok: false, label: e.label, why: "skipped: needs " + missing.join("; ") }); continue; }
        const owner = ownerRow(e);
        let target = !owner ? null : e.target === "row" ? owner : existingChild(owner, fields);
        // a line made by picking from a list (rent 2001): nothing typed in its dialog to find it by; its line is it
        if (!target && owner && e.target === "child" && e.reuse_any) target = childRows(owner)[0] || null;
        // a line just added by a dialog can take a moment to appear (the gift on 7091, live 20 Dec 2026): look again
        if (!target && owner && e.target !== "row" && !engine.testMode) {
          for (let i = 0; i < 3 && !target; i++) { await sleep(1000); target = existingChild(owner, fields); }
        }
        for (const c of e.cells) checkCell(target && cellOf(target, c.col), c, report);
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

  // A sold property's line set to 0 (step after Capital Gain 4042): when the line is gone, IRIS removed the property
  // itself once 4042 recorded it as sold (live 19 Dec 2026: House G-11 gone, 4042 gain 7,000,000, unreconciled 0).
  // A property that was never saved cannot get here quietly: its register step already reported it.
  function soldAndGone(c) {
    return !!(c.has && Number(c.value) === 0 && /\(sold\)/.test(c.label || ""));
  }

  // The wealth statement's assets and liabilities, added first (button "1. Add my assets"): IRIS's Capital Gain 4042
  // and rent can only pick a property already saved in the property register. Setting a sold property's line to 0
  // is not part of it: that must come after 4042 has taken the cost from the line (live 6 Dec 2026).
  function isAssetStep(step) {
    const sc = step.screen || [];
    return sc[0] === "116 - Wealth Statement" && sc[1] === "Personal Assets / Liabilities" && !/: sold, so 0/.test(step.title || "");
  }

  /** part: "assets" = only the assets and liabilities; "rest" = everything else; anything else = the whole plan. */
  async function fillAll(plan, onProgress, details, part) {
    const report = [];
    const ctx = context(plan, details, onProgress);
    plan = resolvePlan(plan, ctx.details);
    if (onSourcesScreen()) {
      await fillSources(plan, report);
      onProgress && onProgress(report, "Sources ticked. Click 'Start Return Filling', then press Fill again.");
      return report;
    }
    const steps = part === "assets" ? plan.steps.filter(isAssetStep)
      : part === "rest" ? plan.steps.filter((s) => !isAssetStep(s)) : plan.steps;
    for (const step of steps) {
      onProgress && onProgress(report, step.title);
      try {
        await runStep(step, report, ctx);
      } catch (e) {
        report.push({ ok: false, label: step.title, why: e.message });
      }
    }
    onProgress && onProgress(report, "Done");
    return report;
  }

  Object.assign(engine, {
    norm, setValue, typeValue, verifyAll, rowByCode, rowsByDesc, cellOf, gotoScreen, addViaPicker, addButtonFor,
    runStep, runEntry, rowsByCode, rowHaving, resolveFields, pickBand, resolvePlan, chooseOption, ownerRow, childRows, rowDesc, fillCell, unfold, awake, context, fillSources, fillAll, isAssetStep, soldAndGone, onSourcesScreen, safeClick,
  });
  root.SaharaFiller = engine;
})(typeof window !== "undefined" ? window : globalThis);
