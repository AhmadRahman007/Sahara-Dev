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
| G1 | Auth guard on every /dashboard page; redirect to /auth/login?next= | dashboard/layout.tsx | same file | Supabase auth | todo | |
| G2 | Account switch in another tab reloads /dashboard; sign-out elsewhere → login | dashboard/layout.tsx | same | Supabase onAuthStateChange | todo | |
| G3 | Navigation to Home, Sahara, Nisaab, Vakil, Amanat, My assets, History; current page marked | dashboard/layout.tsx | sidebar + mobile bottom bar | – | todo | |
| G4 | User name links to /dashboard/profile; Sign out | dashboard/layout.tsx | sidebar Account group | Supabase | todo | |
| G5 | Content keyed by user id (no data survives an account switch) | dashboard/layout.tsx | same | – | todo | |
| G6 | `/dashboard/intake*` keeps its own header (no shell) | dashboard/layout.tsx | same | – | todo | |
| G7 | Reduced-motion support, focus-visible ring, sticky table heads, scroll-padding under sticky header | app/global.css | app/global.css | – | todo | |
| G8 | Notice toast component | components/Notice.tsx | components/ui | – | todo | |

### Landing, auth, privacy
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| L1 | Intro animation once per browser (`sahara_intro_seen`) | app/page.tsx | same | localStorage | todo | |
| L2 | Hero, Log in / Sign up, assistant links, services list, privacy link | app/page.tsx | same | – | todo | |
| A1 | Login with email + password, `next` redirect, errors, forgot link | auth/login | same | Supabase | todo | ✱ |
| A2 | Signup: email, password + confirm + rules, names, phone, filer type (salaried), CNIC name/number/photo, Verify CNIC (local OCR), block on mismatch | auth/signup | same | Supabase, lib/cnicCheck | todo | ✱ |
| A3 | Privacy consent modal before account creation | auth/signup/PrivacyConsentModal | same | – | todo | |
| A4 | "Check your inbox" state + resend + use another email | auth/signup | same | Supabase | todo | ✱ |
| A5 | Forgot password (send link) | auth/forgot | same | Supabase | todo | ✱ |
| A6 | Reset password (from link) | auth/reset | same | Supabase | todo | ✱ |
| A7 | Auth callback (token from URL) | auth/callback | same | lib/authFromUrl | todo | ✱ |
| A8 | Privacy policy page | app/privacy | same | lib/privacyPolicy | todo | |

### Dashboard home
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| D1 | Greeting by time of day + first name | dashboard/page.tsx | same | Supabase profiles | todo | |
| D2 | Four assistants with role, task and link | dashboard/page.tsx | same | – | todo | |
| D3 | Filings table (tax year, result, approved, IRIS plan) + empty state + links | dashboard/page.tsx | same | lib/sahara/filings (Supabase) | todo | ✱ |
| D4 | Profile details (email, phone, CNIC name/number, filer type, member since) | dashboard/page.tsx | same | Supabase | todo | |
| D5 | Skeleton while loading; "Profile not found" + back to login; profile fallback from metadata | dashboard/page.tsx | same | Supabase | todo | |

### Sahara (filing)
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| S1 | Stage steps: Questions / Board / Confirm / Your return | chat/page.tsx | same (outline rail) | – | todo | |
| S2 | Yes/No question with "why we ask", link to Vakil | chat/page.tsx | same | lib/sahara/filing | todo | |
| S3 | Answered list with Change; "from My assets / from Nisaab" marks; auto-answer known questions | chat/page.tsx | same | lib/sahara/savedAssets, nisaabHandover | todo | |
| S4 | Stop reason card (links to Nisaab, Vakil) | chat/page.tsx | same | lib/sahara/filing | todo | |
| S5 | Saved per account in localStorage; Start over (confirm) | chat/page.tsx | same | localStorage | todo | |
| S6 | Reader wake-up status (waking / ready / off / error) | chat/page.tsx | same | /api/reader → Modal | todo | ✱ |
| S7 | Board: section rail with progress/flags, panel with docs list, fields, lists (add/remove), toggles, Back/Next, meter, Check my board | board/Board.tsx | same | services/sahara_return /run | todo | ✱ |
| S8 | Field types: amount (with document source), text, date, select, choice chips, issues | board/Field.tsx | same | – | todo | |
| S9 | Document upload + read + "is this yours?" owner check | board/DocUpload.tsx | same | /api/reader, lib/docOwner | todo | ✱ |
| S10 | Actions: use Nisaab statement / link to Nisaab, bank statement → account, telecom certificates sum, bank tax certificate, add vehicles/property to wealth | board/Board.tsx | same | – | todo | ✱ |
| S11 | Fill from My assets (auto + "Fill them in again"), Nisaab auto-fill notices | chat/page.tsx | same | Supabase saved assets | todo | ✱ |
| S12 | Issues count banner, handoff card | chat/page.tsx | same | sahara_return | todo | ✱ |
| S13 | Confirm summary + warnings, "work out my tax", back | chat/page.tsx | same | sahara_return | todo | ✱ |
| S14 | Return: result (refund / due / nothing), totals, sections with IRIS location and lines, how tax was worked out, wealth reconciliation, enter yourself, checks | chat/page.tsx | same | sahara_return | todo | ✱ |
| S15 | IRIS details form (saved per account, IBAN check, optional marks) | chat/page.tsx | same | lib/sahara/iban, localStorage | todo | |
| S16 | Approve and save for extension; download plan JSON; saved/error status | chat/page.tsx | same | Supabase filings | todo | ✱ |
| S17 | Busy status and error line | chat/page.tsx | same | – | todo | |

### Nisaab (wealth)
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| N1 | Tax year select (locked once statements added) | wealth/page.tsx | same | – | todo | |
| N2 | Statements: drop zone, PDF (alias, opening/closing), CSV column mapping (date format, order), list + remove | wealth/page.tsx | same | lib/statementPdf, services/nisaab | todo | ✱ |
| N3 | Owned/owed from My assets: taxpayer, closing date, statement name, opening/closing tables | wealth/page.tsx | same | Supabase saved assets | todo | ✱ |
| N4 | Balance my wealth statement; reconciliation result + gap | wealth/page.tsx | same | services/nisaab :8003 | todo | ✱ |
| N5 | Hints with one-tap fixes (debt→asset, same asset, cash spent, show question) | wealth/page.tsx | same | lib/nisaabHints | todo | ✱ |
| N6 | Send to Sahara + sent state | wealth/page.tsx | same | lib/sahara/nisaabHandover | todo | ✱ |
| N7 | Answered for you; own-account transfer pairing toggle | wealth/page.tsx | same | lib/nisaabAuto | todo | ✱ |
| N8 | Bills and card spending heads, fuel | wealth/page.tsx | same | – | todo | ✱ |
| N9 | Questions for you: category choices, accept all guesses, own cash | wealth/page.tsx | same | services/nisaab AI | todo | ✱ |
| N10 | Things you sold (match asset / other cost) | wealth/page.tsx | same | – | todo | ✱ |
| N11 | Explanations, more things to check (cash spent), cash spending list (remove) | wealth/page.tsx | same | – | todo | ✱ |
| N12 | Before you file; show/hide all postings | wealth/page.tsx | same | – | todo | ✱ |

### Vakil
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| V1 | Tabs: Ask about the law / Plan my taxes | vakil/page.tsx | same | – | todo | |
| V2 | Chat history panel: new chat, open, delete with inline confirm | vakil/page.tsx | same | lib/vakil/chats (localStorage) | todo | |
| V3 | Example question chips; ask form with tax-year select | vakil/page.tsx | same | /api/vakil/chat → KB + LLM | todo | ✱ |
| V4 | Answers in Markdown with law sections (tap a section to ask about it) | vakil/page.tsx | same | – | todo | ✱ |
| V5 | Voice input (EN/Urdu, confirm transcript, ask/use/retry/type) | components/VoiceButton | same | local Whisper | todo | ✱ |
| V6 | Read aloud answers (EN, Urdu, Roman Urdu) | components/SpeakButton | same | lib/voice/speak | todo | ✱ |
| V7 | Urdu / RTL handling (`dir=auto`) | vakil/page.tsx | same | lib/vakil/language | todo | |
| V8 | 5-year planner form: income kind, amounts, dates, raise %, has-flags, Zakat early months, bills list | vakil/page.tsx | same | services/planner :8002 | todo | ✱ |
| V9 | Plan result by year (expand), "What this plan does for you" explanation | vakil/page.tsx | same | /api/vakil/plan-explain | todo | ✱ |

### Amanat
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| M1 | Tabs (chat, plan, rates, sources) | amanat/page.tsx | same | – | todo | |
| M2 | Chat with history panel (new/open/delete confirm), example chips | amanat/page.tsx | same | lib/amanat, services/amanat :8005 | todo | ✱ |
| M3 | Savings plan form (age, income, goal, horizon, risk, flags) + result + "Explain in chat" | amanat/page.tsx | same | services/amanat | todo | ✱ |
| M4 | Rates table with filters (type, text, Shariah) | amanat/page.tsx | same | services/amanat | todo | ✱ |
| M5 | Sources: check all now, MUFAP import, bank PDF import | amanat/page.tsx | same | services/amanat | todo | ✱ |

### My assets, history, profile
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| R1 | Assets grouped; add (own / owe kinds), change, IRIS detail fields | assets/page.tsx | same | lib/sahara/savedAssets (Supabase) | todo | ✱ |
| R2 | Mark sold (date, price, details) / undo sale; remove with confirm | assets/page.tsx | same | Supabase | todo | ✱ |
| R3 | My bills: add / change / remove | assets/MyBills.tsx | same | Supabase | todo | ✱ |
| R4 | History list: see the return (expand), mark submitted / not, delete with confirm + policy error | history/page.tsx | same | lib/sahara/filings | todo | ✱ |
| R5 | Profile edit: names, phone, email (confirm link), filer type, read-only CNIC, save/cancel, validation | profile/page.tsx | same | Supabase | todo | ✱ |

### Internal test pages
| # | Feature | Old location | New location | Backend / API | Status | Verified |
|---|---|---|---|---|---|---|
| T1 | Voice tests: answers, questions, read-aloud, model picker | dashboard/voice-test/* | same (shell only) | lib/voice | todo | |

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
