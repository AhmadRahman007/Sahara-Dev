// SAHARA's database (Supabase). Copy the two values from frontend/.env.local:
//   url     = NEXT_PUBLIC_SUPABASE_URL
//   anonKey = NEXT_PUBLIC_SUPABASE_ANON_KEY
// The anon key is a public key (the web app ships it too); row-level security lets each user read only their own
// filings. Left empty, the popup asks for them once and keeps them in this browser.
self.SAHARA_DB = { url: "", anonKey: "" };
