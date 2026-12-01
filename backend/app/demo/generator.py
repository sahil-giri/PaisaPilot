"""Deterministic demo dataset: a fictional salaried professional in Bengaluru.

Pure function: no database. Each month's data is seeded by (seed, year, month), so a given
month always looks the same no matter when it is generated, and nothing is ever dated after
`today`. All amounts are Decimal with 2 places.

Persona (fictional): net salary ₹1,20,000/month; pays rent while paying the EMI on an
under-construction flat; ₹15,000 monthly index-fund SIP; spends by UPI and a credit card whose
bill is paid by transfer (excluded from income/expenses).
"""

import calendar
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.core.money import quantize_money
from app.core.time import add_months, month_start
from app.models.enums import (
    AccountType,
    Frequency,
    GoalPriority,
    GoalType,
    IncomeType,
    PaymentMode,
    RecurringKind,
    RiskAppetite,
    TaxRegime,
    TxnType,
)

DEFAULT_SEED = 2026
DEFAULT_MONTHS = 6

SAVINGS = "savings"
CARD = "card"


@dataclass(frozen=True)
class DemoProfile:
    monthly_income: Decimal
    income_type: IncomeType
    dependents: int
    city_tier: int
    tax_regime: TaxRegime
    risk_appetite: RiskAppetite
    emergency_fund_target_months: int


@dataclass(frozen=True)
class DemoAccount:
    key: str
    name: str
    account_type: AccountType
    institution: str
    last4: str


@dataclass(frozen=True)
class DemoRecurring:
    key: str
    name: str
    merchant: str
    kind: RecurringKind
    txn_type: TxnType
    amount: Decimal
    day_of_month: int
    category_slug: str
    account_key: str
    payment_mode: PaymentMode
    frequency: Frequency = Frequency.MONTHLY


@dataclass(frozen=True)
class DemoTxn:
    txn_date: date
    txn_type: TxnType
    amount: Decimal
    category_slug: str
    description: str
    merchant: str | None
    payment_mode: PaymentMode
    account_key: str
    recurring_key: str | None = None


@dataclass(frozen=True)
class DemoGoal:
    name: str
    goal_type: GoalType
    target_amount: Decimal
    current_amount: Decimal
    target_date: date
    priority: GoalPriority


@dataclass(frozen=True)
class DemoBudget:
    category_slug: str
    month: date
    limit_amount: Decimal


@dataclass(frozen=True)
class DemoDataset:
    start_date: date
    end_date: date
    profile: DemoProfile
    accounts: tuple[DemoAccount, ...]
    recurring: tuple[DemoRecurring, ...]
    transactions: tuple[DemoTxn, ...]
    goals: tuple[DemoGoal, ...]
    budgets: tuple[DemoBudget, ...] = field(default_factory=tuple)


PROFILE = DemoProfile(
    monthly_income=Decimal("120000.00"),
    income_type=IncomeType.SALARIED,
    dependents=1,
    city_tier=1,
    tax_regime=TaxRegime.NEW,
    risk_appetite=RiskAppetite.MODERATE,
    emergency_fund_target_months=6,
)

ACCOUNTS = (
    DemoAccount(SAVINGS, "Salary Account", AccountType.SAVINGS, "Demo Bank", "4821"),
    DemoAccount(CARD, "Rewards Credit Card", AccountType.CREDIT_CARD, "Demo Bank", "9017"),
)

R = RecurringKind
RECURRING = (
    DemoRecurring(
        "salary", "Salary", "Acme Technologies Pvt Ltd", R.SALARY, TxnType.INCOME,
        Decimal("120000.00"), 1, "salary", SAVINGS, PaymentMode.BANK_TRANSFER,
    ),
    DemoRecurring(
        "rent", "House rent", "Landlord (R. Kumar)", R.RENT, TxnType.EXPENSE,
        Decimal("28000.00"), 5, "rent", SAVINGS, PaymentMode.UPI,
    ),
    DemoRecurring(
        "home_loan", "Home loan EMI", "Demo Bank Home Loan", R.EMI, TxnType.EXPENSE,
        Decimal("32500.00"), 5, "loan_emi", SAVINGS, PaymentMode.AUTO_DEBIT,
    ),
    DemoRecurring(
        "sip", "Nifty 50 index fund SIP", "Demo AMC Mutual Fund", R.SIP, TxnType.INVESTMENT,
        Decimal("15000.00"), 10, "sip_mutual_funds", SAVINGS, PaymentMode.AUTO_DEBIT,
    ),
    DemoRecurring(
        "electricity", "Electricity bill", "City Electricity Board", R.BILL, TxnType.EXPENSE,
        Decimal("2400.00"), 14, "electricity", SAVINGS, PaymentMode.UPI,
    ),
    DemoRecurring(
        "broadband", "Mobile + broadband", "Airtel", R.BILL, TxnType.EXPENSE,
        Decimal("999.00"), 18, "mobile_internet", CARD, PaymentMode.CREDIT_CARD,
    ),
    DemoRecurring(
        "ott", "OTT subscription", "Netflix", R.SUBSCRIPTION, TxnType.EXPENSE,
        Decimal("649.00"), 20, "subscriptions", CARD, PaymentMode.CREDIT_CARD,
    ),
)  # fmt: skip

GROCERY_STORES = ("BigBasket", "Blinkit", "Zepto", "DMart", "Reliance Fresh")
FOOD_APPS = ("Swiggy", "Zomato")
SHOPS = ("Amazon", "Flipkart", "Myntra", "Ajio")

# Monthly electricity range by calendar month (Bengaluru summers run hotter Apr-Jun).
ELECTRICITY_RANGE = {
    1: (1600, 2000), 2: (1700, 2100), 3: (2100, 2600), 4: (2800, 3400), 5: (2900, 3400),
    6: (2500, 3000), 7: (2200, 2600), 8: (2100, 2500), 9: (2100, 2500), 10: (1900, 2300),
    11: (1700, 2100), 12: (1600, 2000),
}  # fmt: skip


def _rupees(rng: random.Random, low: int, high: int, paise: bool = True) -> Decimal:
    """Random amount in [low, high] rupees, optionally with paise, as an exact Decimal."""
    if paise:
        return quantize_money(Decimal(rng.randint(low * 100, high * 100)) / 100)
    return quantize_money(Decimal(rng.randint(low, high)))


def _month_txns(year: int, month: int, today: date, seed: int) -> list[DemoTxn]:
    # Deterministic pseudo-randomness for fake data, not security.
    rng = random.Random(f"paisapilot-demo:{seed}:{year}:{month}")  # noqa: S311
    last_day = calendar.monthrange(year, month)[1]
    out: list[DemoTxn] = []

    def add(day: int, txn_type, amount, slug, desc, merchant, mode, account, recurring=None):
        d = date(year, month, min(day, last_day))
        if d <= today:
            out.append(DemoTxn(d, txn_type, amount, slug, desc, merchant, mode, account, recurring))

    # Fixed monthly items
    for r in RECURRING:
        amount = r.amount
        if r.key == "electricity":
            amount = _rupees(rng, *ELECTRICITY_RANGE[month], paise=False)
        add(
            r.day_of_month,
            r.txn_type,
            amount,
            r.category_slug,
            r.name,
            r.merchant,
            r.payment_mode,
            r.account_key,
            r.key,
        )

    # Weekly groceries by UPI
    day = rng.randint(2, 6)
    while day <= last_day:
        store = rng.choice(GROCERY_STORES)
        amount = _rupees(rng, 1400, 3600)
        add(day, TxnType.EXPENSE, amount, "groceries", f"Groceries - {store}", store,
            PaymentMode.UPI, SAVINGS)  # fmt: skip
        day += 7

    # Food delivery, 6-10 orders
    for _ in range(rng.randint(6, 10)):
        app = rng.choice(FOOD_APPS)
        mode = rng.choice((PaymentMode.UPI, PaymentMode.CREDIT_CARD))
        account = CARD if mode == PaymentMode.CREDIT_CARD else SAVINGS
        day, amount = rng.randint(1, last_day), _rupees(rng, 180, 850)
        add(day, TxnType.EXPENSE, amount, "food_delivery", f"{app} order", app, mode,
            account)  # fmt: skip

    # Shopping on the credit card, 2-4 purchases
    for _ in range(rng.randint(2, 4)):
        shop = rng.choice(SHOPS)
        add(rng.randint(1, last_day), TxnType.EXPENSE, _rupees(rng, 799, 6500, paise=False),
            "shopping", f"{shop} purchase", shop, PaymentMode.CREDIT_CARD, CARD)  # fmt: skip

    # Small everyday UPI payments
    small = (
        ("dining_out", "Chai & snacks", "Tea Stall", 20, 90),
        ("transport_fuel", "Auto rickshaw", "Auto Rickshaw", 60, 220),
        ("transport_fuel", "Uber ride", "Uber", 180, 480),
        ("health", "Pharmacy", "Apollo Pharmacy", 120, 650),
        ("personal_care", "Haircut", "Neighbourhood Salon", 150, 400),
    )
    for _ in range(rng.randint(8, 14)):
        slug, desc, merchant, low, high = rng.choice(small)
        add(rng.randint(1, last_day), TxnType.EXPENSE, _rupees(rng, low, high, paise=False),
            slug, desc, merchant, PaymentMode.UPI, SAVINGS)  # fmt: skip
    return out


def generate_demo_dataset(
    today: date, months: int = DEFAULT_MONTHS, seed: int = DEFAULT_SEED
) -> DemoDataset:
    """`months` full months before the current one, plus the current month up to `today`."""
    if not 1 <= months <= 24:
        raise ValueError("months must be between 1 and 24")
    current = month_start(today)
    first = add_months(current, -months)
    month_list = [add_months(first, i) for i in range(months + 1)]

    txns: list[DemoTxn] = []
    previous_card_spend: Decimal | None = None
    for m in month_list:
        month_txns = _month_txns(m.year, m.month, today, seed)
        # Pay last month's credit-card bill in full on the 3rd: a transfer, not an expense.
        pay_day = date(m.year, m.month, 3)
        if previous_card_spend and pay_day <= today:
            month_txns.append(
                DemoTxn(
                    pay_day,
                    TxnType.TRANSFER,
                    previous_card_spend,
                    "credit_card_payment",
                    "Credit card bill payment",
                    "Demo Bank Credit Card",
                    PaymentMode.NET_BANKING,
                    SAVINGS,
                )
            )
        previous_card_spend = sum(
            (
                t.amount
                for t in month_txns
                if t.account_key == CARD and t.txn_type == TxnType.EXPENSE
            ),
            Decimal("0.00"),
        )
        txns.extend(month_txns)

    txns.sort(key=lambda t: (t.txn_date, t.category_slug, t.description, t.amount))

    goals = (
        DemoGoal("Emergency fund", GoalType.EMERGENCY_FUND, Decimal("600000.00"),
                 Decimal("240000.00"), add_months(current, 18), GoalPriority.HIGH),
        DemoGoal("Car down payment", GoalType.VEHICLE, Decimal("300000.00"),
                 Decimal("85000.00"), add_months(current, 30), GoalPriority.MEDIUM),
    )  # fmt: skip
    budgets = (
        DemoBudget("groceries", current, Decimal("12000.00")),
        DemoBudget("food_delivery", current, Decimal("5000.00")),
        DemoBudget("shopping", current, Decimal("8000.00")),
    )
    return DemoDataset(
        start_date=first,
        end_date=today,
        profile=PROFILE,
        accounts=ACCOUNTS,
        recurring=RECURRING,
        transactions=tuple(txns),
        goals=goals,
        budgets=budgets,
    )


def next_due(day_of_month: int, today: date) -> date:
    """Next date on or after tomorrow that falls on day_of_month (clamped to month end)."""
    for offset in range(0, 2):
        m = add_months(month_start(today), offset)
        last = calendar.monthrange(m.year, m.month)[1]
        candidate = m.replace(day=min(day_of_month, last))
        if candidate > today:
            return candidate
    return today + timedelta(days=31)  # unreachable for day_of_month <= 31
