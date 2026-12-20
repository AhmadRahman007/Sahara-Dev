-- My bills (20 Dec 2026): a utility connection (electricity, gas, water, phone/internet) with the reference or consumer
-- number printed on the bill, so Nisaab knows which "1LINK BILL PMT <number>" on a bank statement is which bill.
-- Kept in saved_assets as kind 'utility' (details: bill_type, reference). Not an asset: the app leaves it out of
-- the wealth statement. Run once in the Supabase SQL editor; running it again is safe.
alter table public.saved_assets drop constraint if exists saved_assets_kind_check;
alter table public.saved_assets add constraint saved_assets_kind_check check (kind in (
  'property', 'motor_vehicle', 'cash', 'investment', 'precious_possession', 'household_effects', 'personal_items',
  'equipment', 'animal', 'in_others_name', 'other', 'loan', 'mortgage', 'payable', 'advance_received', 'utility'));
