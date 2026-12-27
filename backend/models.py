"""Pydantic request/response schemas. All money values are integer paise (₹1 = 100)."""

from datetime import date, datetime
from typing import Annotated, List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
# Typed at sign-in, so short and plain: 3–30 lower-case letters, digits and inner hyphens.
StoreCode = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=30,
                                             pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")]
Role = Literal["owner", "manager", "cashier"]
Unit = Literal["pcs", "kg", "g", "l", "ml", "pack"]
PaymentMethod = Literal["cash", "upi", "card"]
Money = Annotated[int, Field(ge=0, le=10_000_000_00)]


# --- Auth & users ---

class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: Role
    active: bool


class AuthStatus(BaseModel):
    signup_enabled: bool


class SignupRequest(BaseModel):
    """A new store and its owner account."""
    store_name: Text120
    store_code: StoreCode
    full_name: Text80
    username: Username
    password: Password


class LoginRequest(BaseModel):
    store_code: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=30)]
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=40)]
    password: Annotated[str, StringConstraints(max_length=128)]


class LoginResponse(BaseModel):
    token: str
    user: UserOut


class PasswordChange(BaseModel):
    current_password: str
    new_password: Password


class UserCreate(BaseModel):
    username: Username
    full_name: Text80
    role: Role
    password: Password


class UserUpdate(BaseModel):
    full_name: Optional[Text80] = None
    role: Optional[Role] = None
    active: Optional[bool] = None
    password: Optional[Password] = None


# --- Store settings ---

class StoreSettingsIn(BaseModel):
    name: Text120
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    gstin: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=20)] = ""
    receipt_footer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    round_to_rupee: bool = True
    cashier_max_discount_percent: float = Field(default=5, ge=0, le=100)


class StoreSettingsOut(StoreSettingsIn):
    code: str  # the store code staff type at sign-in; set at sign-up


# --- Catalogue ---

class CategoryIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class CategoryOut(BaseModel):
    id: int
    name: str
    product_count: int = 0


class ProductIn(BaseModel):
    name: Text120
    barcode: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]] = None
    category_id: Optional[int] = None
    unit: Unit = "pcs"
    mrp: Optional[Money] = None
    price: Money
    cost: Optional[Money] = None
    gst_rate: float = Field(default=0, ge=0, le=40)
    track_stock: bool = True
    reorder_level: Optional[float] = Field(default=None, ge=0)
    active: bool = True


class ProductCreate(ProductIn):
    opening_stock: float = Field(default=0, ge=0)


class ProductOut(BaseModel):
    id: int
    name: str
    barcode: Optional[str]
    category_id: Optional[int]
    category_name: str
    unit: Unit
    mrp: Optional[int]
    price: int
    cost: Optional[int]  # None for cashiers, or when not set
    gst_rate: float
    track_stock: bool
    stock: float
    reorder_level: Optional[float]
    low_stock: bool
    active: bool
    image_url: Optional[str] = None


class ProductList(BaseModel):
    items: List[ProductOut]


class ImportResult(BaseModel):
    created: int
    updated: int
    errors: List[str]


# --- Inventory ---

class StockAdjustment(BaseModel):
    product_id: int
    reason: Literal["received", "damaged", "correction"]
    quantity: float = Field(ge=0)  # received/damaged: amount; correction: counted stock
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    start_tracking: bool = False  # turn stock tracking on for a product that doesn't track it yet


class StockMovementOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    unit: str
    change: float
    stock_after: float
    reason: str
    note: str
    bill_id: Optional[int]
    bill_number: Optional[int]
    user_name: str
    created_at: datetime


# --- Billing ---

class BillItemIn(BaseModel):
    product_id: int
    quantity: float = Field(gt=0, le=100_000)


class PaymentIn(BaseModel):
    method: PaymentMethod
    amount: Money
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""


class BillDraft(BaseModel):
    items: List[BillItemIn] = Field(min_length=1, max_length=500)
    discount_type: Literal["amount", "percent"] = "amount"
    discount_value: float = Field(default=0, ge=0)


class BillCreate(BillDraft):
    payments: List[PaymentIn] = Field(min_length=1, max_length=3)
    cash_tendered: Optional[Money] = None
    customer_phone: Optional[Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{6,15}$")]] = None
    customer_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = None


class BillLineOut(BaseModel):
    product_id: Optional[int]
    name: str
    unit: str
    quantity: float
    unit_price: int
    mrp: Optional[int]
    line_total: int
    discount_share: int
    gst_rate: float
    tax_amount: int
    unit_cost: Optional[int] = None


class TaxBreakup(BaseModel):
    rate: float
    taxable: int
    tax: int


class BillQuote(BaseModel):
    items: List[BillLineOut]
    subtotal: int
    discount: int
    round_off: int
    total: int
    tax_total: int
    tax_breakup: List[TaxBreakup]
    savings_vs_mrp: int


class PaymentOut(BaseModel):
    method: PaymentMethod
    amount: int
    reference: str


class BillOut(BillQuote):
    id: int
    number: int  # counts up within the store; this is the bill number customers see
    created_at: datetime
    cashier_name: str
    customer_phone: Optional[str]
    customer_name: Optional[str]
    payments: List[PaymentOut]
    cash_tendered: Optional[int]
    change_due: int
    status: Literal["paid", "void"]
    void_reason: Optional[str]
    voided_by_name: Optional[str]
    voided_at: Optional[datetime]
    cost_total: Optional[int] = None  # managers and owners only
    profit: Optional[int] = None
    cost_missing: bool = False


class BillList(BaseModel):
    bills: List[BillOut]
    truncated: bool


# --- Customers ---

class CustomerIn(BaseModel):
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{6,15}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""


class CustomerOut(BaseModel):
    id: int
    phone: str
    name: str
    visits: int
    total_spent: int
    last_visit: Optional[datetime]


# --- Voice ordering ---

class VoiceItem(BaseModel):
    """A product picked out of speech, matched against the catalogue."""
    product_id: Optional[int]
    name: str
    heard: str
    quantity: float
    matched: bool


class TranscribeResponse(BaseModel):
    transcript: str
    items: List[VoiceItem]


# --- Reports ---

class Kpis(BaseModel):
    revenue: int
    net_sales: int
    tax: int
    cost: int
    profit: int
    margin: float
    bills: int
    items_sold: float
    avg_bill: float
    discounts: int
    voids: int
    void_amount: int


class TrendPoint(BaseModel):
    key: str
    revenue: int
    profit: int
    bills: int


class ProductSales(BaseModel):
    name: str
    unit: str
    quantity: float
    revenue: int
    profit: int
    margin: float
    cost_known: bool


class Breakdown(BaseModel):
    name: str
    revenue: int
    bills: int
    profit: Optional[int] = None


class Report(BaseModel):
    start: str
    end: str
    granularity: Literal["hour", "day"]
    kpis: Kpis
    previous: Kpis
    trend: List[TrendPoint]
    hourly: List[TrendPoint]
    top_products: List[ProductSales]
    categories: List[Breakdown]
    payments: List[Breakdown]
    cashiers: List[Breakdown]
    gst: List[TaxBreakup]
    items_missing_cost: List[str]


class AuditEntry(BaseModel):
    id: int
    created_at: datetime
    user_name: str
    action: str
    detail: str


# --- Plans and subscriptions ---

PlanState = Literal["trial", "paid", "grace", "free"]
BillingPeriod = Literal["monthly", "yearly"]
Limit = Optional[Annotated[int, Field(ge=1, le=1_000_000)]]


class PlanIn(BaseModel):
    """Prices in paise, GST included. Limits left empty mean no limit."""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    monthly_price: Money
    yearly_price: Money
    max_users: Limit = None
    max_products: Limit = None
    voice_entry: bool = True
    offered: bool = True
    sort_order: int = 0


class PlanCreate(PlanIn):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=2, max_length=20, pattern=r"^[a-z0-9-]+$")]


class PlanOut(PlanCreate):
    id: int
    stores: int = 0  # stores on it now (admins only)


class Usage(BaseModel):
    users: int
    products: int


class SubscriptionPaymentOut(BaseModel):
    id: int
    created_at: datetime
    paid_at: Optional[datetime]
    plan_name: str
    billing_period: BillingPeriod
    amount: int
    method: str
    status: str
    reference: str
    period_start: Optional[datetime]
    period_end: Optional[datetime]
    recorded_by: Optional[str] = None  # admin who recorded it by hand


class SubscriptionOut(BaseModel):
    plan: PlanOut
    state: PlanState
    ends_at: Optional[datetime]
    days_left: Optional[int]
    billing_period: BillingPeriod
    grace_days: int
    usage: Usage
    plans: List[PlanOut]  # what the store can choose from
    payments: List[SubscriptionPaymentOut]
    online_payments: bool  # False: pay support by hand


class CheckoutRequest(BaseModel):
    plan_id: int
    billing_period: BillingPeriod


class CheckoutOut(BaseModel):
    """Everything Razorpay's checkout needs to open."""
    key_id: str
    order_id: str
    amount: int
    currency: str = "INR"
    store_name: str
    description: str
    owner_name: str
    phone: str


class PaymentConfirmation(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class RecordPayment(BaseModel):
    """A payment taken by hand (cash, bank transfer, UPI to the company account, cheque)."""
    plan_id: int
    billing_period: BillingPeriod
    amount: Money
    method: Literal["cash", "bank", "upi", "cheque"]
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class SetPlan(BaseModel):
    """Put a store on a plan until a date without a payment: a free month, a fix, a deal."""
    plan_id: int
    active_until: date
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class AdminPaymentOut(SubscriptionPaymentOut):
    store_id: int
    store_code: str


# --- Platform admin ---

class AdminOut(BaseModel):
    id: int
    username: str
    full_name: str


class AdminLoginRequest(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=40)]
    password: Annotated[str, StringConstraints(max_length=128)]


class AdminLoginResponse(BaseModel):
    token: str
    admin: AdminOut


class PlatformOverview(BaseModel):
    stores: int
    active: int
    suspended: int
    paying: int  # paid up or in grace
    on_trial: int
    trials_ending_soon: int  # within 7 days
    monthly_revenue: int  # what paying stores pay per month: yearly plans count as a twelfth
    new_last_7_days: int
    billing_last_7_days: int  # stores that made at least one bill
    bills_last_30_days: int
    sales_last_30_days: int


class StoreSummary(BaseModel):
    id: int
    code: str
    name: str
    phone: str
    status: Literal["active", "suspended"]
    created_at: datetime
    owner_name: Optional[str]
    owner_username: Optional[str]
    staff: int  # active accounts
    products: int  # on sale
    bills_last_30_days: int
    sales_last_30_days: int
    last_bill_at: Optional[datetime]
    plan_name: str
    plan_state: PlanState
    plan_ends_at: Optional[datetime]


class StoreList(BaseModel):
    stores: List[StoreSummary]
    truncated: bool


class StoreStaff(BaseModel):
    id: int
    username: str
    full_name: str
    role: Role
    active: bool
    created_at: datetime


class StoreDetail(StoreSummary):
    address: str
    gstin: str
    status_reason: str
    status_changed_at: Optional[datetime]
    notes: str
    total_bills: int
    total_sales: int
    users: List[StoreStaff]
    activity: List[AuditEntry]
    plan_id: Optional[int]
    billing_period: BillingPeriod
    paid_until: Optional[datetime]
    trial_ends_at: Optional[datetime]
    payments: List["SubscriptionPaymentOut"]


class StoreNotes(BaseModel):
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


class SuspendRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class TemporaryPassword(BaseModel):
    username: str
    password: str


class AdminAuditEntry(BaseModel):
    id: int
    created_at: datetime
    admin_name: str
    store_id: Optional[int]
    store_code: Optional[str]
    action: str
    detail: str
