-- My bills (20 Dec 2026): a utility connection (electricity, gas, water, phone/internet) with the reference or consumer
-- number printed on the bill, so Nisaab knows which "1LINK BILL PMT <number>" on a bank statement is which bill.
-- Kept in saved_assets as kind 'utility' (details: bill_type, reference). Not an asset: the app leaves it out of
-- the wealth statement. Run once in the Supabase SQL editor; running it again is safe.
do $$
declare c record;
begin
  -- remove the old list of kinds, whatever the database named it
  for c in select conname from pg_constraint
           where conrelid = 'public.saved_assets'::regclass and contype = 'c' and pg_get_constraintdef(oid) ilike '%kind%'
  loop
    execute format('alter table public.saved_assets drop constraint %I', c.conname);
  end loop;
end $$;
alter table public.saved_assets add constraint saved_assets_kind_check check (kind in (
  'property', 'motor_vehicle', 'cash', 'investment', 'precious_possession', 'household_effects', 'personal_items',
  'equipment', 'animal', 'in_others_name', 'other', 'loan', 'mortgage', 'payable', 'advance_received', 'utility'));
