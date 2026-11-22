// Receives the autofill plan from the SAHARA web app ("Send to IRIS") and keeps it for the IRIS panel.
const SCHEMA = "sahara-iris-autofill/1";

chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
  if (msg && msg.type === "sahara-plan" && msg.plan && msg.plan.schema === SCHEMA) {
    chrome.storage.local.set({ plan: msg.plan, planFrom: "SAHARA (" + sender.origin + ")", planAt: Date.now() }, () => reply({ ok: true }));
    return true;
  }
  if (msg && msg.type === "ping") { reply({ ok: true, version: chrome.runtime.getManifest().version }); return; }
  reply({ ok: false, error: "Not a SAHARA plan" });
});

// Development convenience: if no plan is loaded yet and a test plan ships inside the extension folder
// (sahara_test_plan.json), load it, so testing needs no file picker.
async function loadBundledTestPlan() {
  const { plan } = await chrome.storage.local.get("plan");
  if (plan) return;
  try {
    const res = await fetch(chrome.runtime.getURL("sahara_test_plan.json"));
    if (!res.ok) return;
    const p = await res.json();
    if (p.schema === SCHEMA) await chrome.storage.local.set({ plan: p, planAt: Date.now(), planFrom: "bundled test plan" });
  } catch (e) { /* no bundled plan: nothing to do */ }
}
chrome.runtime.onInstalled.addListener(loadBundledTestPlan);
chrome.runtime.onStartup.addListener(loadBundledTestPlan);
