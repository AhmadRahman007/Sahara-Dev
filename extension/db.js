// SAHARA's database for the extension: sign in with the SAHARA account (Supabase Auth, email + password) and read
// the user's approved filings (table public.filings). Plain REST, no library. Row-level security returns only the
// signed-in user's rows, so the extension can never see anyone else's plan.
(function (root) {
  const SCHEMAS = ["sahara-iris-autofill/1", "sahara-iris-autofill/2"];

  function base(cfg) {
    const url = String(cfg?.url || "").trim().replace(/\/+$/, "");
    if (!/^https:\/\/[^/]+$/.test(url) || !cfg?.anonKey) throw new Error("SAHARA's database is not set up in the extension yet.");
    return url;
  }

  async function call(fetchFn, url, init) {
    let res;
    try { res = await fetchFn(url, init); } catch { throw new Error("Can't reach SAHARA's database. Check your internet connection."); }
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = body.error_description || body.msg || body.message || body.error || ("HTTP " + res.status);
      const err = new Error(/invalid login/i.test(msg) ? "Wrong email or password." : msg);
      err.status = res.status;
      throw err;
    }
    return body;
  }

  // Sign in; returns the session to keep (tokens, expiry, email)
  async function signIn(cfg, email, password, fetchFn = root.fetch.bind(root)) {
    const b = await call(fetchFn, base(cfg) + "/auth/v1/token?grant_type=password", {
      method: "POST", headers: { apikey: cfg.anonKey, "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    return session(b);
  }

  async function refresh(cfg, s, fetchFn = root.fetch.bind(root)) {
    const b = await call(fetchFn, base(cfg) + "/auth/v1/token?grant_type=refresh_token", {
      method: "POST", headers: { apikey: cfg.anonKey, "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: s.refresh_token }),
    });
    return session(b);
  }

  function session(b) {
    return { access_token: b.access_token, refresh_token: b.refresh_token, email: b.user?.email || "",
      expires_at: Date.now() + (Number(b.expires_in) || 3600) * 1000 };
  }

  // A session good for at least another minute (refreshed if needed); null if it can't be renewed
  async function fresh(cfg, s, fetchFn = root.fetch.bind(root)) {
    if (!s?.access_token) return null;
    if (s.expires_at - Date.now() > 60000) return s;
    try { return await refresh(cfg, s, fetchFn); } catch { return null; }
  }

  // The user's filings, newest year first: [{tax_year, status, updated_at, has_plan}]
  async function listFilings(cfg, s, fetchFn = root.fetch.bind(root)) {
    const rows = await call(fetchFn, base(cfg) + "/rest/v1/filings?select=tax_year,status,updated_at,schema:iris_plan->>schema" +
      "&order=tax_year.desc", { headers: { apikey: cfg.anonKey, Authorization: "Bearer " + s.access_token } });
    return rows.map((r) => ({ tax_year: r.tax_year, status: r.status, updated_at: r.updated_at, has_plan: !!r.schema }));
  }

  // The year's IRIS plan, checked to be a SAHARA plan
  async function loadPlan(cfg, s, taxYear, fetchFn = root.fetch.bind(root)) {
    const rows = await call(fetchFn, base(cfg) + "/rest/v1/filings?select=iris_plan,updated_at&tax_year=eq." +
      encodeURIComponent(taxYear), { headers: { apikey: cfg.anonKey, Authorization: "Bearer " + s.access_token } });
    const plan = rows[0]?.iris_plan;
    if (!plan) throw new Error("No approved " + taxYear + " filing in your SAHARA account yet. In SAHARA, finish your " +
      "return and press 'Approve and save for the IRIS extension'.");
    if (!SCHEMAS.includes(plan.schema)) throw new Error("The saved plan is not one this extension can read. Update the extension.");
    return { plan, updated_at: rows[0].updated_at };
  }

  const api = { signIn, refresh, fresh, listFilings, loadPlan };
  root.SaharaDB = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof self !== "undefined" ? self : globalThis);
