"""Pydantic request/response schemas. All money values are integer paise (₹1 = 100)."""

from datetime import date, datetime
from typing import Annotated, List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
AdminPassword = Annotated[str, StringConstraints(min_length=12, max_length=128)]
# A recovery email, or "" for none. Checked loosely: the reset code arriving is the real test.
EmailOrBlank = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                                                pattern=r"^([^@\s]+@[^@\s]+\.[^@\s]+)?$")]
ResetCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{6}$")]
# Typed at sign-in, so short and plain: 3–30 lower-case letters, digits and inner hyphens.
StoreCode = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=30,
                                             pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")]
Role = Literal["owner", "manager", "cashier"]
Unit = Literal["pcs", "kg", "g", "l", "ml", "pack"]
PaymentMethod = Literal["cash", "upi", "card", "credit"]  # credit: on the customer's khata
CollectMethod = Literal["cash", "upi", "card"]
Money = Annotated[int, Field(ge=0, le=10_000_000_00)]
# HSN code for goods (4, 6 or 8 digits) or SAC for services (6 digits).
HsnCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{4}([0-9]{2}){0,2}$")]
Gstin = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[0-9]{2}[A-Za-z]{5}[0-9]{4}[A-Za-z][1-9A-Za-z][Zz][0-9A-Za-z]$")]


# --- Auth & users ---

class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: Role
    active: bool
    email: str = ""  # recovery email (owners)


class AuthStatus(BaseModel):
    signup_enabled: bool


class ServiceInfo(BaseModel):
    """Who runs the service: shown on the legal pages and wherever the app says "contact support"."""
    company_name: str
    support_email: str
    support_phone: str
    address: str
    jurisdiction: str


class SignupRequest(BaseModel):
    """A new store and its owner account."""
    store_name: Text120
    store_code: StoreCode
    full_name: Text80
    username: Username
    password: Password
    email: EmailOrBlank = ""  # recovery email, for resetting a forgotten password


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


class RecoveryEmail(BaseModel):
    """Set or clear the signed-in account's recovery email. The password is asked again, so a device left signed
    in can't be used to take the account over."""
    email: EmailOrBlank
    password: Annotated[str, StringConstraints(max_length=128)]


class ForgotPassword(BaseModel):
    store_code: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=30)]
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=40)]


class ResetPassword(ForgotPassword):
    code: ResetCode
    new_password: Password


class ResetCodeSent(BaseModel):
    detail: str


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
    # Up to 4 letters or digits before the invoice number: "FM" gives FM/25-26/1.
    invoice_prefix: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9]{0,4}$")] = ""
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
    hsn_code: Optional[HsnCode] = None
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
    hsn_code: Optional[str] = None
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
    idempotency_key: Optional[Annotated[str, StringConstraints(min_length=1, max_length=64)]] = None
    payments: List[PaymentIn] = Field(min_length=1, max_length=3)
    # Paying an open order: it is deleted with the bill saved, if nobody changed it since `open_order_version`.
    open_order_id: Optional[int] = None
    open_order_version: Optional[int] = None
    cash_tendered: Optional[Money] = None
    customer_phone: Optional[Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{6,15}$")]] = None
    customer_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]] = None
    # A registered business buying: printed on the tax invoice and reported as B2B in GSTR-1.
    buyer_gstin: Optional[Gstin] = None
    buyer_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]] = None


class OpenOrderIn(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""  # optional table or customer name
    items: List[BillItemIn] = Field(default_factory=list, max_length=500)
    discount_type: Literal["amount", "percent"] = "amount"
    discount_value: float = Field(default=0, ge=0)
    customer_phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(\+?[0-9]{6,15})?$")] = ""
    customer_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    # The browser's Date.getTimezoneOffset(): a new order's number counts within the shop's local day.
    tz_offset: int = Field(default=0, ge=-14 * 60, le=14 * 60)


class OpenOrderUpdate(OpenOrderIn):
    version: int  # the version this device last saw; a newer one on the server means someone else changed it


class OpenOrderLine(BaseModel):
    product_id: int
    name: str
    unit: str
    quantity: float


class OpenOrderOut(BaseModel):
    id: int
    number: int  # the day's order number, 0 for orders from before numbering
    label: str
    title: str  # what to show: "Order #3 · Table 3", "Order #3", or the label of an old order
    items: List[OpenOrderLine]
    discount_type: str
    discount_value: float
    customer_phone: str
    customer_name: str
    total: Optional[int]  # None when it can't be priced, e.g. a product was hidden
    version: int
    created_at: datetime
    updated_at: datetime
    created_by_name: str
    updated_by_name: str


class BillLineOut(BaseModel):
    id: Optional[int] = None  # the bill line, once saved; returns name it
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
    hsn_code: Optional[str] = None
    returned_quantity: float = 0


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


class CreditNoteSummary(BaseModel):
    id: int
    note_no: str
    created_at: datetime
    total: int
    refund_method: PaymentMethod


class BillOut(BillQuote):
    id: int
    number: int  # counts up within the store; this is the bill number customers see
    invoice_no: Optional[str] = None  # the GST invoice number, a series per financial year
    buyer_gstin: Optional[str] = None
    buyer_name: Optional[str] = None
    refunded: int = 0  # paid back on credit notes
    credit_notes: List[CreditNoteSummary] = []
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


# --- Returns (credit notes) ---

class ReturnLineIn(BaseModel):
    bill_item_id: int
    quantity: float = Field(gt=0, le=100_000)


class CreditNoteCreate(BaseModel):
    items: List[ReturnLineIn] = Field(min_length=1, max_length=500)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
    refund_method: PaymentMethod = "cash"
    restock: bool = True  # put the goods back in stock; untick for damaged goods


class CreditNoteLineOut(BaseModel):
    name: str
    unit: str
    hsn_code: Optional[str]
    gst_rate: float
    quantity: float
    amount: int
    tax_amount: int
    restocked: bool


class CreditNoteOut(BaseModel):
    id: int
    note_no: str
    created_at: datetime
    bill_id: int
    bill_number: int
    invoice_no: Optional[str]
    bill_date: datetime
    user_name: str
    reason: str
    refund_method: PaymentMethod
    customer_phone: Optional[str]
    customer_name: Optional[str]
    buyer_gstin: Optional[str]
    buyer_name: Optional[str]
    items: List[CreditNoteLineOut]
    subtotal: int
    round_off: int
    total: int
    tax_total: int
    tax_breakup: List[TaxBreakup]


# --- Cash drawer shifts ---

class ShiftOpen(BaseModel):
    opening_cash: Money = 0


class ShiftClose(BaseModel):
    counted_cash: Money
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class ShiftOut(BaseModel):
    id: int
    user_name: str
    opened_at: datetime
    closed_at: Optional[datetime]
    closed_by_name: Optional[str]
    opening_cash: int
    cash_sales: int  # cash taken on bills, after change given
    upi_sales: int
    card_sales: int
    cash_refunds: int  # cash paid back on credit notes
    cash_collections: int = 0  # khata payments taken in cash
    bills: int
    expected_cash: int  # opening cash + cash sales + cash collections − cash refunds
    counted_cash: Optional[int]
    difference: Optional[int]  # counted − expected: below zero is cash missing
    note: str


# --- Customers ---

class CustomerIn(BaseModel):
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{6,15}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    credit_limit: Optional[Money] = None  # most they may owe on khata; empty: no credit


class CollectPayment(BaseModel):
    amount: Annotated[int, Field(gt=0, le=10_000_000_00)]
    method: CollectMethod = "cash"
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class LedgerEntry(BaseModel):
    id: int
    created_at: datetime
    kind: Literal["sale", "payment", "refund", "adjustment"]
    amount: int
    balance_after: int
    method: Optional[str]
    bill_id: Optional[int]
    bill_number: Optional[int]
    note: str
    user_name: str


class CustomerOut(BaseModel):
    id: int
    phone: str
    name: str
    visits: int
    total_spent: int
    last_visit: Optional[datetime]
    balance: int = 0  # owed on khata
    credit_limit: Optional[int] = None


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
    returns: int = 0  # credit notes in the period
    return_amount: int = 0  # paid back; sales, GST, cost and profit above are after returns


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


# --- GST returns (GSTR-1) ---

class GstRateRow(BaseModel):
    rate: float
    taxable: int
    cgst: int
    sgst: int


class B2bInvoice(BaseModel):
    invoice_no: str
    date: datetime
    buyer_gstin: str
    buyer_name: str
    place_of_supply: str
    value: int
    rates: List[GstRateRow]


class HsnRow(BaseModel):
    supply: Literal["B2B", "B2C"]
    hsn_code: str  # "" when the products had none
    description: str
    uqc: str
    quantity: float
    value: int
    rate: float
    taxable: int
    cgst: int
    sgst: int


class CreditNoteRow(BaseModel):
    note_no: str
    date: datetime
    invoice_no: str
    invoice_date: datetime
    buyer_gstin: Optional[str]
    value: int
    rates: List[GstRateRow]


class DocumentSeries(BaseModel):
    kind: Literal["Invoices for outward supply", "Credit notes"]
    first: str
    last: str
    total: int
    cancelled: int


class GstReport(BaseModel):
    start: str
    end: str
    gstin: str
    store_name: str
    b2b: List[B2bInvoice]
    b2cs: List[GstRateRow]  # B2C supplies by rate, after B2C credit notes
    credit_notes_b2b: List[CreditNoteRow]
    credit_notes_b2c: List[CreditNoteRow]
    hsn: List[HsnRow]
    documents: List[DocumentSeries]
    totals: GstRateRow  # everything in the period, after credit notes; rate is 0
    missing_hsn: List[str]  # products sold without an HSN code


class SetupProgress(BaseModel):
    """What a new store has done so far, for the owner's getting-started checklist."""
    store_details: bool  # address and phone on the receipt
    gstin: bool
    products: int
    hsn_missing: int  # products on sale without an HSN code
    staff: int  # active accounts besides the owner(s)
    bills: int
    recovery_email: bool  # the signed-in owner can reset a forgotten password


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
    email: str = ""


class AdminForgotPassword(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=40)]


class AdminResetPassword(AdminForgotPassword):
    code: ResetCode
    new_password: AdminPassword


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
