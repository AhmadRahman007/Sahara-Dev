"""
Monthly simulation of one person's money over five tax years, for training and testing the planner.

Month index m: 0 = July 2026 (start of TY2027), 59 = June 2031 (end of TY2031). Tax is always worked out by
calculator.calculate_yearly_tax; this file only keeps the ledger. Years without an enacted rules file use the latest
one, copied and marked projected ("assuming unchanged law").

Each month, in this order:
  1. income arrives, minus monthly withholding (slab tax on the expected year income / 12);
     living costs, known big expenses and random shocks go out; last year's filing settlement lands in September
  2. the agent acts (masked): VPS amount, donation instalment, pay Zakat now, sell shares, sell plot.
     Forced actions override the choice: Zakat on its due month, the donation remainder on its deadline,
     a sale on its sell-by month
  3. in June the year is closed with the calculator; the difference between withholding + plot advance tax and
     the true tax is settled at filing in September
  4. a shortfall penalty on any negative cash: 5% a month of the amount short (emergency borrowing) plus a fixed
     10% of a month's income for each month short

Cash and VPS earn market_rate a month, and asset prices have the same expected return (with noise).

Reward, in today's rupees (everything discounted to the start at market_rate), divided by the profile's income
scale before it reaches the agent:
    - tax for each year, counted when it is settled at filing (September)
    - the time cost of paying Zakat, the donation or the plot advance tax earlier than the latest allowed date
    - the shortfall penalty, plus the market rate on any negative cash
    - at the end, the tax a sale on the last day would cost for anything still held
In today's rupees cash, VPS and assets all grow at zero on average, so moving money between them changes nothing
except through tax, timing and shortfalls. This is the same objective as expected end wealth, without the price
luck that would otherwise swamp it (one lucky share lot moves end wealth by millions; tax moves it by thousands).
The realised luck is kept in info["price_luck"]. Tax is always worked out on the real sale price.
The shortfall penalty is a cost in the reward only; it is not taken from cash.
"""
from __future__ import annotations

import calendar
import copy
from dataclasses import dataclass, field, replace
from datetime import date

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from .calculator import (AssetSale, Unsupported, YearInput, calculate_yearly_tax, holding_band, load_rules,
                         calculate_slab_tax, tax_year_of, _f)

START_YEAR = 2026            # m = 0 is July of this calendar year
FIRST_TY = START_YEAR + 1
HORIZON = 60
VPS_LEVELS = (0.0, 0.25, 0.5, 1.0)      # share of this year's remaining VPS room
DONATION_LEVELS = (0.0, 0.5, 1.0)       # share of the donation still unpaid
NVEC = [len(VPS_LEVELS), len(DONATION_LEVELS), 2, 2, 2]


def month_date(m: int) -> date:
    """Last day of month m. Sales are dated the last day, which is the most favourable for holding bands."""
    y, mo = START_YEAR + (6 + m) // 12, (6 + m) % 12 + 1
    return date(y, mo, calendar.monthrange(y, mo)[1])


def ty_of_month(m: int) -> int:
    return FIRST_TY + m // 12


def rules_for(ty: int, base: dict | None = None) -> dict:
    """Enacted rules if the file exists; otherwise the given/latest rules copied and marked projected."""
    if base is None:
        try:
            return load_rules(ty)
        except Unsupported:
            base = load_rules(FIRST_TY)
    if base["tax_year"] == ty:
        return base
    r = copy.deepcopy(base)
    r["tax_year"], r["projected"] = ty, True
    return r


# ----------------------------------------------------------------------------------------------- profile
@dataclass
class Asset:
    acquired: date
    cost: float               # cost basis of the whole lot / plot
    value: float              # market value now (at start_month)
    sell_by: int | None = None  # month index by which it must be sold; None = may be held past the plan


@dataclass
class Profile:
    kind: str                         # "salaried" or "business"
    income: float                     # annual salary / expected annual business profit, current year
    cash: float                       # cash at hand at the start
    monthly_expense: float            # ordinary living costs
    start_month: int = 0              # 0..11, month of the current tax year the plan starts in
    vps_so_far: float = 0.0           # VPS already paid this tax year
    donation_total: float = 0.0       # planned donation (one approved non-associate recipient), fixed total
    donation_deadline: int = 0        # month index by which it must be fully paid
    zakat_amount: float = 0.0         # Zakat due each Zakat year (0 = none)
    zakat_due: int = 0                # due month in the first year (month index); later years drift ~11 days earlier
    zakat_early: int = 0              # how many months early the user allows payment (never later than due)
    shares: Asset | None = None
    plot: Asset | None = None         # open plot, bought by 30 Jun 2024
    expenses: list = field(default_factory=list)   # [(month index, amount)], known big bills
    atl: bool = True
    raise_mean: float = 0.10          # expected yearly salary raise / profit growth
    raise_sd: float = 0.05
    business_noise: float = 0.25      # monthly profit noise (business only)
    shock_prob: float = 0.03          # chance of a surprise expense each month
    shock_months: float = 1.0         # mean surprise size, in months of income
    market_rate: float = 0.085 / 12   # monthly return on cash and VPS, after tax on profit (s.7B)
    share_drift: float | None = None  # monthly log-drift of prices; None = same expected return as cash,
    share_vol: float = 0.07           #   so the planner never bets on the market, only on tax and cash timing
    plot_drift: float | None = None
    plot_vol: float = 0.03


def zakat_due_months(p: Profile, horizon: int = HORIZON) -> list[int]:
    if p.zakat_amount <= 0:
        return []
    out, i = [], 0
    while True:
        due = p.zakat_due + 12 * i - (11 * i) // 30    # lunar year is ~11 days shorter
        if due >= horizon:
            return out
        if due >= p.start_month:
            out.append(due)
        i += 1


def check_profile(p: Profile) -> list[str]:
    """Reasons parts of the profile are left out of the plan (the rest is still planned)."""
    why = []
    if p.kind not in ("salaried", "business"):
        raise Unsupported(f"taxpayer kind {p.kind!r} not supported (salaried or business only)")
    if not p.atl and (p.shares or p.plot):
        why.append("not on the Active Taxpayers List: share and plot sales are not planned")
    if p.shares and p.shares.acquired < date(2022, 7, 1):
        why.append("shares bought before 1 July 2022 are not supported")
    if p.plot and p.plot.acquired > date(2024, 6, 30):
        why.append("plot bought after 30 June 2024 is taxed at a flat rate; nothing to time")
    return why


def random_profile(rng: np.random.Generator, horizon: int = HORIZON) -> Profile:
    """Training/test profile generator. Ranges are part of the frozen test specification."""
    kind = "salaried" if rng.random() < 0.55 else "business"
    income = float(np.exp(rng.uniform(np.log(1.2e6 if kind == "salaried" else 1.0e6), np.log(8e6 if kind == "salaried" else 5e6))))
    monthly = income / 12
    start = int(rng.integers(0, 12)) if rng.random() < 0.5 else 0
    p = Profile(kind=kind, income=round(income, -3), cash=round(monthly * rng.uniform(0.5, 6), -3),
                monthly_expense=round(monthly * rng.uniform(0.55, 0.85), -3), start_month=start)
    span = lambda lo, hi: int(rng.integers(lo, hi)) if lo < hi else None   # None when the horizon is too short
    if rng.random() < 0.6:
        deadline = span(start + 3, min(start + 36, horizon))
        if deadline is not None:
            p.donation_total, p.donation_deadline = round(income * rng.uniform(0.01, 0.10), -3), deadline
    if rng.random() < 0.7:
        p.zakat_amount = round(income * rng.uniform(0.005, 0.05), -3)
        p.zakat_due = int(rng.integers(start, start + 12))
        p.zakat_early = int(rng.integers(0, 5))
    if rng.random() < 0.6:
        acq = date(2022, 7, 1).toordinal() + int(rng.integers(0, 365 * 4))
        cost = income * rng.uniform(0.2, 2.0)
        p.shares = Asset(date.fromordinal(acq), round(cost, -3), round(cost * rng.uniform(0.9, 2.5), -3))
    if rng.random() < 0.5:
        acq = date(2015, 1, 1).toordinal() + int(rng.integers(0, (date(2024, 6, 30) - date(2015, 1, 1)).days))
        cost = income * rng.uniform(0.5, 4.0)
        p.plot = Asset(date.fromordinal(acq), round(cost, -3), round(cost * rng.uniform(1.0, 2.5), -3),
                       sell_by=span(start + 12, horizon) if rng.random() < 0.3 else None)
    for _ in range(int(rng.integers(0, 4))):
        p.expenses.append((int(rng.integers(start, horizon)), round(monthly * rng.uniform(1, 6), -3)))
    return p


# ----------------------------------------------------------------------------------------------- env
class PlannerEnv(gym.Env):
    """Gymnasium env. reset(seed, options={"profile": Profile}) fixes the profile and all random paths, so
    two policies run on the same seed see exactly the same incomes, prices and shocks (paired comparison)."""

    metadata = {"render_modes": []}
    OBS_DIM = 44     # 37 inputs (v1/v2 models use only these) + 7 added on 28 Nov (v3)

    def __init__(self, rules: dict | None = None, penalty_rate: float = 0.05, shortfall_charge: float = 0.10,
                 profile_fn=random_profile,
                 horizon: int = HORIZON, decide_every: int = 1, coarse: bool = False,
                 shaping: bool = False, gamma: float = 0.999):
        """horizon: months, a multiple of 12 (cut-down versions for the exact solver use 24 or 36).
        decide_every: voluntary actions only every k-th month (forced ones still happen every month).
        coarse: VPS only 0 or 100% of the room, donation only 0 or all. The action space keeps its shape.
        shaping: add gamma * phi(next) - phi(now) to the reward the agent sees, with phi = - projected tax for the
        current year (calculator). This is potential-based shaping: it gives a VPS payment its credit in the month it
        is made instead of in June, and provably leaves the best policy unchanged. info["reward"] is always the
        unshaped reward, and every comparison uses that."""
        self.shaping, self.gamma = shaping, gamma
        assert horizon % 12 == 0 and 12 <= horizon <= HORIZON
        self.H, self.decide_every, self.coarse = horizon, decide_every, coarse
        self.base_rules = rules            # None = enacted files, projected forward
        self.penalty_rate = penalty_rate   # per month, on negative cash (cost of emergency borrowing)
        self.shortfall_charge = shortfall_charge   # plus this share of a month's income for every month short:
        #   people mind running out of cash beyond the interest (set 26 Nov 2026, before the test set was scored)
        self.profile_fn = profile_fn
        self._rule_cache = {}
        self.action_space = spaces.MultiDiscrete(NVEC)
        self.observation_space = spaces.Box(-np.inf, np.inf, (self.OBS_DIM,), np.float32)

    # ---------------------------------------------------------------- reset: profile + exogenous paths
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        rng = self.np_random
        p = (options or {}).get("profile") or self.profile_fn(rng)
        self.unsupported = check_profile(p)
        if any("Active Taxpayers" in u or "before 1 July 2022" in u for u in self.unsupported):
            p = replace(p, shares=None) if p.shares else p
        if any("Active Taxpayers" in u or "after 30 June 2024" in u for u in self.unsupported):
            p = replace(p, plot=None) if p.plot else p
        if p.donation_total > 0 and p.donation_deadline >= self.H:
            p = replace(p, donation_deadline=self.H - 1)   # a cut-down horizon brings the deadline in
        self.p, self.scale = p, max(p.income, 1.0)
        n = self.H
        years = self.H // 12
        growth = np.concatenate([[1.0], np.exp(rng.normal(p.raise_mean, p.raise_sd, years - 1))]).cumprod()
        self.year_income = p.income * growth                                 # expected income per tax year
        if p.kind == "business":   # keep profit inside the planner's scope (surcharge above Rs 10m not modelled)
            self.year_income = np.minimum(self.year_income, max(p.income, 8e6))
        noise = (np.clip(np.exp(rng.normal(-p.business_noise ** 2 / 2, p.business_noise, n)), 0.3, 1.6)
                 if p.kind == "business" else np.ones(n))
        self.month_income = np.repeat(self.year_income / 12, 12) * noise
        shocks = (rng.random(n) < p.shock_prob) * rng.exponential(p.shock_months * p.income / 12, n)
        self.outflow = np.full(n, p.monthly_expense) + shocks
        self.known = np.zeros(n)
        for mo, amt in p.expenses:
            self.known[mo] += amt
        self.outflow += self.known
        rel = lambda d, v: np.exp(np.cumsum(rng.normal((np.log1p(p.market_rate) if d is None else d) - v ** 2 / 2, v, n)))
        sp, pp = rel(p.share_drift, p.share_vol), rel(p.plot_drift, p.plot_vol)   # always drawn: same paths per seed
        sp, pp = np.concatenate([[1.0], sp[:-1]]), np.concatenate([[1.0], pp[:-1]])
        k = p.start_month                                   # value given in the profile is the value at the start
        self.share_path = sp / sp[k] * (p.shares.value if p.shares else 0.0)
        self.plot_path = pp / pp[k] * (p.plot.value if p.plot else 0.0)
        self.zakat_dues = zakat_due_months(p, self.H)

        # state
        self.m = p.start_month
        self.cash = float(p.cash)
        self.vps_locked = 0.0
        self.y = dict(income=self.month_income[: self.m].sum() if p.kind == "business" else 0.0,
                      zakat=0.0, vps=float(p.vps_so_far), donation=0.0, withheld=0.0, shares=None, plot=None)
        if p.kind == "salaried":
            self.y["income"] = self.year_income[0] / 12 * self.m
        self.y["withheld"] = self._withholding(0) * self.m
        self.donation_left = float(p.donation_total)
        self.zakat_paid = set()                  # due months already paid
        self.share_held, self.plot_held = p.shares is not None, p.plot is not None
        self.share_value, self.plot_value = (p.shares.value if p.shares else 0.0), (p.plot.value if p.plot else 0.0)
        self.pending = []                        # [(month to settle, amount)] filing settlements
        self.totals = dict(tax=0.0, penalty=0.0, shortfall_months=0, vps=float(p.vps_so_far),
                           sale_tax_end=0.0, unsettled=0.0, interest=0.0, price_luck=0.0, reward=0.0)
        self.years, self.ledger = [], []
        self._month_flows()
        return self._obs(), self._info()

    # ---------------------------------------------------------------- helpers
    def _rules(self, ty):
        if ty not in self._rule_cache:
            self._rule_cache[ty] = rules_for(ty, self.base_rules)
        return self._rule_cache[ty]

    def _d(self, m):
        """Discount factor from month m back to the start of the plan: rupees at m -> today's rupees."""
        return (1.0 + self.p.market_rate) ** -(m - self.p.start_month)

    # ------------------------------------------------ what a real user can know about the future (no peeking)
    def expected_outflow(self, m):
        """Living costs plus known bills in month m. Random shocks are NOT included: nobody sees them coming."""
        return self.p.monthly_expense + float(self.known[m]) if m < self.H else 0.0

    def expected_income(self, m):
        """Expected income in month m (business profit noise is not known in advance)."""
        return float(self.year_income[m // 12] / 12) if m < self.H else 0.0

    def _growth(self, drift):
        """Expected monthly growth of a held asset's price."""
        return self.p.market_rate if drift is None else float(np.exp(drift)) - 1.0

    def _withholding(self, yi):
        r = self._rules(FIRST_TY + yi)
        return float(calculate_slab_tax(_f(round(self.year_income[yi], 2)), r["slabs"][self.p.kind]["rows"])) / 12

    def _yi(self):
        return self.m // 12

    def _expected_B(self):
        """Expected taxable income this year (B in s.63/s.61): income so far + expected rest - Zakat paid or still due
        this year. For a business the real profit can come in lower, so VPS above the final cap is possible (no credit)."""
        yi, mo = self._yi(), self.m % 12
        rest = self.year_income[yi] / 12 * (11 - mo)
        ty_end = 12 * yi + 11
        zakat_due_later = self.p.zakat_amount * sum(1 for d in self.zakat_dues
                                                    if d not in self.zakat_paid and self.m <= d <= ty_end)
        return max(self.y["income"] + rest - self.y["zakat"] - zakat_due_later, 0.0)

    def _vps_room(self):
        cap = self._rules(ty_of_month(self.m))["vps"]["cap_of_taxable_income"]
        return max(cap * self._expected_B() - self.y["vps"], 0.0)

    def _zakat_open(self):
        """Due months whose approved window contains m and are unpaid."""
        return [d for d in self.zakat_dues if d not in self.zakat_paid and d - self.p.zakat_early <= self.m <= d]

    def _sale(self, which, m):
        a = self.p.shares if which == "shares" else self.p.plot
        value = self.share_value if which == "shares" else self.plot_value
        return AssetSale(acquired=a.acquired, sold=month_date(m), gain=value - a.cost, consideration=value,
                         atl=True, kind="shares" if which == "shares" else "open_plot")

    def _can_sell(self, which):
        held = self.share_held if which == "shares" else self.plot_held
        if not held:
            return False
        if self.y[which] is not None:
            return False
        s = self._sale(which, self.m)
        if s.gain < 0:
            return False                               # losses not supported by the calculator
        if which == "plot" and tax_year_of(s.acquired) == ty_of_month(self.m):
            return False
        return True

    def _forced_sell(self, which):
        a = self.p.shares if which == "shares" else self.p.plot
        return a is not None and a.sell_by is not None and self.m >= a.sell_by and self._can_sell(which)

    def _sale_tax_now(self, which):
        """Tax a sale this month would cost (separate block), from the calculator."""
        s = self._sale(which, self.m)
        if s.gain < 0:
            return 0.0
        ty = ty_of_month(self.m)
        try:
            r = calculate_yearly_tax(YearInput(ty, self.p.kind, 0.0, **{which: s}), self._rules(ty))
        except Unsupported:
            return 0.0
        return r.share_tax if which == "shares" else r.plot_tax

    def _tax_if_sold_now(self, which):
        return self._sale_tax_now(which) if self._can_sell(which) else 0.0

    def _tax_at_lowest_rate(self, which):
        """Tax on today's gain at the lowest holding rate reachable before the plan ends (or the sell-by month)."""
        a = self.p.shares if which == "shares" else self.p.plot
        if not (self.share_held if which == "shares" else self.plot_held):
            return 0.0
        value = self.share_value if which == "shares" else self.plot_value
        gain = max(value - a.cost, 0.0)
        block = self._rules(ty_of_month(self.m))["shares" if which == "shares" else "property"]
        if a.acquired >= date.fromisoformat(block["flat"]["acquired_from"]):
            return gain * block["flat"]["rate"]
        rates = (block.get("declining") or block.get("declining_open_plot"))["rates_by_completed_band"]
        last = self.H - 1 if a.sell_by is None else min(a.sell_by, self.H - 1)
        return gain * rates[holding_band(a.acquired, month_date(last)) - 1]

    def _rate_info(self, which):
        """(current rate, next rate, months until it drops) for the holding band; zeros if not held."""
        a = self.p.shares if which == "shares" else self.p.plot
        held = self.share_held if which == "shares" else self.plot_held
        if not held:
            return 0.0, 0.0, 0.0
        block = self._rules(ty_of_month(self.m))["shares" if which == "shares" else "property"]
        decl = block.get("declining") or block.get("declining_open_plot")
        if a.acquired >= date.fromisoformat(block["flat"]["acquired_from"]):
            r = block["flat"]["rate"]
            return r, r, 1.0
        band = holding_band(a.acquired, month_date(self.m))
        rates = decl["rates_by_completed_band"]
        cur = rates[band - 1]
        if band == 7:
            return cur, cur, 1.0
        k = 1
        while k < 36 and holding_band(a.acquired, month_date(self.m + k)) == band:
            k += 1
        return cur, rates[band], min(k, 36) / 36

    def clone(self) -> "PlannerEnv":
        """Cheap copy for search: shares the fixed paths, copies everything that changes."""
        c = copy.copy(self)
        c.y = dict(self.y)
        c.zakat_paid = set(self.zakat_paid)
        c.pending = list(self.pending)
        c.totals = dict(self.totals)
        c.years = list(self.years)
        c.ledger = list(self.ledger)
        return c

    # ---------------------------------------------------------------- masks
    def action_masks(self) -> np.ndarray:
        cash = max(self.cash, 0.0)
        room = self._vps_room()
        free = (self.m - self.p.start_month) % self.decide_every == 0
        vps = [lvl == 0 or (free and room > 0 and lvl * room <= cash) for lvl in VPS_LEVELS]
        left = self.donation_left
        if left > 0 and self.m >= self.p.donation_deadline:
            don = [False, False, True]                     # forced: pay the rest
        else:
            don = [lvl == 0 or (free and left > 0 and lvl * left <= cash) for lvl in DONATION_LEVELS]
        opens = self._zakat_open()
        due_now = any(d == self.m for d in opens)
        zak = [not due_now, bool(opens) and (due_now or (free and self.p.zakat_amount <= cash))]
        fs, fp = self._forced_sell("shares"), self._forced_sell("plot")
        sh = [not fs, self._can_sell("shares") and (free or fs)]
        pl = [not fp, self._can_sell("plot") and (free or fp)]
        if self.coarse:
            vps[1] = vps[2] = False
            don[1] = False
        return np.array(vps + don + zak + sh + pl, dtype=bool)

    # ---------------------------------------------------------------- step
    def step(self, action):
        a = np.asarray(action, dtype=int)
        mask = self.action_masks()
        splits = np.split(mask, np.cumsum(NVEC)[:-1])
        for i, (choice, ok) in enumerate(zip(a, splits)):
            if not ok[choice]:
                raise ValueError(f"invalid action {a.tolist()} at month {self.m}: dimension {i} choice {choice} is masked")
        m, ty, row = self.m, ty_of_month(self.m), {}
        reward = 0.0
        phi_before = self._potential() if self.shaping else 0.0

        vps_amt = VPS_LEVELS[a[0]] * self._vps_room()
        if vps_amt:
            self.cash -= vps_amt
            self.vps_locked += vps_amt
            self.y["vps"] += vps_amt
            self.totals["vps"] += vps_amt
        don_amt = DONATION_LEVELS[a[1]] * self.donation_left
        if don_amt:
            self.cash -= don_amt
            self.donation_left -= don_amt
            self.y["donation"] += don_amt
        if don_amt:   # time cost of paying before the deadline, in today's rupees
            reward -= don_amt * (self._d(m) - self._d(self.p.donation_deadline))
        zak_amt = 0.0
        if a[2] == 1:
            d = min(self._zakat_open())
            reward -= self.p.zakat_amount * (self._d(m) - self._d(d))
            self.zakat_paid.add(d)
            row["zakat_due"] = d
            zak_amt = self.p.zakat_amount
            self.cash -= zak_amt
            self.y["zakat"] += zak_amt
        sold = []
        for k, which in ((3, "shares"), (4, "plot")):
            if a[k] == 1:
                s = self._sale(which, m)
                self.y[which] = s
                self.cash += s.consideration
                if which == "plot":
                    adv = self._rules(ty)["property"]["advance_tax_on_sale"]["rate_of_gross_consideration"]
                    self.cash -= adv * s.consideration
                    reward -= adv * s.consideration * (self._d(m) - self._d(12 * (m // 12) + 14))  # back at filing
                    self.plot_held = False
                else:
                    self.share_held = False
                sold.append(which)
        row.update(m=m, date=month_date(m).isoformat(), tax_year=ty, vps=vps_amt, donation=don_amt, zakat=zak_amt,
                   sold=sold)

        # year end: close the tax year with the calculator
        if m % 12 == 11:
            res = self._close_year(ty)
            reward -= res.total_tax * self._d(m + 3)     # settled at filing in September
            row["year_tax"] = res.total_tax

        # next month: prices move, exogenous flows, penalty
        self.m += 1
        done = self.m >= self.H
        if not done:
            dv = expected_dv = 0.0
            if self.share_held:
                expected_dv += self.share_value * self._growth(self.p.share_drift)
                dv += self.share_path[self.m] - self.share_value
                self.share_value = float(self.share_path[self.m])
            if self.plot_held:
                expected_dv += self.plot_value * self._growth(self.p.plot_drift)
                dv += self.plot_path[self.m] - self.plot_value
                self.plot_value = float(self.plot_path[self.m])
            self.totals["price_luck"] += dv - expected_dv
            p_rate = self.p.market_rate
            interest = p_rate * max(self.cash, 0.0)
            vps_growth = p_rate * self.vps_locked
            self.cash += interest
            self.vps_locked += vps_growth
            self.totals["interest"] += interest + vps_growth
            self._month_flows()
        pen = self.penalty_rate * max(-self.cash, 0.0) + (self.shortfall_charge * self.p.income / 12 if self.cash < 0 else 0.0)
        if pen:
            self.totals["penalty"] += pen
            self.totals["shortfall_months"] += 1
        # debt earns no interest in the ledger while cash does, so in today's rupees it also costs the market rate
        reward -= (pen + self.p.market_rate * max(-self.cash, 0.0)) * self._d(m + 1)
        row.update(cash_after=self.cash, penalty=pen)
        if done:
            end = 0.0
            for which in ("shares", "plot"):
                if (self.share_held if which == "shares" else self.plot_held):
                    self.m = self.H - 1
                    end += self._sale_tax_now(which)
                    self.m = self.H
            self.totals["sale_tax_end"] = end
            reward -= end * self._d(self.H + 2)
            self.totals["unsettled"] = sum(v for _, v in self.pending)
            self.cash += self.totals["unsettled"]      # last refund/payment lands after the plan; counted in end cash
            self.pending = []
        self.ledger.append(row)
        self.totals["reward"] += reward
        seen = reward
        if self.shaping:
            seen += self.gamma * (0.0 if done else self._potential()) - phi_before
        return (self._obs() if not done else np.zeros(self.OBS_DIM, np.float32)), seen / self.scale, done, False, self._info()

    def _potential(self) -> float:
        """- projected tax for the current year: decisions so far plus what is already forced this year, with the
        rest of the year's income at its expected level. Rupees."""
        yi, mo = self._yi(), self.m % 12
        ty_end = 12 * yi + 11
        due = [d for d in self.zakat_dues if d not in self.zakat_paid and self.m <= d <= ty_end]
        donation = self.y["donation"] + (self.donation_left if self.donation_left > 0
                                         and self.p.donation_deadline <= ty_end else 0.0)
        y = YearInput(ty_of_month(self.m), self.p.kind, round(self.y["income"] + self.year_income[yi] / 12 * (11 - mo), 2),
                      zakat=self.y["zakat"] + self.p.zakat_amount * len(due), vps=self.y["vps"], donation=donation,
                      shares=self.y["shares"], plot=self.y["plot"])
        try:
            return -calculate_yearly_tax(y, self._rules(y.tax_year)).total_tax * self._d(ty_end + 3)
        except Unsupported:
            return 0.0

    def _close_year(self, ty):
        yi = ty - FIRST_TY
        y = YearInput(ty, self.p.kind, round(self.y["income"], 2), zakat=self.y["zakat"], vps=self.y["vps"],
                      donation=self.y["donation"], shares=self.y["shares"], plot=self.y["plot"])
        res = calculate_yearly_tax(y, self._rules(ty))
        settle = self.y["withheld"] + res.advance_tax_on_plot_sale - res.total_tax
        self.pending.append((self.m + 3, settle))      # refund (+) or payment (-) at filing in September
        self.totals["tax"] += res.total_tax
        self.years.append(dict(tax_year=ty, projected=bool(self._rules(ty).get("projected")), input=y, result=res,
                               withheld=self.y["withheld"], settlement=settle))
        self.y = dict(income=0.0, zakat=0.0, vps=0.0, donation=0.0, withheld=0.0, shares=None, plot=None)
        return res

    def _month_flows(self):
        m = self.m
        inc = float(self.month_income[m])
        wh = self._withholding(m // 12)
        self.cash += inc - wh - float(self.outflow[m])
        self.y["income"] += inc
        self.y["withheld"] += wh
        for due, amt in [x for x in self.pending if x[0] == m]:
            self.cash += amt
        self.pending = [x for x in self.pending if x[0] != m]

    # ---------------------------------------------------------------- observation
    def _obs(self):
        s, m, p = self.scale, self.m, self.p
        r = self._rules(ty_of_month(m))
        rows = r["slabs"][p.kind]["rows"]
        B = self._expected_B()
        A = float(calculate_slab_tax(_f(round(B, 2)), rows))
        marg = (float(calculate_slab_tax(_f(round(B + 1000, 2)), rows)) - A) / 1000   # marginal rate
        upcoming = [self.expected_outflow(m + k) for k in range(1, 13)]   # never the random shocks
        known_next = [self.known[m + 1: m + 1 + k].sum() if m + 1 < self.H else 0.0 for k in (3, 6, 12)]
        opens = self._zakat_open()
        z_next = min([d for d in self.zakat_dues if d not in self.zakat_paid] or [self.H])
        sh, pl = self._rate_info("shares"), self._rate_info("plot")
        pend = sum(v for _, v in self.pending)
        obs = [
            m / HORIZON, (m % 12) / 11, (self.H - m) / HORIZON, float(p.kind == "business"),
            self.cash / s, self.year_income[m // 12] / s, self.y["income"] / s, self.y["vps"] / s, self._vps_room() / s,
            self.vps_locked / s, self.donation_left / s, max(p.donation_deadline - m, 0) / HORIZON,
            float(bool(opens)), max(z_next - m, 0) / 12, p.zakat_amount / s, self.y["zakat"] / s,
            float(self.share_held), self.share_value / s, (self.share_value - (p.shares.cost if p.shares else 0)) / s,
            *sh,
            float(self.plot_held), self.plot_value / s, (self.plot_value - (p.plot.cost if p.plot else 0)) / s, *pl,
            *[k / s for k in known_next],
            sum(upcoming[:3]) / s,
            A / max(B, 1.0), marg, r["vps"]["cap_of_taxable_income"], r["donation"]["cap_of_taxable_income"],
        ]
        obs.append(pend / s)
        # added 28 Nov (v3): the facts behind PPO's two measured mistakes (wrong asset sold for cash, VPS skipped)
        free = (m - p.start_month) % self.decide_every == 0
        left = sum(1 for k in range(m, 12 * (m // 12) + 12) if (k - p.start_month) % self.decide_every == 0)
        obs += [self._tax_if_sold_now("shares") / s, self._tax_at_lowest_rate("shares") / s,
                self._tax_if_sold_now("plot") / s, self._tax_at_lowest_rate("plot") / s,
                A / max(B, 1.0) * self._vps_room() / s,      # what filling the VPS room is worth this year
                float(free), left / 12]
        arr = np.array(obs, dtype=np.float32)
        assert arr.shape == (self.OBS_DIM,), arr.shape
        return arr

    def _info(self):
        held = (self.share_value if self.share_held else 0.0) + (self.plot_value if self.plot_held else 0.0)
        return dict(month=self.m, cash=self.cash, vps_locked=self.vps_locked, assets_held=held,
                    wealth=self.cash + self.vps_locked + held - self.totals["sale_tax_end"],
                    unsupported=list(self.unsupported), **self.totals)
