-- SAHARA: saved assets ("My assets"): what the user owns and owes, entered once.
--
-- Sahara's filing board and Nisaab read these rows, so a car or a plot is not typed again every year. When
-- something is sold the row is marked sold (sold_on, sale_price), not deleted: that year's return needs the sale.
-- Run once in the Supabase SQL editor (or `supabase db push`). Safe to run again.

create table if not exists public.saved_assets (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  kind         text not null check (kind in ('property', 'motor_vehicle', 'cash', 'investment', 'precious_possession',
                 'household_effects', 'personal_items', 'equipment', 'animal', 'in_others_name', 'other',
                 'loan', 'mortgage', 'payable', 'advance_received')),
  name         text not null check (length(trim(name)) between 1 and 120),
  cost         numeric(16, 2) check (cost >= 0),                -- what was paid (things kept at cost)
  acquired_on  date,
  sold_on      date,
  sale_price   numeric(16, 2) check (sale_price >= 0),
  balances     jsonb not null default '{}'::jsonb,              -- {"2025": 120000, "2026": 95000}: value on 30 June
  details      jsonb not null default '{}'::jsonb,              -- registration no., make, area, city...
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  check (sold_on is null or acquired_on is null or sold_on >= acquired_on),
  check ((sold_on is null) = (sale_price is null))
);

create unique index if not exists saved_assets_name on public.saved_assets (user_id, kind, lower(trim(name)));

alter table public.saved_assets enable row level security;

-- Each user sees and changes only their own assets.
drop policy if exists "saved_assets: read own"   on public.saved_assets;
drop policy if exists "saved_assets: insert own" on public.saved_assets;
drop policy if exists "saved_assets: update own" on public.saved_assets;
drop policy if exists "saved_assets: delete own" on public.saved_assets;
create policy "saved_assets: read own"   on public.saved_assets for select using (user_id = auth.uid());
create policy "saved_assets: insert own" on public.saved_assets for insert with check (user_id = auth.uid());
create policy "saved_assets: update own" on public.saved_assets for update using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy "saved_assets: delete own" on public.saved_assets for delete using (user_id = auth.uid());

create or replace function public.saved_assets_touch() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

drop trigger if exists saved_assets_touch on public.saved_assets;
create trigger saved_assets_touch before update on public.saved_assets
  for each row execute function public.saved_assets_touch();
