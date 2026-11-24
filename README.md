# SAHARA — AI Tax Assistant for Pakistan (rebuild)

This branch (`Ahmed-Rehman-Rebuild`) rebuilds SAHARA piece by piece. It starts with accounts only:

- sign up (with CNIC photo check and privacy consent), email confirmation, log in, forgot / reset password
- the dashboard home with the three assistants: **Sahara** (filing), **Nisaab** (wealth statement), **Vakil** (tax law)
- profile page
- `lib/docOwner.ts`: every document uploaded later must belong to the signed-in account (CNIC, then name)

The three assistants are placeholders until they are rebuilt. Everything from before (backend, tax engine, DRAG,
training, IRIS extension) is on `Ahmed-Rehman-Prototype` and can be brought back one piece at a time:

```bash
git checkout Ahmed-Rehman-Prototype -- tax-Calculations      # for example
```

## Run

```bash
cd frontend
npm install
create .env.local with NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
npm run dev                  # http://localhost:3000
npm test                     # document-ownership tests
```
