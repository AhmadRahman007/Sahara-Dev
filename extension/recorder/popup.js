// Collects every visible form control on the current IRIS screen (all frames) plus the page HTML,
// and downloads it as one JSON file. Read-only: it never changes a value or clicks anything.
function collect() {
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  const labelFor = (e) => {
    if (e.labels && e.labels[0]) return clean(e.labels[0].innerText);
    const by = e.getAttribute("aria-labelledby");
    if (by) return clean(by.split(" ").map((id) => document.getElementById(id)?.innerText || "").join(" "));
    const ff = e.closest("mat-form-field, .mat-mdc-form-field");
    if (ff) { const l = ff.querySelector("mat-label, label"); if (l) return clean(l.innerText); }
    const cell = e.closest("td, th");
    if (cell && cell.previousElementSibling) return clean(cell.previousElementSibling.innerText);
    return "";
  };
  const fields = [...document.querySelectorAll(
    "input, select, textarea, mat-select, [role=combobox], [role=checkbox], [role=radio], [contenteditable=true]"
  )].filter((e) => e.type !== "hidden").map((e, i) => {
    const row = e.closest("tr, mat-row, mat-form-field, .form-group, .row, li");
    const r = e.getBoundingClientRect();
    return {
      i, tag: e.tagName.toLowerCase(), type: e.type || e.getAttribute("role") || "",
      id: e.id, name: e.getAttribute("name") || "", formcontrolname: e.getAttribute("formcontrolname") || "",
      placeholder: e.getAttribute("placeholder") || "", aria: e.getAttribute("aria-label") || "",
      label: labelFor(e), row: row ? clean(row.innerText).slice(0, 300) : "",
      classes: (e.className && e.className.baseVal === undefined ? e.className : "").slice(0, 200),
      value: e.type === "password" ? "" : (e.value ?? e.getAttribute("aria-checked") ?? ""),
      checked: !!e.checked, disabled: !!e.disabled, readonly: !!e.readOnly, visible: r.width > 0 && r.height > 0,
    };
  });
  const texts = (sel) => [...document.querySelectorAll(sel)].map((e) => clean(e.innerText)).filter(Boolean);
  return {
    url: location.href, title: document.title, frame: window === top ? "top" : "child",
    headings: texts("h1,h2,h3,h4,h5,legend,mat-card-title"),
    tabs: texts("[role=tab], .mat-mdc-tab, .nav-link"),
    buttons: texts("button, [role=button], input[type=submit]").slice(0, 200),
    fields,
    html: document.documentElement.outerHTML,
  };
}

document.getElementById("go").addEventListener("click", async () => {
  const out = document.getElementById("out");
  const name = (document.getElementById("name").value || "screen").replace(/[^a-z0-9_-]+/gi, "_");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const results = await chrome.scripting.executeScript({ target: { tabId: tab.id, allFrames: true }, func: collect });
    const frames = results.map((r) => r.result).filter(Boolean);
    const data = { captured_at: new Date().toISOString(), screen: name, frames };
    const blob = new Blob([JSON.stringify(data, null, 1)], { type: "application/json" });
    const stamp = new Date().toISOString().slice(11, 19).replace(/:/g, "");
    await chrome.downloads.download({ url: URL.createObjectURL(blob), filename: `sahara_iris/iris_${name}_${stamp}.json` });
    const n = frames.reduce((a, f) => a + f.fields.length, 0);
    out.textContent = `Saved ${n} fields from ${frames.length} frame(s).\nDownloads/sahara_iris/iris_${name}_${stamp}.json`;
  } catch (e) {
    out.textContent = "Error: " + e.message;
  }
});
