// FILE: frontend/lib/sahara/savedAssets.ts | MY ASSETS: WHAT THE USER OWNS AND OWES, ENTERED ONCE
// The user keeps this list on /dashboard/assets (Supabase table saved_assets). Filing reads it:
//   fillBoardFromSavedAssets   -> Sahara's board (vehicles, property and wealth statement sections)
//   savedAssetsForNisaab       -> Nisaab's "what you owned and owed" lists
//   answersFromSavedAssets     -> the yes / no questions the list already answers
// Two sorts of things: those kept at cost (a car, a plot, gold), and those with a balance on every 30 June (bank
// accounts, investments, loans). Plain functions plus the database calls: tested in tests/savedAssets.test.mjs.
import type { SupabaseClient } from '@supabase/supabase-js';

export type Obj = Record<string, unknown>;

export interface SavedAsset {
  id: string;
  /** IRIS head: property, motor_vehicle, cash... or a debt: loan, mortgage, payable, advance_received. */
  kind: string;
  name: string;
  cost: number | null;
  acquired_on: string | null;   // YYYY-MM-DD
  sold_on: string | null;
  sale_price: number | null;
  /** Value on 30 June of each year, by year: { "2025": 120000 }. Only for kinds with a balance. */
  balances: Record<string, number>;
  details: Record<string, string | number>;
  updated_at?: string;
}
export type NewAsset = Omit<SavedAsset, 'id' | 'updated_at'>;

export const ASSET_KINDS = [
  { value: 'motor_vehicle', label: 'Vehicle' },
  { value: 'property', label: 'Property' },
  { value: 'cash', label: 'Bank account or cash' },
  { value: 'investment', label: 'Investment (shares, funds, certificates, prize bonds, loans given)' },
  { value: 'precious_possession', label: 'Gold or jewellery' },
  { value: 'household_effects', label: 'Household effects' },
  { value: 'personal_items', label: 'Personal items' },
  { value: 'equipment', label: 'Equipment' },
  { value: 'animal', label: 'Animal' },
  { value: 'in_others_name', label: "Held in spouse's or children's name" },
  { value: 'other', label: 'Any other asset' },
];
export const DEBT_KINDS = [
  { value: 'loan', label: 'Loan' },
  { value: 'mortgage', label: 'Mortgage' },
  { value: 'payable', label: 'Credit card or other amount owed' },
  { value: 'advance_received', label: 'Advance received' },
];
export const kindLabel = (kind: string) => [...ASSET_KINDS, ...DEBT_KINDS].find((k) => k.value === kind)?.label ?? kind;
export const isDebt = (kind: string) => DEBT_KINDS.some((k) => k.value === kind);
/** Bank accounts, investments and debts change every year: they have a balance on 30 June, not one cost. */
export const hasBalance = (kind: string) => isDebt(kind) || kind === 'cash' || kind === 'investment';

// ─────────────────────────────── where an asset stands in a tax year ───────────────────────────────
export type YearState = 'owned' | 'bought' | 'sold' | 'before' | 'after';
export const yearStart = (y: number) => `${y - 1}-07-01`;
export const yearEnd = (y: number) => `${y}-06-30`;

/** The tax year a date falls in: 15 Nov 2026 -> 2027. */
export const taxYearOf = (iso: string) => Number(iso.slice(0, 4)) + (Number(iso.slice(5, 7)) >= 7 ? 1 : 0);

/**
 * owned / bought / sold during the tax year; "before" = gone before it started; "after" = got after it ended.
 * A car sold after 30 June was still owned that year, so it stays "owned" in that year's return.
 */
export function assetStateInYear(a: Pick<SavedAsset, 'acquired_on' | 'sold_on'>, y: number): YearState {
  if (a.sold_on && a.sold_on < yearStart(y)) return 'before';
  if (a.acquired_on && a.acquired_on > yearEnd(y)) return 'after';
  if (a.sold_on && a.sold_on <= yearEnd(y)) return 'sold';
  if (a.acquired_on && a.acquired_on >= yearStart(y)) return 'bought';
  return 'owned';
}

/** Value on 30 June before and at the end of the tax year, as the wealth statement wants it. */
export function assetValuesInYear(a: SavedAsset, y: number): { opening?: number; closing?: number } {
  if (hasBalance(a.kind)) return { opening: a.balances[String(y - 1)], closing: a.balances[String(y)] };
  const cost = a.cost ?? undefined;
  const state = assetStateInYear(a, y);
  const boughtInYear = !!a.acquired_on && a.acquired_on >= yearStart(y);
  return { opening: boughtInYear ? 0 : cost, closing: state === 'sold' ? 0 : cost };
}

/** Does it belong in this tax year's return? */
export function isInTaxYear(a: SavedAsset, y: number): boolean {
  if (hasBalance(a.kind)) return !(a.balances[String(y - 1)] === 0 && a.balances[String(y)] === 0);
  const s = assetStateInYear(a, y);
  return s !== 'before' && s !== 'after';
}

// ─────────────────────────────── checking what the user typed ───────────────────────────────
/** What is wrong with an asset before it is saved (empty = fine). `others`: the user's other saved assets. */
export function checkSavedAsset(a: NewAsset, others: SavedAsset[], today = new Date().toISOString().slice(0, 10)): string[] {
  const out: string[] = [];
  const name = a.name.trim();
  if (!name) out.push('Give it a name, for example "Honda City" or "Plot in G-13".');
  if (others.some((o) => o.kind === a.kind && o.name.trim().toLowerCase() === name.toLowerCase())) {
    out.push(`You already have "${name}" in this list. Use a different name.`);
  }
  if (!hasBalance(a.kind)) {
    if (a.cost === null) out.push('Enter what you paid for it.');
    if ((a.kind === 'property' || a.kind === 'motor_vehicle') && !a.acquired_on) out.push('Enter the date you bought it.');
    if (a.acquired_on && a.acquired_on > today) out.push('The date you bought it is in the future.');
  }
  if (a.kind === 'loan' || a.kind === 'mortgage') {
    const d = a.details;
    if (d.taken_on && !(Number(d.amount_taken) > 0)) out.push('Enter how much you borrowed.');
    if (Number(d.amount_taken) > 0 && !d.taken_on) out.push('Enter the date you took the loan.');
    if (typeof d.taken_on === 'string' && d.taken_on > today) out.push('The date you took the loan is in the future.');
  }
  if (a.sold_on || a.sale_price !== null) {
    if (!a.sold_on) out.push('Enter the date you sold it.');
    if (a.sale_price === null) out.push('Enter what you sold it for.');
    if (a.sold_on && a.sold_on > today) out.push('The date you sold it is in the future.');
    if (a.sold_on && a.acquired_on && a.sold_on < a.acquired_on) out.push('The date you sold it is before the date you bought it.');
  }
  return out;
}

// ─────────────────────────────── the questions this list answers ───────────────────────────────
/** Yes / no questions (lib/sahara/filing.ts) that the saved list already answers with "yes". */
export function answersFromSavedAssets(assets: SavedAsset[], y: number): Record<string, true> {
  const has = (...kinds: string[]) => assets.some((a) => kinds.includes(a.kind) && isInTaxYear(a, y));
  const out: Record<string, true> = {};
  if (has('motor_vehicle')) out['answers.vehicles'] = true;
  if (has('property')) out['answers.property'] = true;
  if (has('investment', 'precious_possession')) out['answers.other_assets'] = true;
  if (has('loan', 'mortgage')) out['answers.loans'] = true;
  return out;
}

// ─────────────────────────────── Sahara's board ───────────────────────────────
const dmy = (iso: string | null) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : undefined);
const low = (s: unknown) => String(s ?? '').trim().toLowerCase();
type ListName = 'vehicles' | 'properties' | 'wealth.assets' | 'wealth.liabilities' | 'loans.loans_taken';
interface BoardItem { list: ListName; key: string; values: Obj }

const itemKey = (list: ListName, it: Obj) => (list === 'vehicles' || list === 'properties' || list === 'loans.loans_taken'
  ? `${list}|${low(it.label)}` : `${list}|${it.head}|${low(it.description)}`);
const yesNo = (v: unknown): boolean | undefined => (v === 'yes' ? true : v === 'no' ? false : undefined);

function vehicleForBoard(a: SavedAsset, y: number): Obj {
  const state = assetStateInYear(a, y);
  const d = a.details;
  return {
    label: a.name, kind: d.vehicle_kind || undefined, state, cost: a.cost ?? undefined,
    sale_price: state === 'sold' ? a.sale_price ?? undefined : undefined,
    ...filled({ reg_no: d.reg_no, make: d.make, model: d.model, engine_cc: d.engine_cc }),
    ...(state === 'bought' ? filled({ advance_tax_231b: d.purchase_tax }) : {}),
  };
}

function propertyForBoard(a: SavedAsset, y: number): Obj {
  const state = assetStateInYear(a, y);
  const d = a.details;
  const sold = state === 'sold';
  return {
    label: a.name, kind: d.property_kind || undefined, state, cost: a.cost ?? undefined,
    acquired_on: dmy(a.acquired_on),
    sale_price: sold ? a.sale_price ?? undefined : undefined,
    sold_on: sold ? dmy(a.sold_on) : undefined,
    bought_this_year: sold && a.acquired_on ? a.acquired_on >= yearStart(y) : undefined,
    ...filled({ iris_type: d.iris_type, area: d.area, area_unit: d.area_unit, plot_no: d.plot_no, sector: d.sector,
      city: d.city, district: d.district, province: d.province }),
    ...(state === 'bought' ? filled({ advance_tax_236k: d.purchase_tax }) : {}),
    ...(sold ? filled({ advance_tax_236c: d.sale_tax, on_atl_at_sale: yesNo(d.atl_at_sale) }) : {}),
  };
}

/** A loan or mortgage taken during the tax year: the money came in, so the board's "loans taken" needs it (s.39). */
function loanTakenForBoard(a: SavedAsset, y: number): Obj | null {
  const d = a.details;
  const on = typeof d.taken_on === 'string' ? d.taken_on : '';
  const amount = typeof d.amount_taken === 'number' ? d.amount_taken : Number(d.amount_taken);
  if (!on || on < yearStart(y) || on > yearEnd(y) || !(amount > 0)) return null;
  const bank = d.lender_type === 'bank';
  return { label: a.name, amount, ...filled({ through_bank: bank ? true : yesNo(d.through_bank),
    giver_has_ntn: bank ? true : yesNo(d.lender_ntn) }) };
}

/** Only the details the user gave: an empty one must not wipe a figure typed on the board. */
const filled = (o: Obj): Obj => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== ''));

export interface FillResult {
  draft: Obj;
  /** Keys of the board items that came from the list: passed back next time, so a renamed or removed one goes. */
  applied: string[];
}

/** Before Nisaab's statement is applied: take out the saved bank accounts, because Nisaab brings its own. */
export function removeSavedBankAccounts(draft: Obj, applied: string[]): FillResult {
  const isCash = (k: string) => k.startsWith('wealth.assets|cash|');
  const drop = new Set(applied.filter(isCash));
  const wealth = draft.wealth as Obj | undefined;
  const list = wealth?.assets as Obj[] | undefined;
  if (!drop.size || !list) return { draft, applied };
  return {
    draft: { ...draft, wealth: { ...wealth, assets: list.filter((it) => !drop.has(itemKey('wealth.assets', it))) } },
    applied: applied.filter((k) => !isCash(k)),
  };
}

/**
 * Put the saved assets on Sahara's board. An item with the same name is brought up to date (figures the list does
 * not hold, such as this year's token tax, stay); a new one is added; one put there earlier and since renamed,
 * removed or no longer in this tax year is taken out. Everything else on the board is left alone.
 * fromNisaab: the wealth section already holds Nisaab's balanced statement, so bank accounts come from there and
 * its figures are not changed.
 */
export function fillBoardFromSavedAssets(draft: Obj, answers: Record<string, boolean | undefined>, assets: SavedAsset[],
  y: number, { applied = [], fromNisaab = false }: { applied?: string[]; fromNisaab?: boolean } = {}): FillResult {
  const items: BoardItem[] = [];
  const add = (list: ListName, values: Obj) => items.push({ list, key: itemKey(list, values), values });
  for (const a of assets) {
    if (!isInTaxYear(a, y)) continue;
    if (a.kind === 'motor_vehicle' && answers.vehicles) add('vehicles', vehicleForBoard(a, y));
    if (a.kind === 'property' && answers.property) add('properties', propertyForBoard(a, y));
    if ((a.kind === 'loan' || a.kind === 'mortgage') && answers.loans) {
      const taken = loanTakenForBoard(a, y);
      if (taken) add('loans.loans_taken', taken);
    }
    if (fromNisaab && a.kind === 'cash') continue;
    add(isDebt(a.kind) ? 'wealth.liabilities' : 'wealth.assets', { head: a.kind, description: cashLineName(a), ...assetValuesInYear(a, y) });
  }

  const before = new Set(applied);
  const now = new Set(items.map((i) => i.key));
  const result: string[] = [];
  const update = (list: ListName, current: Obj[] | undefined): Obj[] | undefined => {
    const mine = items.filter((i) => i.list === list);
    if (!mine.length && !applied.some((k) => k.startsWith(list + '|'))) return current;
    const out = (current ?? []).filter((it) => it && Object.keys(it).length)
      .filter((it) => { const k = itemKey(list, it); return !before.has(k) || now.has(k); });
    const taken = new Set<number>();
    const wealth = list.startsWith('wealth.');
    for (const m of mine) {
      const at = out.findIndex((it, i) => !taken.has(i) && itemKey(list, it) === m.key);
      if (at >= 0) {
        taken.add(at);
        if (wealth && fromNisaab && !before.has(m.key)) continue;         // Nisaab's own figure: it balances as it is
        out[at] = { ...out[at], ...m.values };
        result.push(m.key);
        continue;
      }
      // The same thing under another name (typed by hand, or in Nisaab): same kind, same two values
      const twin = wealth ? out.findIndex((it, i) => !taken.has(i) && !before.has(itemKey(list, it)) && it.head === m.values.head
        && num(it.opening) !== undefined && num(it.opening) === m.values.opening && num(it.closing) === m.values.closing) : -1;
      if (twin >= 0) { taken.add(twin); continue; }
      out.push(m.values);
      taken.add(out.length - 1);
      result.push(m.key);
    }
    return out;
  };

  const wealth = (draft.wealth ?? {}) as Obj;
  const next: Obj = { ...draft };
  const set = (o: Obj, k: string, v: Obj[] | undefined) => { if (v !== undefined) o[k] = v; };
  set(next, 'vehicles', update('vehicles', draft.vehicles as Obj[] | undefined));
  set(next, 'properties', update('properties', draft.properties as Obj[] | undefined));
  const w: Obj = { ...wealth };
  set(w, 'assets', update('wealth.assets', wealth.assets as Obj[] | undefined));
  set(w, 'liabilities', update('wealth.liabilities', wealth.liabilities as Obj[] | undefined));
  if (Object.keys(w).length) next.wealth = w;

  const inYear = assets.filter((a) => isInTaxYear(a, y));
  if (answers.loans) {
    const loans: Obj = { ...((next.loans ?? {}) as Obj) };
    const taken = update('loans.loans_taken', loans.loans_taken as Obj[] | undefined);
    if (taken !== undefined) loans.loans_taken = taken;
    // A home loan with markup paid this year: the 63A credit (the user can still change it on the board)
    const markup = inYear.filter((a) => a.kind === 'mortgage').reduce((n, a) => n + (Number(a.details[`markup_${y}`]) || 0), 0);
    if (markup > 0) { loans.has_home_loan = true; loans.home_loan_markup = markup; }
    if (taken !== undefined || markup > 0) next.loans = loans;
  }
  // Rent: which property is rented out (the rent figures stay on the board); only when exactly one is
  const rented = inYear.filter((a) => a.kind === 'property' && a.details.rented_out === 'yes' && assetStateInYear(a, y) !== 'sold');
  const oi = next.other_income as Obj | undefined;
  const rent = oi?.rent as Obj | undefined;
  // (the board opens before the rent section exists: with "other income" answered yes, the section is opened for it)
  if (rented.length === 1 && (rent || answers.other_income) && !String(rent?.property ?? '').trim()) {
    next.other_income = { ...(oi ?? {}), rent: { ...(rent ?? {}), property: rented[0].name } };
  }
  return { draft: next, applied: result };
}

/** An amount on the board: a number, or { value, source } when it was read from a document. */
const num = (v: unknown): number | undefined => (typeof v === 'number' ? v
  : v && typeof v === 'object' && typeof (v as Obj).value === 'number' ? (v as Obj).value as number : undefined);

/** Changes whenever the list, or an answer that opens a section, changes: then the board is filled again. */
export function savedAssetsStamp(assets: SavedAsset[], answers: Record<string, boolean | undefined>): string {
  const newest = assets.reduce((m, a) => ((a.updated_at ?? '') > m ? a.updated_at ?? '' : m), '');
  return `${assets.length}|${newest}|${!!answers.vehicles}|${!!answers.property}|${!!answers.loans}|${!!answers.other_income}`;
}

// ─────────────────────────────── Nisaab ───────────────────────────────
export type NisaabRow = { name: string; head: string; value: string };
export interface NisaabLists { openAssets: NisaabRow[]; closeAssets: NisaabRow[]; openDebts: NisaabRow[]; closeDebts: NisaabRow[] }

/** A saved "bank account or cash" item that is cash at home, not an account (the statements don't show it). */
const BANKISH = /bank|account|iban|wallet|deposit|jazz|easypaisa|sadapay|nayapay/i;
export const isCashInHand = (a: SavedAsset) => a.kind === 'cash' && (a.details.cash_type === 'in_hand'
  || (!a.details.cash_type && /cash/i.test(a.name) && !BANKISH.test(a.name)));
/** The wealth statement line's name: IRIS's plan tells a bank account from cash in hand by words like "account". */
const cashLineName = (a: SavedAsset) => (a.kind === 'cash' && a.details.cash_type === 'bank' && !BANKISH.test(a.name)
  ? `${a.name} (bank account)` : a.name);

/** Cash in hand on 30 June before and at the end of the year, from My assets (Nisaab's two "cash in hand" boxes). */
export function cashInHandForNisaab(assets: SavedAsset[], y: number): { opening: number; closing: number } {
  const cash = assets.filter(isCashInHand);
  const sum = (yr: number) => cash.reduce((n, a) => n + (a.balances[String(yr)] ?? 0), 0);
  return { opening: sum(y - 1), closing: sum(y) };
}

/** Add the saved assets to Nisaab's four lists. Bank accounts are left out: Nisaab reads them from the statements. */
export function savedAssetsForNisaab(assets: SavedAsset[], y: number, lists: NisaabLists): NisaabLists {
  const out: NisaabLists = { ...lists };
  const add = (key: keyof NisaabLists, a: SavedAsset, value: number | undefined) => {
    if (!value) return;                                                   // 0 or not given: not owned on that date
    const rows = out[key].filter((r) => r.name.trim() || r.value.trim());
    if (rows.some((r) => low(r.name) === low(a.name))) return;
    out[key] = [...rows, { name: a.name, head: a.kind, value: String(value) }];
  };
  for (const a of assets) {
    if (a.kind === 'cash' || !isInTaxYear(a, y)) continue;
    const v = assetValuesInYear(a, y);
    add(isDebt(a.kind) ? 'openDebts' : 'openAssets', a, v.opening);
    add(isDebt(a.kind) ? 'closeDebts' : 'closeAssets', a, v.closing);
  }
  return out;
}

// ─────────────────────────────── the database ───────────────────────────────
const COLUMNS = 'id, kind, name, cost, acquired_on, sold_on, sale_price, balances, details, updated_at';

function explainDbError(e: { message: string; code?: string }): Error {
  if (/relation .*saved_assets.* does not exist|Could not find the table/i.test(e.message)) {
    return new Error("The database has no 'saved_assets' table yet. Run supabase/migrations/20261217_saved_assets.sql once " +
      'in the Supabase SQL editor.');
  }
  if (e.code === '23505') return new Error('You already have something with this name in the list. Use a different name.');
  return new Error('Could not reach your saved assets: ' + e.message);
}

/** This user's saved assets (row-level security returns only theirs). */
export async function listSavedAssets(sb: SupabaseClient): Promise<SavedAsset[]> {
  return (await listSavedRows(sb)).filter((a) => a.kind !== UTILITY);
}

async function listSavedRows(sb: SupabaseClient): Promise<SavedAsset[]> {
  const { data, error } = await sb.from('saved_assets').select(COLUMNS).order('created_at', { ascending: true });
  if (error) throw explainDbError(error);
  const n = (v: unknown) => (v === null || v === undefined ? null : Number(v));
  return (data ?? []).map((r: Obj) => ({ ...r, cost: n(r.cost), sale_price: n(r.sale_price),
    balances: r.balances ?? {}, details: r.details ?? {} }) as unknown as SavedAsset);
}

// ─────────────────────────────── My bills ───────────────────────────────
/** A utility connection (kind 'utility' in saved_assets): not an asset, never in the wealth statement. Its reference or
 *  consumer number tells Nisaab which bill payment on a bank statement is which ("1LINK BILL PMT 12141100234500"). */
export const UTILITY = 'utility';
export const BILL_TYPES: [string, string][] = [['electricity', 'Electricity'], ['gas', 'Gas'], ['water', 'Water'],
  ['telephone', 'Phone and internet']];

export async function listBills(sb: SupabaseClient): Promise<SavedAsset[]> {
  return (await listSavedRows(sb)).filter((a) => a.kind === UTILITY);
}

/** The digits of a bill reference, as they appear on a bank statement (spaces and dashes dropped). */
export const billDigits = (ref: string) => ref.replace(/\D/g, '');

/** What is wrong with a bill before it is saved. */
export function checkBill(name: string, type: string, reference: string, others: SavedAsset[], id?: string): string[] {
  const out: string[] = [];
  if (!name.trim()) out.push('Give it a name, for example "IESCO, home".');
  if (!BILL_TYPES.some(([v]) => v === type)) out.push('Choose what kind of bill it is.');
  if (billDigits(reference).length < 6) out.push('Enter the reference or consumer number printed on the bill.');
  if (others.some((o) => o.id !== id && billDigits(String(o.details.reference ?? '')) === billDigits(reference)))
    out.push('You already have a bill with this number.');
  return out;
}

export function saveBill(sb: SupabaseClient, name: string, type: string, reference: string, id?: string) {
  return saveAsset(sb, { kind: UTILITY, name, cost: null, acquired_on: null, sold_on: null, sale_price: null, balances: {},
    details: { bill_type: type, reference: reference.trim() } }, id);
}

/** For Nisaab: each saved bill's digits -> its IRIS expense head. */
export function billHeadsFromBills(bills: SavedAsset[]): Record<string, string> {
  return Object.fromEntries(bills.map((b) => [billDigits(String(b.details.reference ?? '')), String(b.details.bill_type ?? '')])
    .filter(([d, t]) => d.length >= 6 && t));
}

/** Add a new asset, or change the one with this id. */
export async function saveAsset(sb: SupabaseClient, a: NewAsset, id?: string): Promise<void> {
  const row = { kind: a.kind, name: a.name.trim(), cost: a.cost, acquired_on: a.acquired_on, sold_on: a.sold_on,
    sale_price: a.sale_price, balances: a.balances, details: a.details };
  const { error } = id ? await sb.from('saved_assets').update(row).eq('id', id) : await sb.from('saved_assets').insert(row);
  if (error) throw explainDbError(error);
}

/** Remove an asset that was entered by mistake. A sold one is marked sold instead (markAssetAsSold). */
export async function deleteSavedAsset(sb: SupabaseClient, id: string): Promise<void> {
  const { error } = await sb.from('saved_assets').delete().eq('id', id);
  if (error) throw explainDbError(error);
}

/** Mark an asset as sold (kept, because that year's return needs the sale), or undo it with nulls. */
export async function markAssetAsSold(sb: SupabaseClient, id: string, sold_on: string | null, sale_price: number | null,
  details?: Record<string, string | number>): Promise<void> {
  const { error } = await sb.from('saved_assets').update(details ? { sold_on, sale_price, details } : { sold_on, sale_price }).eq('id', id);
  if (error) throw explainDbError(error);
}

/** Which saved asset a sale credit in the bank was for: the one marked sold in the tax year for exactly that price,
 *  or, if only one thing was sold that year, that one. Null when My assets doesn't say. */
export function soldAssetForSale(assets: SavedAsset[], y: number, credit: number): SavedAsset | null {
  const sold = assets.filter((a) => !isDebt(a.kind) && assetStateInYear(a, y) === 'sold');
  const exact = sold.filter((a) => a.sale_price !== null && Math.abs(Number(a.sale_price) - credit) < 1);
  if (exact.length === 1) return exact[0];
  return sold.length === 1 && !exact.length ? sold[0] : null;
}
