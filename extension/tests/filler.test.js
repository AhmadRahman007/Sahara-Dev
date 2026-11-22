// Runs the autofill engine against real IRIS 2.0 pages captured on 21 Nov 2026 (fixtures/).
// jsdom has no Angular, so these tests prove the engine finds the right boxes, tiles, buttons and picker
// items and types into them; that Angular keeps the values is checked on the live portal.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const FIX = path.join(__dirname, "..", "fixtures");
const ENGINE = fs.readFileSync(path.join(__dirname, "..", "autofill", "filler.js"), "utf8");
const PLAN = JSON.parse(fs.readFileSync(path.join(__dirname, "golden_plan.json"), "utf8"));

function page(fixture) {
  const html = JSON.parse(fs.readFileSync(path.join(FIX, fixture), "utf8")).frames[0].html;
  const dom = new JSDOM(html, { runScripts: "outside-only", url: "https://iris.fbr.gov.pk/nitr/workflow" });
  dom.window.eval(ENGINE);
  const F = dom.window.SaharaFiller;
  F.testMode = true;
  F.stepDelay = 0;
  F.timeout = 500;
  return { F, doc: dom.window.document, win: dom.window };
}

test("salary rows are found by code and locked boxes are respected", () => {
  const { F } = page("iris_salary_125901.json");
  const row = F.rowByCode("1009");
  assert.ok(row, "row 1009");
  assert.match(F.norm(row.textContent), /Pay, Wages or Other Remuneration/);
  assert.equal(F.cellOf(row, 0).disabled, false, "Total Income is editable");
  assert.equal(F.cellOf(row, 1).disabled, true, "Final Tax is locked");
  assert.equal(F.cellOf(F.rowByCode("1000"), 0).disabled, true, "Total row is locked");
});

test("typing goes digit by digit with real key events, like a person", async () => {
  const { F } = page("iris_salary_125901.json");
  const input = F.cellOf(F.rowByCode("1009"), 0);
  input.value = "5";                                   // something already there gets cleared first
  const n = {};
  for (const ev of ["keydown", "keypress", "input", "keyup", "change", "focusout"])
    input.addEventListener(ev, (e) => { n[ev] = (n[ev] || 0) + 1; if (ev === "keypress") n.codes = (n.codes || "") + String.fromCharCode(e.which); });
  assert.ok(await F.typeValue(input, 2880000));
  assert.equal(input.value, "2880000");
  assert.equal(n.keypress, 7);
  assert.equal(n.codes, "2880000", "keypress carries which/keyCode (IRIS's onkeypress filter reads it)");
  assert.equal(n.input, 8, "one clear + seven digits");
  assert.equal(n.change, 1);
  assert.equal(n.focusout, 1);
});

test("the Salary step of the golden plan fills every cell", async () => {
  const { F, doc } = page("iris_salary_125901.json");
  const report = [];
  await F.runStep(PLAN.steps.find((s) => s.screen[1] === "Salary"), report);
  assert.ok(report.length >= 3);
  assert.ok(report.every((r) => r.ok), JSON.stringify(report));
  assert.equal(F.cellOf(F.rowByCode("1049"), 2).value, "180000");
  assert.equal(doc.querySelectorAll('[data-sahara="filled"]').length, report.length);
});

test("tax deducted u/s 149 goes into the right two boxes", async () => {
  const { F } = page("iris_deductions_130002.json");
  const report = [];
  await F.runStep(PLAN.steps.find((s) => s.title.startsWith("Tax deducted from salary")), report);
  assert.ok(report.every((r) => r.ok), JSON.stringify(report));
  const row = F.rowByCode("64020004");
  assert.equal(F.cellOf(row, 1).value, String(PLAN.steps[1].cells[1].value));
});

test("menu navigation picks Tax Deductions under the right section", async () => {
  const { F, doc } = page("iris_salary_125901.json");
  let clicked = null;
  doc.querySelectorAll("button.data-tab-left-btn").forEach((b) =>
    b.addEventListener("click", () => (clicked = b.closest("mat-expansion-panel").querySelector("mat-expansion-panel-header").textContent)));
  await F.gotoScreen(["Employment", "Tax Deductions"]);
  assert.match(clicked, /Employment/);
});

test("income-source tiles: clicks Salary only, and Residency Yes", async () => {
  const { F, doc } = page("iris_00_sources.json");
  assert.ok(F.onSourcesScreen());
  const clicked = [];
  doc.querySelectorAll(".source-checkbox-wrapper").forEach((t) =>
    t.addEventListener("click", () => clicked.push(F.norm(t.textContent))));
  let radio = null;
  doc.querySelectorAll("#sec-residential-status label").forEach((l) => l.addEventListener("click", () => (radio = F.norm(l.textContent))));
  const report = [];
  await F.fillSources(PLAN, report);
  assert.deepEqual(clicked, ["Income from Salary"]);
  assert.equal(radio, "Yes");
});

test("withholding picker: the right '+ Section' and the right item", async () => {
  const { F, doc } = page("iris_section_withholding_131401.json");
  const btn = F.addButtonFor({ button: "+ Section", section: "Adjustable Tax" });
  assert.ok(btn, "+ Section button for Adjustable Tax");
  const want = "Electricity Bill of Domestic Consumer u/s 235";
  const card = [...doc.querySelectorAll(".cdk-overlay-container .source-card")].find((c) => F.norm(c.textContent) === want);
  assert.ok(card, "item offered");
  let picked = false, added = false;
  const addBtn = [...doc.querySelectorAll(".cdk-overlay-container button")].find((b) => F.norm(b.textContent) === "ADD");
  assert.ok(addBtn.disabled, "IRIS keeps ADD disabled until an item is ticked");
  card.addEventListener("click", () => { picked = true; addBtn.disabled = false; }); // what Angular does
  addBtn.addEventListener("click", () => (added = true));
  await F.addViaPicker({ button: "+ Section", section: "Adjustable Tax", items: [want] }, []);
  assert.ok(picked && added);
});

test("every expense in the golden plan is offered by the + Expenses picker", () => {
  const { F, doc } = page("iris_personal_expenense_131304.json");
  const offered = new Set([...doc.querySelectorAll(".cdk-overlay-container .source-card")].map((c) => F.norm(c.textContent)));
  const step = PLAN.steps.find((s) => s.add && s.add.button === "+ Expenses");
  for (const item of step.add.items) assert.ok(offered.has(item), item);
});

test("rows IRIS already added from FBR records are not added twice", async () => {
  const { F, doc } = page("iris_section_withholding_131401.json");
  assert.equal(F.rowsByDesc("Cellphone Bill u/s 236(1)(a)").length, 1, "IRIS pre-added this row");
  let opened = false;
  F.addButtonFor({ button: "+ Section", section: "Adjustable Tax" }).addEventListener("click", () => (opened = true));
  await F.addViaPicker({ button: "+ Section", section: "Adjustable Tax", items: ["Cellphone Bill u/s 236(1)(a)"] }, []);
  assert.equal(opened, false);
});

test("Verify catches a value that did not stay", async () => {
  const { F } = page("iris_salary_125901.json");
  const step = PLAN.steps.find((s) => s.screen[1] === "Salary");
  await F.runStep(step, []);
  const plan = { steps: [step] };
  assert.ok((await F.verifyAll(plan)).every((r) => r.ok));
  F.cellOf(F.rowByCode("1049"), 2).value = "";        // what IRIS did to tax deducted on 21 Nov
  const bad = (await F.verifyAll(plan)).filter((r) => !r.ok);
  assert.equal(bad.length, 1);
  assert.match(bad[0].why, /nothing instead of 180,000/);
});

test("the engine refuses to press Submit or Save", () => {
  const { F, doc } = page("iris_salary_125901.json");
  const submit = [...doc.querySelectorAll("button, a, span")].find((b) => F.norm(b.textContent) === "Submit");
  assert.ok(submit);
  assert.throws(() => F.safeClick(submit), /Refusing/);
});
