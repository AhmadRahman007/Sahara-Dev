// Popup: sign in with the SAHARA account and load a year's plan from SAHARA's database, or load a plan file.
const $ = (id) => document.getElementById(id);
const SCHEMA = /^sahara-iris-autofill\/[12]$/;

function show() {
  chrome.storage.local.get(["plan", "planAt", "planFrom"], ({ plan, planAt, planFrom }) => {
    $("out").textContent = plan
      ? `Plan loaded: tax year ${plan.tax_year}, ${plan.steps.length} sections` +
        (planFrom === "sahara-db" ? " (from your SAHARA account)" : "") +
        `\n${new Date(planAt || Date.now()).toLocaleString()}`
      : "No plan loaded yet.";
  });
}

function message(text, err) {
  $("acctMsg").textContent = text || "";
  $("acctMsg").className = err ? "err" : "";
}

// The connection: config.js if filled in, otherwise what the user saved here once
async function config() {
  const fixed = self.SAHARA_DB || {};
  if (fixed.url && fixed.anonKey) return fixed;
  const { saharaDb } = await chrome.storage.local.get("saharaDb");
  return saharaDb && saharaDb.url && saharaDb.anonKey ? saharaDb : null;
}

async function render() {
  const cfg = await config();
  $("setup").hidden = !!cfg;
  if (!cfg) { $("login").hidden = $("account").hidden = true; return; }
  let { saharaSession: s } = await chrome.storage.local.get("saharaSession");
  s = await SaharaDB.fresh(cfg, s);
  if (s) await chrome.storage.local.set({ saharaSession: s });
  else await chrome.storage.local.remove("saharaSession");
  $("login").hidden = !!s;
  $("account").hidden = !s;
  if (!s) return;
  $("who").textContent = "Signed in as " + s.email;
  $("years").textContent = "Loading your filings…";
  try {
    const rows = await SaharaDB.listFilings(cfg, s);
    $("years").innerHTML = "";
    if (!rows.length) {
      $("years").textContent = "No approved filings yet. In SAHARA, finish your return and press " +
        "'Approve and save for the IRIS extension'.";
    }
    for (const r of rows) {
      const line = document.createElement("div");
      line.className = "yr";
      const label = document.createElement("span");
      label.textContent = `Tax year ${r.tax_year}` + (r.status === "filed" ? " (filed)" : "") +
        ` · ${new Date(r.updated_at).toLocaleDateString()}`;
      const btn = document.createElement("button");
      btn.textContent = `Load my ${r.tax_year} plan`;
      btn.disabled = !r.has_plan;
      btn.addEventListener("click", () => loadYear(cfg, r.tax_year));
      line.append(label, btn);
      $("years").append(line);
    }
  } catch (e) {
    $("years").textContent = "";
    message(e.message, true);
  }
}

async function loadYear(cfg, year) {
  message("Loading…");
  try {
    let { saharaSession: s } = await chrome.storage.local.get("saharaSession");
    s = await SaharaDB.fresh(cfg, s);
    if (!s) { message("Please sign in again.", true); return render(); }
    const { plan } = await SaharaDB.loadPlan(cfg, s, year);
    await chrome.storage.local.set({ plan, planAt: Date.now(), planFrom: "sahara-db", saharaSession: s });
    message(`Your ${year} plan is loaded. Open IRIS: the SAHARA panel is ready.`);
    show();
  } catch (e) { message(e.message, true); }
}

$("saveCfg").addEventListener("click", async () => {
  const url = $("cfgUrl").value.trim().replace(/\/+$/, ""), anonKey = $("cfgKey").value.trim();
  if (!/^https:\/\/[^/]+\.supabase\.co$/.test(url) || anonKey.length < 20) {
    return message("Paste the URL (https://….supabase.co) and the anon key from frontend/.env.local.", true);
  }
  await chrome.storage.local.set({ saharaDb: { url, anonKey } });
  message("");
  render();
});

$("login").addEventListener("submit", async (e) => {
  e.preventDefault();
  message("Signing in…");
  try {
    const s = await SaharaDB.signIn(await config(), $("email").value.trim(), $("password").value);
    await chrome.storage.local.set({ saharaSession: s });   // tokens only, never the password
    $("password").value = "";
    message("");
    render();
  } catch (err) { message(err.message, true); }
});

$("signout").addEventListener("click", async () => {
  await chrome.storage.local.remove("saharaSession");
  message("Signed out.");
  render();
});

$("file").addEventListener("change", async (e) => {
  try {
    const plan = JSON.parse(await e.target.files[0].text());
    if (!SCHEMA.test(plan.schema || "")) throw new Error("This is not a SAHARA autofill plan.");
    await chrome.storage.local.set({ plan, planAt: Date.now(), planFrom: "file" });
    show();
  } catch (err) { $("out").textContent = "Error: " + err.message; }
});
$("open").addEventListener("click", () => chrome.tabs.create({ url: "https://iris.fbr.gov.pk/" }));
$("clear").addEventListener("click", () => chrome.storage.local.remove(["plan", "planAt", "planFrom", "details"], show));
show();
render();
