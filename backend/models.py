"""Pydantic request/response schemas. All money values are integer paise (₹1 = 100)."""

from datetime import datetime
from typing import Annotated, List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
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
    needs_setup: bool
    store_name: str


class SetupRequest(BaseModel):
    store_name: Text120
    full_name: Text80
    username: Username
    password: Password


class LoginRequest(BaseModel):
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
    pass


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


class VoidRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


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
