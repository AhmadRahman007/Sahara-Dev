-- SAHARA: approved filings (one per user per tax year).
--
-- Flow: Nisaab hands the balanced wealth statement to Sahara in the browser
-- (no database). Sahara builds the IRIS draft; the user checks it and presses
-- Approve. Only then is a row written here. The IRIS extension logs in as the
-- same user and reads this row to fill the return.
--
-- No document files are stored: only the figures the user confirmed.
-- Run once in the Supabase SQL editor (or `supabase db push`).

create table if not exists public.filings (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  tax_year     int  not null check (tax_year between 2020 and 2100),
  status       text not null default 'approved' check (status in ('approved', 'filed')),
  draft        jsonb not null,   -- Sahara's approved draft (answers, confirmed figures, tax result)
  wealth       jsonb,            -- Nisaab's balanced wealth statement, as handed to Sahara
  iris_plan    jsonb,            -- sahara-iris-autofill plan the extension fills from
  approved_at  timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (user_id, tax_year)     -- approving again replaces that year's filing
);

alter table public.filings enable row level security;

-- Each user sees and changes only their own filings.
drop policy if exists "filings: read own"   on public.filings;
drop policy if exists "filings: insert own" on public.filings;
drop policy if exists "filings: update own" on public.filings;
drop policy if exists "filings: delete own" on public.filings;
create policy "filings: read own"   on public.filings for select using (user_id = auth.uid());
create policy "filings: insert own" on public.filings for insert with check (user_id = auth.uid());
create policy "filings: update own" on public.filings for update using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy "filings: delete own" on public.filings for delete using (user_id = auth.uid());

create or replace function public.filings_touch() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

drop trigger if exists filings_touch on public.filings;
create trigger filings_touch before update on public.filings
  for each row execute function public.filings_touch();
