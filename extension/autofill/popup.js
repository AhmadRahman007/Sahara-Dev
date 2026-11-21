const out = document.getElementById("out");
function show() {
  chrome.storage.local.get(["plan", "planAt"], ({ plan, planAt }) => {
    out.textContent = plan
      ? `Plan loaded (${plan.steps.length} sections, tax year ${plan.tax_year})\n${new Date(planAt || Date.now()).toLocaleString()}`
      : "No plan loaded yet.";
  });
}
document.getElementById("file").addEventListener("change", async (e) => {
  try {
    const plan = JSON.parse(await e.target.files[0].text());
    if (plan.schema !== "sahara-iris-autofill/1") throw new Error("This is not a SAHARA autofill plan.");
    await chrome.storage.local.set({ plan, planAt: Date.now() });
    show();
  } catch (err) { out.textContent = "Error: " + err.message; }
});
document.getElementById("open").addEventListener("click", () => chrome.tabs.create({ url: "https://iris.fbr.gov.pk/" }));
document.getElementById("clear").addEventListener("click", () => chrome.storage.local.remove(["plan", "planAt"], show));
show();
