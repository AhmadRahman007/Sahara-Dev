// Receives the autofill plan from the SAHARA web app ("Send to IRIS") and keeps it for the IRIS panel.
const SCHEMAS = ["sahara-iris-autofill/1", "sahara-iris-autofill/2"];

chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
  if (msg && msg.type === "sahara-plan" && msg.plan && SCHEMAS.includes(msg.plan.schema)) {
    chrome.storage.local.set({ plan: msg.plan, planFrom: sender.origin, planAt: Date.now() }, () => reply({ ok: true }));
    return true;
  }
  if (msg && msg.type === "ping") { reply({ ok: true, version: chrome.runtime.getManifest().version }); return; }
  reply({ ok: false, error: "Not a SAHARA plan" });
});
