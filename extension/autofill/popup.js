const $ = (id) => document.getElementById(id);
const rs = (n) => "Rs " + Math.round(Math.abs(Number(n) || 0)).toLocaleString("en-PK");
$("ver").textContent = "version " + chrome.runtime.getManifest().version;

function show() {
  chrome.storage.local.get(["plan", "planAt", "planFrom"], ({ plan, planAt, planFrom }) => {
    if (!plan) {
      $("status").innerHTML = "<b>No plan loaded.</b><div class='muted'>In SAHARA, press <b>Send to IRIS</b> on your filing draft.</div>";
      return;
    }
    const e = plan.expect || {};
    const head = e.balance < 0 ? "Refund " + rs(e.balance) : e.balance > 0 ? "Payable " + rs(e.balance) : "Nothing to pay";
    const n = plan.steps.reduce((k, s) => k + s.cells.length, 0);
    $("status").innerHTML = `<div class="big ${e.balance > 0 ? "pay" : ""}">${head}</div>
      <div class="muted">Tax year ${plan.tax_year} · ${n} figures in ${plan.steps.length} sections</div>
      <div class="muted">From ${planFrom === "bundled test plan" ? "the built-in test plan" : planFrom || "a plan file"}, ${new Date(planAt || Date.now()).toLocaleString()}</div>`;
  });
}
$("file").addEventListener("change", async (e) => {
  try {
    const plan = JSON.parse(await e.target.files[0].text());
    if (plan.schema !== "sahara-iris-autofill/1") throw new Error("This is not a SAHARA plan file.");
    await chrome.storage.local.set({ plan, planAt: Date.now(), planFrom: "a plan file" });
    show();
  } catch (err) { $("status").textContent = "Error: " + err.message; }
});
$("open").addEventListener("click", () => chrome.tabs.create({ url: "https://iris.fbr.gov.pk/" }));
$("sahara").addEventListener("click", () => chrome.tabs.create({ url: "http://localhost:3000/dashboard" }));
$("clear").addEventListener("click", () => chrome.storage.local.remove(["plan", "planAt", "planFrom", "todoDone"], show));
chrome.storage.onChanged.addListener(show);
show();
