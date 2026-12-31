# SAHARA frontend redesign (branch `Frontend_Redesign`)

Created from `External_Evaluation` @ b617035. Only `frontend/` changes. Backend, services, DRAG, extension and API contracts are untouched.

## 1. Baseline (before any redesign change)

| Check | Result |
|---|---|
| `npm ci` | OK (one deprecation warning for eslint 9) |
| `npm test` (node --test, 15 files) | 126 pass, 0 fail |
| `npx tsc --noEmit` | 0 errors |
| `npm run lint` | 1 error, 7 warnings (pre-existing): `app/page.tsx:57` setState in effect (error); `<img>` instead of `next/image` in forgot, login, reset, signup, dashboard/layout, page (warnings); unused eslint-disable in `dashboard/chat/page.tsx:164` (warning) |
| `npm run build` | Fails in the Claude sandbox only: `next/font/google` cannot reach fonts.googleapis.com (network blocked). Not a code error. The redesign self-hosts its fonts from npm, so builds no longer need Google Fonts. |

## 1a. Architecture summary

- Next.js 16 (App Router, Turbopack), React 19, TypeScript, CSS Modules; Tailwind 4 installed but hardly used.
- All dashboard pages are client components. `app/dashboard/layout.tsx` is the auth guard (Supabase `getUser` + `onAuthStateChange`), keyed by user id.
- Data: Supabase (auth, `profiles`, `filings`, saved assets and bills); browser localStorage and IndexedDB (filing drafts per account, IRIS details, Vakil and Amanat chats, Nisaab handover); local Python services over HTTP (`NEXT_PUBLIC_RETURN_URL` :8004, `NEXT_PUBLIC_NISAAB_URL` :8003, planner :8002, `NEXT_PUBLIC_AMANAT_URL` :8005); Next API routes `/api/reader` (Modal document reader), `/api/vakil/chat` (KB + LLM), `/api/vakil/plan-explain`.
- In-browser processing: pdf.js, Tesseract.js (CNIC check), Whisper / ONNX voice models, TTS.
- Dependencies today: next, react, react-dom, @supabase/supabase-js, pdfjs-dist, tesseract.js, @tesseract.js-data/eng, @huggingface/transformers, onnxruntime-web, server-only. Planned additions (approved list only): `lucide-react`, `motion`, plus `geist` (Geist and Geist Mono font files from npm, so builds don't need Google Fonts; to be confirmed with Ahmed as it is outside the two-package list).

## 1b. Known constraints

- The Claude sandbox cannot reach Supabase, the Python services, `sahara.db` or Modal, and blocks fonts.googleapis.com. Real-service verification needs Ahmed's machine (`start-all.ps1`).
- Mobbin requires a paid Mobbin plan; it returned no results. Design references came from Subframe's curated inspiration (Griffin as the main reference).
- Subframe cannot load Geist Mono (its upload host is blocked from the sandbox), so its designs show IBM Plex Mono in its place. The code uses Geist Mono.
- Nisaab has no chat on `External_Evaluation` (the brief mentions one); there is nothing to migrate, and none is added.

## 1c. Verification strategy

Each migrated page: build, lint, type-check and the 126 unit tests; screenshots at 375, 768, 1280 and 1440 of every route, using development-only sample data behind a flag that cannot ship; keyboard and reduced-motion pass. Every checklist row says how it was verified: automated test, real service, sample data, or not yet. Ahmed's manual run covers the 25 journeys listed in the brief.

## 2. Feature inventory and migration checklist

Status: `todo` → `migrated` (new UI built on the same logic) → `verified` (checked rendered; ✱ = needs Ahmed's end-to-end run with the real services).

### App shell and global
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| G1 | Auth guard on every /dashboard page; redirect to /auth/login?next= | dashboard/layout.tsx | same file | Supabase auth | migrated · logic unchanged; redirect not re-run here (needs real sign-out) | |
| G2 | Account switch in another tab reloads /dashboard; sign-out elsewhere → login | dashboard/layout.tsx | same | Supabase onAuthStateChange | migrated · logic unchanged (code carried over verbatim) | |
| G3 | Navigation to Home, Sahara, Nisaab, Vakil, Amanat, My assets, History; current page marked | dashboard/layout.tsx | sidebar + mobile bottom bar | – | migrated · screenshot-checked 375/768/1280/1440 | |
| G4 | User name links to /dashboard/profile; Sign out | dashboard/layout.tsx | sidebar Account group | Supabase | migrated · screenshot-checked | |
| G5 | Content keyed by user id (no data survives an account switch) | dashboard/layout.tsx | same | – | migrated · logic unchanged | |
| G6 | `/dashboard/intake*` keeps its own header (no shell) | dashboard/layout.tsx | same | – | migrated · logic unchanged | |
| G7 | Reduced-motion support, focus-visible ring, sticky table heads, scroll-padding under sticky header | app/global.css | app/global.css | – | migrated · reduced-motion block + focus ring in global.css | |
| G8 | Notice toast component | components/Notice.tsx | components/ui | – | migrated · useToast in components/ui (old Notice still used by unmigrated pages) | |

### Landing, auth, privacy
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| L1 | Intro animation once per browser (`sahara_intro_seen`) | app/page.tsx | same | localStorage | migrated · plays once, Skip works, not shown after reload; short under reduced motion | |
| L2 | Hero, Log in / Sign up, assistant links, services list, privacy link | app/page.tsx | same | – | migrated · hero with filing outline, four assistants (Amanat added), services; 375/768/1440 | |
| A1 | Login with email + password, `next` redirect, errors, forgot link | auth/login | same | Supabase | migrated · rendered signed out; sign-in not run (needs Supabase) | ✱ |
| A2 | Signup: email, password + confirm + rules, names, phone, filer type (salaried), CNIC name/number/photo, Verify CNIC (local OCR), block on mismatch | auth/signup | same | Supabase, lib/cnicCheck | migrated · rendered; live password rules and mismatch message seen; CNIC OCR not run | ✱ |
| A3 | Privacy consent modal before account creation | auth/signup/PrivacyConsentModal | same | – | migrated · now a real dialog (role, Esc, focus trap, focus return) + reading-progress line; NOT exercised here (needs a CNIC match first) | |
| A4 | "Check your inbox" state + resend + use another email | auth/signup | same | Supabase | migrated · not exercised | ✱ |
| A5 | Forgot password (send link) | auth/forgot | same | Supabase | migrated · rendered | ✱ |
| A6 | Reset password (from link) | auth/reset | same | Supabase | migrated · rendered | ✱ |
| A7 | Auth callback (token from URL) | auth/callback | same | lib/authFromUrl | migrated · rendered (no token → error state) | ✱ |
| A8 | Privacy policy page | app/privacy | same | lib/privacyPolicy | migrated · rendered | |

### Dashboard home
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| D1 | Greeting by time of day + first name | dashboard/page.tsx | same | Supabase profiles | migrated · sample data | |
| D2 | Four assistants with role, task and link | dashboard/page.tsx | same | – | migrated · screenshot-checked | |
| D3 | Filings table (tax year, result, approved, IRIS plan) + empty state + links | dashboard/page.tsx | same | lib/sahara/filings (Supabase) | migrated · sample data (mocked Supabase rows) + empty state | ✱ |
| D4 | Profile details (email, phone, CNIC name/number, filer type, member since) | dashboard/page.tsx | same | Supabase | migrated · sample data | |
| D5 | Skeleton while loading; "Profile not found" + back to login; profile fallback from metadata | dashboard/page.tsx | same | Supabase | migrated · skeleton seen; not-found path not exercised | |

### Sahara (filing)
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| S1 | Stage steps: Questions / Board / Confirm / Your return | chat/page.tsx | same (outline rail) | – | migrated · sample-data run | |
| S2 | Yes/No question with "why we ask", link to Vakil | chat/page.tsx | same | lib/sahara/filing | migrated · sample-data run (15 questions answered) | |
| S3 | Answered list with Change; "from My assets / from Nisaab" marks; auto-answer known questions | chat/page.tsx | same | lib/sahara/savedAssets, nisaabHandover | migrated · answered list seen; auto-answer not exercised (no saved assets) | |
| S4 | Stop reason card (links to Nisaab, Vakil) | chat/page.tsx | same | lib/sahara/filing | migrated · not exercised | |
| S5 | Saved per account in localStorage; Start over (confirm) | chat/page.tsx | same | localStorage | migrated · Start over dialog tested (Esc keeps, confirm resets) | |
| S6 | Reader wake-up status (waking / ready / off / error) | chat/page.tsx | same | /api/reader → Modal | migrated · "off" state seen (reader not configured here) | ✱ |
| S7 | Board: section rail with progress/flags, panel with docs list, fields, lists (add/remove), toggles, Back/Next, meter, Check my board | board/Board.tsx | same | services/sahara_return /run | migrated · sample-data run (rail, Next, issues, Check) | ✱ |
| S8 | Field types: amount (with document source), text, date, select, choice chips, issues | board/Field.tsx | same | – | migrated · amount/text/choice seen | |
| S9 | Document upload + read + "is this yours?" owner check | board/DocUpload.tsx | same | /api/reader, lib/docOwner | migrated · button + busy state; real read not run | ✱ |
| S10 | Actions: use Nisaab statement / link to Nisaab, bank statement → account, telecom certificates sum, bank tax certificate, add vehicles/property to wealth | board/Board.tsx | same | – | migrated · markup only, not exercised | ✱ |
| S11 | Fill from My assets (auto + "Fill them in again"), Nisaab auto-fill notices | chat/page.tsx | same | Supabase saved assets | migrated · not exercised | ✱ |
| S12 | Issues count banner, handoff card | chat/page.tsx | same | sahara_return | migrated · issue banner seen with mocked /run | ✱ |
| S13 | Confirm summary + warnings, "work out my tax", back | chat/page.tsx | same | sahara_return | migrated · mocked /run | ✱ |
| S14 | Return: result (refund / due / nothing), totals, sections with IRIS location and lines, how tax was worked out, wealth reconciliation, enter yourself, checks | chat/page.tsx | same | sahara_return | migrated · mocked /run (sample figures) | ✱ |
| S15 | IRIS details form (saved per account, IBAN check, optional marks) | chat/page.tsx | same | lib/sahara/iban, localStorage | migrated · fields seen | |
| S16 | Approve and save for extension; download plan JSON; saved/error status | chat/page.tsx | same | Supabase filings | migrated · approve with mocked Supabase; seal shown | ✱ |
| S17 | Busy status and error line | chat/page.tsx | same | – | migrated · error callout; busy on buttons | |

### Nisaab (wealth)
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| N1 | Tax year select (locked once statements added) | wealth/page.tsx | same | – | migrated · locked state seen | |
| N2 | Statements: drop zone, PDF (alias, opening/closing), CSV column mapping (date format, order), list + remove | wealth/page.tsx | same | lib/statementPdf, services/nisaab | migrated · CSV path run with mocked /import-csv; PDF path not run | ✱ |
| N3 | Owned/owed from My assets: taxpayer, closing date, statement name, opening/closing tables | wealth/page.tsx | same | Supabase saved assets | migrated · empty My assets warning seen | ✱ |
| N4 | Balance my wealth statement; reconciliation result + gap | wealth/page.tsx | same | services/nisaab :8003 | migrated · mocked /analyse; gap counts to its value, Balanced state | ✱ |
| N5 | Hints with one-tap fixes (debt→asset, same asset, cash spent, show question) | wealth/page.tsx | same | lib/nisaabHints | migrated · markup restyled; not exercised | ✱ |
| N6 | Send to Sahara + sent state | wealth/page.tsx | same | lib/sahara/nisaabHandover | migrated · not exercised (needs a fully answered run) | ✱ |
| N7 | Answered for you; own-account transfer pairing toggle | wealth/page.tsx | same | lib/nisaabAuto | migrated · "Answered for you" seen | ✱ |
| N8 | Bills and card spending heads, fuel | wealth/page.tsx | same | – | migrated · not exercised | ✱ |
| N9 | Questions for you: category choices, accept all guesses, own cash | wealth/page.tsx | same | services/nisaab AI | migrated · question with suggested answer + accept all seen | ✱ |
| N10 | Things you sold (match asset / other cost) | wealth/page.tsx | same | – | migrated · not exercised | ✱ |
| N11 | Explanations, more things to check (cash spent), cash spending list (remove) | wealth/page.tsx | same | – | migrated · not exercised | ✱ |
| N12 | Before you file; show/hide all postings | wealth/page.tsx | same | – | migrated · seen | ✱ |

### Vakil
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| V1 | Tabs: Ask about the law / Plan my taxes | vakil/page.tsx | same | – | migrated · gliding segmented tabs; sample-data run | |
| V2 | Chat history panel: new chat, open, delete with inline confirm | vakil/page.tsx | same | lib/vakil/chats (localStorage) | migrated · ⋯ menu → delete dialog (was inline confirm); tested: chat removed | |
| V3 | Example question chips; ask form with tax-year select | vakil/page.tsx | same | /api/vakil/chat → KB + LLM | migrated · mocked /api/vakil/chat | ✱ |
| V4 | Answers in Markdown with law sections (tap a section to ask about it) | vakil/page.tsx | same | – | migrated · mocked answer, sources and related chips | ✱ |
| V5 | Voice input (EN/Urdu, confirm transcript, ask/use/retry/type) | components/VoiceButton | same | local Whisper | migrated · restyled only; recording not run here | ✱ |
| V6 | Read aloud answers (EN, Urdu, Roman Urdu) | components/SpeakButton | same | lib/voice/speak | migrated · restyled only; speech not run here | ✱ |
| V7 | Urdu / RTL handling (`dir=auto`) | vakil/page.tsx | same | lib/vakil/language | migrated · dir=auto kept | |
| V8 | 5-year planner form: income kind, amounts, dates, raise %, has-flags, Zakat early months, bills list | vakil/page.tsx | same | services/planner :8002 | migrated · switches reveal fields; mocked /plan | ✱ |
| V9 | Plan result by year (expand), "What this plan does for you" explanation | vakil/page.tsx | same | /api/vakil/plan-explain | migrated · mocked /plan and /plan-explain | ✱ |

### Amanat
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| M1 | Tabs (chat, plan, rates, sources) | amanat/page.tsx | same | – | migrated · gliding tabs; chat stays mounted (hidden) as before | |
| M2 | Chat with history panel (new/open/delete confirm), example chips | amanat/page.tsx | same | lib/amanat, services/amanat :8005 | migrated · ⋯ menu → delete dialog; mocked /api/chat, chat deleted | ✱ |
| M3 | Savings plan form (age, income, goal, horizon, risk, flags) + result + "Explain in chat" | amanat/page.tsx | same | services/amanat | migrated · switches for flags; mocked /api/plan; figures count up | ✱ |
| M4 | Rates table with filters (type, text, Shariah) | amanat/page.tsx | same | services/amanat | migrated · mocked /api/options and /api/benchmarks | ✱ |
| M5 | Sources: check all now, MUFAP import, bank PDF import | amanat/page.tsx | same | services/amanat | migrated · Data tab rendered with mocked /api/status; buttons not pressed | ✱ |

### My assets, history, profile
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| R1 | Assets grouped; add (own / owe kinds), change, IRIS detail fields | assets/page.tsx | same | lib/sahara/savedAssets (Supabase) | migrated · sample rows (mocked saved_assets); grouped ledger | ✱ |
| R2 | Mark sold (date, price, details) / undo sale; remove with confirm | assets/page.tsx | same | Supabase | migrated · "I sold it" form opens; Remove now asks in the dialog (Esc keeps); sale save not run | ✱ |
| R3 | My bills: add / change / remove | assets/MyBills.tsx | same | Supabase | migrated · section + #bills anchor; add/change not run | ✱ |
| R4 | History list: see the return (expand), mark submitted / not, delete with confirm + policy error | history/page.tsx | same | lib/sahara/filings | migrated · sample filing; delete asks in the dialog; see/mark not run | ✱ |
| R5 | Profile edit: names, phone, email (confirm link), filer type, read-only CNIC, save/cancel, validation | profile/page.tsx | same | Supabase | migrated · sample profile; save not run | ✱ |

### Internal test pages
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| T1 | Voice tests: answers, questions, read-aloud, model picker | dashboard/voice-test/* | same (shell only) | lib/voice | migrated · shell only (new tokens); tables scroll inside their cards on phones | |

### Untouched
API routes `app/api/reader`, `app/api/vakil/chat`, `app/api/vakil/plan-explain`; all of `lib/`; `board/spec.ts`, `board/draft.ts`, `board/readDoc.ts`; tests.


## 3. Progress log

### Phase 3 — design system (done)
- Fonts vendored under `app/fonts/` (OFL, licences beside them) and loaded with `next/font/local`, so the build no longer needs Google Fonts.
- `app/global.css`: new tokens (palette, semantic colours, type scale, 4-pt spacing, radius, shadow, z-index, motion); legacy variable names mapped onto the new palette so unmigrated pages keep working.
- `components/ui/`: Button (+busy state), Field, Callout/Tag, Tabs (gliding), Switch, Menu (origin-aware), useConfirm dialog (origin-aware, focus trap), useToast, Skeleton/Handoff, Monogram, ProgressSteps, EmptyState, Amount, CountUp, Guilloche.
- Dependency added: `lucide-react`. `motion` not added: CSS and the Web Animations API cover everything so far.

### Phase 4 — shell (done)
- `app/dashboard/layout.tsx` rebuilt: grouped sidebar with sliding highlight (desktop), top bar + bottom bar + draggable More sheet (phone). Auth guard, account-switch reload, intake bypass, account key and sign-out are carried over unchanged.
- Checks: `tsc` 0 errors; lint 1 error / 6 warnings (baseline 1 / 7 — the shell's `<img>` warning is gone); tests 126/126; build passes (with placeholder Supabase env, which the sandbox lacks).
- Screenshots at 375/768/1280/1440 with a test-browser-only Supabase mock: no horizontal scroll, no console errors.

### Phase 5 — pages
- **Home** (`dashboard/page.tsx`, new `home.module.css`, old `dashboard.module.css` deleted): this year's return in a ledger-green panel with the rosette and a count-up figure, assistants with monograms, filings ledger (stacks on phones), profile details. Logic unchanged.
- **Sahara** (`chat/page.tsx`, `sahara.module.css`, `board/Board.tsx`, `board/Field.tsx`, `board/DocUpload.tsx`, `board/board.module.css`): new layout and motion only. Changes beyond markup: the Start-over `window.confirm` became the in-app dialog (same words, same effect); the rail has a sliding highlight; the jump to the top of a section now clears the phone's sticky bar (scroll-margin). spec.ts, draft.ts, readDoc.ts untouched.
- Verified in the test browser with mocked Supabase and a mocked return service (`localhost:8004/run`, sample figures): all four stages, the issue banner, confirm, the return, approve. 375 and 1440: no horizontal scroll, no console errors.
- **Vakil** (`vakil/page.tsx`, `vakil.module.css`, `components/VoiceButton.module.css`, `components/SpeakButton.module.css`): history panel with a ⋯ menu per chat; delete now asks in the shared dialog instead of the inline Keep/Delete row (same effect). Thread with Vakil's monogram, sticky composer, collapsible law sources. Planner form with switches that reveal their fields; the plan result as a ledger-green panel, timeline and yearly ledger. Fetches, storage and the planner body are unchanged. Amanat temporarily imports `legacy-sahara.module.css` (the old Sahara styles) until it is migrated.
- Verified with mocked `/api/vakil/chat`, `/api/vakil/plan-explain` and `localhost:8002/plan` at 375 and 1440: no horizontal scroll, no console errors.
- **Nisaab** (`wealth/page.tsx`, `wealth.module.css`): new header, service status dot, drop zone, and the unexplained difference shown large with a count-up and a worded state (Balanced / Balanced for now / Action required). Everything else is the same markup with a rewritten stylesheet (same class names), so all handlers and the 971 lines of logic are untouched. Verified with a mocked Nisaab service (`/health`, `/import-csv`, `/analyse`) and a sample CSV at 375 and 1440.
- **Amanat** (`amanat/page.tsx`, `amanat.module.css`): one stylesheet for the page (the old code read three: Sahara's, Vakil's and its own; the identifiers `s`, `v`, `a` now point at the one file, so no logic line changed). Chat history uses the ⋯ menu and dialog like Vakil. Plan result in a ledger-green panel with counting figures; buckets as cards; rates with benchmark row and sticky table head. `legacy-sahara.module.css` is deleted. Verified with a mocked Amanat service at 375 and 1440.
- **My assets, My bills, Filing history** (`assets/page.tsx`, `assets/MyBills.tsx`, `history/page.tsx`, `assets/assets.module.css`): page headers, the shared stylesheet rewritten (same class names), and the three `window.confirm` prompts replaced by the in-app dialog with the same words. My bills has an `id="bills"` anchor so the sidebar's "My bills" link lands on it (it scrolls there once the bills have loaded). Verified with mocked Supabase rows at 375 and 1440.
- **Profile** (`profile/page.tsx`, `profile.module.css`) and the filer-type picker (`components/FilerTypeSelect.tsx` + new `.module.css`, replacing hard-coded old colours): checkbox cards with a worded error. Save button shows progress. Verified with sample profile data.
- **Landmarks:** pages used to render their own `<main>` inside the shell's `<main>`; the shell keeps `<main id="main">` and pages now use a plain container.
- **Auth and privacy** (`app/auth/*`, new `app/auth/AuthAside.tsx`, `auth.module.css`, `signup/PrivacyConsentModal.*`, `app/privacy/*`, `components/Notice.module.css`): one ledger-green side panel with the rosette for login, signup, forgot and reset; forms restyled with the same class names; floating notice restyled. The consent modal gained dialog semantics, Escape, a focus trap and a reading-progress line; the scroll-to-the-end rule that enables Agree is unchanged. Login's side note said "Documents are read on your device"; the reader receives the file (readDoc.ts), so it now says "Documents are read once by SAHARA's own reader and never stored."
- **Copy conflict for Ahmed:** `lib/privacyPolicy.ts` (section 2) says the file never leaves the device and only extracted text goes to the reader, but `readDoc.ts` says the file is sent for one reading. The policy text is in a protected file, so it was not changed.
- **Landing** (`app/page.tsx`, `app/home.module.css`): the scales intro redrawn in ledger green over the rosette, with a Skip button; it still plays once per browser (`sahara_intro_seen`). The seen check moved to `useSyncExternalStore`, which clears the baseline lint error (setState in an effect). Hero with the four filing steps, all four assistants with Urdu names, services ledger, magnetic Sign up / Start buttons (mouse only). Copy: "your documents stay on your device" / "processed on your device" removed (the reader receives the file); Amanat added to the assistants.
- **Voice tests** (`dashboard/voice-test/*`): shell only, as asked: the stylesheet moved to the new tokens and wide tables scroll inside their cards on phones. Markup unchanged.
- Lint is now clean (0 errors, 0 warnings): the baseline error went with the landing rewrite, the `<img>` warnings with the new brand marks, and one unused `eslint-disable` comment was removed in Sahara's page.

### Metadata and SEO
- `app/dashboard/layout.tsx` is now a small server layout (title "Dashboard", `noindex, nofollow, nocache`) around the client shell, which moved unchanged to `app/dashboard/Shell.tsx`. `app/auth/layout.tsx` does the same for the sign-in pages; `app/privacy/layout.tsx` gives the policy its title.
- `app/robots.ts`: allows `/` and `/privacy`, disallows `/dashboard`, `/auth`, `/api`.
- Branded social image `public/og-image.png` (1200×630, rendered from the vendored fonts). No domain is assumed: set `NEXT_PUBLIC_SITE_URL` when deployed so social cards get absolute links (until then Next falls back to localhost and prints one build warning). No personal data in any metadata.

### Phase 6 — refinement
- Busy buttons keep their width (both labels share one grid cell), so "Ask" → "Asking…" no longer overflows.
- Stand-alone links raised to 44px targets; contrast of every text/background pair in use checked: all ≥ 4.5:1 (lowest 4.82:1, faint labels on the page background).
- Overflow sweep, all 17 routes × 375/768/1280/1440 with reduced motion on: no sideways scroll, no clipped no-wrap labels, no page errors.

## 4. Verification results (31 Dec 2026)

| Check | Baseline (External_Evaluation) | Now |
|---|---|---|
| `npx tsc --noEmit` | 0 errors | 0 errors |
| `npm run lint` | 1 error, 7 warnings | 0 errors, 0 warnings |
| `npm test` | 126 pass / 0 fail | 126 pass / 0 fail |
| `npm run build` | failed in the sandbox (Google Fonts) | passes offline (vendored fonts); needs the usual Supabase env vars, as before |
| Files outside `frontend/` | – | none changed |
| Protected logic (`lib/`, `app/api/`, `spec.ts`, `draft.ts`, `readDoc.ts`) | – | byte-identical |

How things were verified, and how far:
- **Automated:** tsc, lint, unit tests, production build, an overflow and error sweep of every route at four widths, keyboard checks (sheet focus and Escape, dialog focus and Escape, focus ring), the signed-out guard redirect (`/dashboard/vakil` → `/auth/login?next=%2Fdashboard%2Fvakil`).
- **Sample data (mocked in the test browser only, nothing mocked in the app):** Supabase session, profiles, filings, saved assets; the return service `/run`; Nisaab `/health` `/import-csv` `/analyse`; Vakil `/api/vakil/chat` and `/plan-explain`; planner `/plan`; Amanat `/api/*`. Every figure in those screenshots is sample data.
- **Not verified here (needs your machine):** real sign-in, sign-up with CNIC OCR, the consent dialog (reached only after a CNIC match), email links (confirm, reset, callback), the Modal document reader, real uploads, the voice mic and read-aloud, the knowledge base and LLM, Nisaab PDF statements, Send to Sahara, approve-and-save into Supabase and loading it in the IRIS extension.

## 5. Manual checklist for Ahmed (run `start-all.ps1`, then open the frontend)

1. Landing: on a fresh browser the scales intro plays once; Skip works; reload does not replay it.
2. Sign up with a real email: password rules turn green as you type; mismatched confirm says "Passwords do not match".
3. Upload your CNIC photo, press Verify: "Matches the details you entered" or a worded mismatch.
4. Create account: the privacy dialog opens; Agree stays disabled until you scroll to the end; Escape closes it; Agree continues.
5. "Check your inbox" shows; Resend works; the email link lands you in the dashboard.
6. Log out, then log in; open `/dashboard/vakil` signed out first and check you come back to Vakil after logging in.
7. Forgot password → email → reset page → new password → dashboard.
8. Home: greeting with your name; this year's panel says "Not filed yet" (or your approved result counting up); filings ledger; profile details.
9. Sidebar highlight slides between pages; on a phone, the bottom bar indicator slides and More opens the sheet (drag it down to close).
10. Sahara: answer the questions; "Your answers" fills on the right; Change takes you back to that question.
11. Board: the reader status says waking, then ready; upload a salary certificate; figures appear with "From your salary certificate".
12. Board: add and remove a list item (an employer or a vehicle); Back / Next between sections land at the section's top on a phone.
13. Check my board with something missing: "Action required" banner and red fields; fill them; check again → Confirm.
14. Confirm → Work out my tax: the result panel counts to your refund or tax due; sections, workings and IRIS questions show.
15. IRIS questions: a bad IBAN shows its error; Approve and save → "Approved" seal and the saved message; Download the plan file works.
16. Start a new return: the dialog opens from the link; Keep my return keeps everything; confirming clears the year.
17. Nisaab: add a CSV and a PDF statement; balance; the difference counts down; answer a question; Balanced → Send to Sahara; the Sahara board fills the wealth section.
18. Vakil: ask by typing and by voice (English and Urdu); read-aloud plays; open the law sources; related chips ask again.
19. Vakil chats: New chat; open an old one; ⋯ → Delete chat → dialog → it disappears.
20. Vakil planner: switch on Zakat and a plot, fill them, Make my plan; the plan explanation appears; Show working opens each year.
21. Amanat: chat answers with tables; My plan → Explain this plan in chat; Today's rates filters; Data sources → Check all sources now.
22. My assets: add a vehicle, change it, mark it sold, undo the sale, remove one (dialog); the sidebar's "My bills" link scrolls to My bills; add a bill.
23. Filing history: see the return, mark it submitted and back, delete (dialog).
24. Profile: change your phone and save; change your email and see the confirmation notice; CNIC fields are read-only.
25. Turn on your OS's reduce-motion setting and repeat steps 1, 9 and 14: no movement, nothing missing; also try Urdu answers on a phone for overflow.

## 6. Known gaps and decisions for Ahmed
- `lib/privacyPolicy.ts` section 2 says the file never leaves the device, but `readDoc.ts` sends the file to the reader for one reading. Copy in the app now says "read once by SAHARA's own reader and never stored"; the policy itself is a protected file and still needs your decision.
- Nisaab has no chat on External_Evaluation, so none was added.
- `motion` was not added: CSS and the Web Animations API covered every animation in the brief. Only `lucide-react` was added.
- Set `NEXT_PUBLIC_SITE_URL` when deploying (social card links).
- The internal voice-test pages kept their markup (shell only, as asked); their small checkboxes are under the 24px target size.
- The Subframe project "SAHARA" uses IBM Plex Mono in place of Geist Mono (Subframe could not load the font here); the code uses Geist Mono.
