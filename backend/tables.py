"""Database tables. Money is stored as integer paise (₹1 = 100) so totals never drift."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, TypeDecorator, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from tenancy import StoreScoped

Quantity = Numeric(12, 3, asdecimal=False)
Rate = Numeric(5, 2, asdecimal=False)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TZDateTime(TypeDecorator):
    """UTC timestamps that come back timezone-aware on both SQLite and PostgreSQL."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Timestamps must be timezone-aware")
        value = value.astimezone(timezone.utc)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Plan(Base):
    """What a store pays for, and what it gets. Edited by platform admins. Prices include GST, in paise."""
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # "free" is what stores fall back to
    name: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text, default="")
    monthly_price: Mapped[int] = mapped_column(Integer, default=0)
    yearly_price: Mapped[int] = mapped_column(Integer, default=0)
    max_users: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # active staff accounts; None = no limit
    max_products: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # products on sale; None = no limit
    voice_entry: Mapped[bool] = mapped_column(Boolean, default=True)
    offered: Mapped[bool] = mapped_column(Boolean, default=True)  # shown to stores choosing a plan
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Store(Base):
    """One shop: a customer of the service. Everything else belongs to a store."""
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)  # typed at sign-in, lower-case
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | suspended
    status_reason: Mapped[str] = mapped_column(Text, default="")  # why it was suspended; shown to admins only
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")  # platform admins' private notes
    next_bill_number: Mapped[int] = mapped_column(Integer, default=1)
    # Open orders are numbered 1, 2, 3… each day: order_day is the shop's local date the count belongs to.
    order_day: Mapped[str] = mapped_column(String(10), default="")  # "2026-12-29"
    next_order_number: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    # Subscription. While paid_until (or else trial_ends_at) is ahead, the store has `plan`; afterwards, Free.
    plan_id: Mapped[Optional[int]] = mapped_column(ForeignKey("plans.id"), nullable=True)
    billing_period: Mapped[str] = mapped_column(String(8), default="monthly")  # monthly | yearly
    paid_until: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    trial_ends_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    plan: Mapped[Optional[Plan]] = relationship(lazy="joined")


class PlatformAdmin(Base):
    """Runs the service: sees every store, suspends and reactivates them. Created with manage.py, not on the web."""
    __tablename__ = "platform_admins"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    full_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(254), default="")  # for password reset codes; set with manage.py
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("platform_admins.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    admin: Mapped[PlatformAdmin] = relationship(lazy="joined")


class AdminAuditLog(Base):
    """What platform admins did. Kept apart from the stores' own activity logs."""
    __tablename__ = "admin_audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_admins.id", ondelete="SET NULL"), nullable=True)
    store_id: Mapped[Optional[int]] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    admin: Mapped[Optional[PlatformAdmin]] = relationship(lazy="joined")
    store: Mapped[Optional[Store]] = relationship(lazy="joined")


class User(StoreScoped, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("store_id", "username", name="uq_users_store_username"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40))  # stored lower-case, unique within the store
    full_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))  # owner | manager | cashier
    email: Mapped[str] = mapped_column(String(254), default="")  # owners: where password reset codes go
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    user: Mapped[User] = relationship(lazy="joined")


class PasswordReset(Base):
    """A one-time code emailed to reset a forgotten password. Only the newest code for an account counts; it is
    deleted once used. Not store-scoped: it is looked up before anyone is signed in."""
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_kind: Mapped[str] = mapped_column(String(8))  # user | admin
    account_id: Mapped[int] = mapped_column(Integer)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)  # wrong codes typed
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    __table_args__ = (Index("ix_password_resets_account", "account_kind", "account_id"),)


class StoreSettings(StoreScoped, Base):
    __tablename__ = "store_settings"
    __table_args__ = (UniqueConstraint("store_id", name="uq_store_settings_store"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="My Supermarket")
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    gstin: Mapped[str] = mapped_column(String(20), default="")
    receipt_footer: Mapped[str] = mapped_column(Text, default="Thank you for shopping with us!")
    round_to_rupee: Mapped[bool] = mapped_column(Boolean, default=True)
    invoice_prefix: Mapped[str] = mapped_column(String(4), default="")  # e.g. "FM" → invoices FM/25-26/1, FM/25-26/2…
    cashier_max_discount_percent: Mapped[float] = mapped_column(Rate, default=5)


class Category(StoreScoped, Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("store_id", "name_key", name="uq_categories_store_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    name_key: Mapped[str] = mapped_column(String(60))


class Product(StoreScoped, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("store_id", "name_key", name="uq_products_store_name"),
        UniqueConstraint("store_id", "barcode", name="uq_products_store_barcode"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120))
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    unit: Mapped[str] = mapped_column(String(8), default="pcs")  # pcs | kg | g | l | ml | pack
    mrp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price: Mapped[int] = mapped_column(Integer)  # selling price incl. GST, paise
    cost: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # purchase cost excl. GST, paise
    gst_rate: Mapped[float] = mapped_column(Rate, default=0)
    hsn_code: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # HSN (goods) or SAC code, 4–8 digits
    track_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    stock: Mapped[float] = mapped_column(Quantity, default=0)
    reorder_level: Mapped[Optional[float]] = mapped_column(Quantity, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None = no photo; bumps on each upload
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)
    category: Mapped[Optional[Category]] = relationship(lazy="joined")


class ProductImage(Base):
    """Product photo, kept in the database so it travels with backups and works on hosts without a disk.
    Reached only through its product, or by the public photo URL, so it carries no store of its own."""
    __tablename__ = "product_images"
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Customer(StoreScoped, Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("store_id", "phone", name="uq_customers_store_phone"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    # Khata (credit): what the customer owes now, and the most the owner lets them owe. None: no credit.
    balance: Mapped[int] = mapped_column(Integer, default=0)
    credit_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class CustomerLedger(StoreScoped, Base):
    """Every change to what a customer owes: bills on credit, payments collected, refunds to the account."""
    __tablename__ = "customer_ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(12))  # sale | payment | refund | adjustment
    amount: Mapped[int] = mapped_column(Integer)  # added to what they owe; payments and refunds are negative
    balance_after: Mapped[int] = mapped_column(Integer)
    method: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)  # how a payment was made
    bill_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bills.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    user: Mapped[Optional["User"]] = relationship(lazy="joined")


class Bill(StoreScoped, Base):
    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("store_id", "number", name="uq_bills_store_number"),
                      UniqueConstraint("store_id", "idempotency_key", name="uq_bills_store_idempotency"))
    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    number: Mapped[int] = mapped_column(Integer)  # 1, 2, 3… within the store; printed on the receipt
    # GST invoice number: a series per financial year, e.g. "FM/25-26/42". At most 16 characters, as GST rules ask.
    invoice_no: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    buyer_gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)  # a registered business buying (B2B)
    buyer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    refunded: Mapped[int] = mapped_column(Integer, default=0)  # paid back on credit notes so far
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    cashier_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    subtotal: Mapped[int] = mapped_column(Integer)  # sum of lines before bill discount
    discount: Mapped[int] = mapped_column(Integer, default=0)
    round_off: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)  # what the customer pays
    tax_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_missing: Mapped[bool] = mapped_column(Boolean, default=False)
    cash_tendered: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    change_due: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(8), default="paid", index=True)  # paid | void
    void_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    voided_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)

    cashier: Mapped[Optional[User]] = relationship(foreign_keys=[cashier_id], lazy="joined")
    voided_by: Mapped[Optional[User]] = relationship(foreign_keys=[voided_by_id], lazy="joined")
    customer: Mapped[Optional[Customer]] = relationship(lazy="joined")
    items: Mapped[list["BillItem"]] = relationship(back_populates="bill", cascade="all, delete-orphan", order_by="BillItem.id", lazy="selectin")
    payments: Mapped[list["Payment"]] = relationship(back_populates="bill", cascade="all, delete-orphan", order_by="Payment.id", lazy="selectin")
    credit_notes: Mapped[list["CreditNote"]] = relationship(back_populates="bill", order_by="CreditNote.id", lazy="selectin")


class BillItem(StoreScoped, Base):
    __tablename__ = "bill_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    # Snapshot of the product at the time of sale, so later edits never change old bills.
    name: Mapped[str] = mapped_column(String(120))
    category_name: Mapped[str] = mapped_column(String(60), default="")
    unit: Mapped[str] = mapped_column(String(8), default="pcs")
    quantity: Mapped[float] = mapped_column(Quantity)
    unit_price: Mapped[int] = mapped_column(Integer)
    mrp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_total: Mapped[int] = mapped_column(Integer)  # quantity × unit price
    discount_share: Mapped[int] = mapped_column(Integer, default=0)  # this line's part of the bill discount
    gst_rate: Mapped[float] = mapped_column(Rate, default=0)
    tax_amount: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    hsn_code: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    returned_quantity: Mapped[float] = mapped_column(Quantity, default=0)  # taken back on credit notes so far
    bill: Mapped[Bill] = relationship(back_populates="items")


class OpenOrder(StoreScoped, Base):
    """An order that isn't paid yet: a table or customer at a food shop who keeps ordering and pays when they leave.
    Any device in the store can add to it. Paying it makes a normal bill and deletes the order in the same
    transaction. Holds only product ids and quantities: prices come from the product list when it is paid."""
    __tablename__ = "open_orders"
    __table_args__ = (UniqueConstraint("store_id", "label_key", name="uq_open_orders_store_label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, default=0)  # the day's order number; 0 for orders from before numbering
    order_day: Mapped[str] = mapped_column(String(10), default="")  # the shop's local date the number belongs to
    label: Mapped[str] = mapped_column(String(40), default="")  # optional: "Table 3", "Ravi"
    # Lower-case label, so two "Table 3" orders can't be open at once. NULL when there is no label: NULLs never clash.
    label_key: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    items: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{"product_id": 1, "quantity": 2}]
    discount_type: Mapped[str] = mapped_column(String(8), default="amount")
    discount_value: Mapped[float] = mapped_column(Numeric(12, 2, asdecimal=False), default=0)
    customer_phone: Mapped[str] = mapped_column(String(20), default="")
    customer_name: Mapped[str] = mapped_column(String(80), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)  # goes up on each save, so stale devices can't overwrite
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[Optional[User]] = relationship(foreign_keys=[created_by_id], lazy="joined")
    updated_by: Mapped[Optional[User]] = relationship(foreign_keys=[updated_by_id], lazy="joined")


class Payment(StoreScoped, Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(8))  # cash | upi | card | credit (on the customer's khata)
    amount: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str] = mapped_column(String(80), default="")
    bill: Mapped[Bill] = relationship(back_populates="payments")


class StockMovement(StoreScoped, Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    change: Mapped[float] = mapped_column(Quantity)
    stock_after: Mapped[float] = mapped_column(Quantity)
    reason: Mapped[str] = mapped_column(String(16))  # opening | sale | void | return | received | damaged | correction
    note: Mapped[str] = mapped_column(Text, default="")
    bill_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bills.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    user: Mapped[Optional[User]] = relationship(lazy="joined")
    bill: Mapped[Optional[Bill]] = relationship(lazy="joined")


class DocumentCounter(StoreScoped, Base):
    """The next number of a document series in one financial year: invoices and credit notes restart each April."""
    __tablename__ = "document_counters"
    __table_args__ = (UniqueConstraint("store_id", "kind", "fiscal_year", name="uq_document_counters"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # invoice | credit_note
    fiscal_year: Mapped[str] = mapped_column(String(5))  # "25-26"
    next_number: Mapped[int] = mapped_column(Integer, default=1)


class CreditNote(StoreScoped, Base):
    """Goods taken back against a paid bill, and the money paid back. The bill itself never changes."""
    __tablename__ = "credit_notes"
    __table_args__ = (UniqueConstraint("store_id", "note_no", name="uq_credit_notes_store_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    note_no: Mapped[str] = mapped_column(String(16))  # "CN/25-26/3"
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    refund_method: Mapped[str] = mapped_column(String(8))  # cash | upi | card
    subtotal: Mapped[int] = mapped_column(Integer)  # sum of the lines
    round_off: Mapped[int] = mapped_column(Integer, default=0)  # the bill's round-off, given back on the last return
    total: Mapped[int] = mapped_column(Integer)  # paid back
    tax_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_total: Mapped[int] = mapped_column(Integer, default=0)
    bill: Mapped[Bill] = relationship(back_populates="credit_notes")
    user: Mapped[Optional[User]] = relationship(lazy="joined")
    items: Mapped[list["CreditNoteItem"]] = relationship(back_populates="credit_note", cascade="all, delete-orphan", order_by="CreditNoteItem.id", lazy="selectin")


class CreditNoteItem(StoreScoped, Base):
    __tablename__ = "credit_note_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    credit_note_id: Mapped[int] = mapped_column(ForeignKey("credit_notes.id", ondelete="CASCADE"), index=True)
    bill_item_id: Mapped[int] = mapped_column(ForeignKey("bill_items.id"), index=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    # Copied from the bill line, like the bill line copies the product.
    name: Mapped[str] = mapped_column(String(120))
    category_name: Mapped[str] = mapped_column(String(60), default="")
    unit: Mapped[str] = mapped_column(String(8), default="pcs")
    hsn_code: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    gst_rate: Mapped[float] = mapped_column(Rate, default=0)
    quantity: Mapped[float] = mapped_column(Quantity)
    amount: Mapped[int] = mapped_column(Integer)  # paid back for this line, incl. GST
    tax_amount: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    restocked: Mapped[bool] = mapped_column(Boolean, default=True)  # False: damaged, not put back on the shelf
    credit_note: Mapped[CreditNote] = relationship(back_populates="items")


class Shift(StoreScoped, Base):
    """A cashier's turn at the drawer: the cash it started with, and at the end what was counted against what the
    bills say should be there."""
    __tablename__ = "shifts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    opened_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    opening_cash: Mapped[int] = mapped_column(Integer, default=0)
    closed_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    closed_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    expected_cash: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # set at close
    counted_cash: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cash_sales: Mapped[int] = mapped_column(Integer, default=0)  # the figures at close, kept as they were
    upi_sales: Mapped[int] = mapped_column(Integer, default=0)
    card_sales: Mapped[int] = mapped_column(Integer, default=0)
    cash_refunds: Mapped[int] = mapped_column(Integer, default=0)
    cash_collections: Mapped[int] = mapped_column(Integer, default=0)  # khata payments taken in cash
    bills: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="joined")
    closed_by: Mapped[Optional[User]] = relationship(foreign_keys=[closed_by_id], lazy="joined")


class SubscriptionPayment(StoreScoped, Base):
    """A store paying for its plan: online through Razorpay, or recorded by an admin (cash, bank, UPI)."""
    __tablename__ = "subscription_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    billing_period: Mapped[str] = mapped_column(String(8))  # monthly | yearly
    amount: Mapped[int] = mapped_column(Integer)  # paise, incl. GST
    method: Mapped[str] = mapped_column(String(16))  # online | cash | bank | upi | cheque
    status: Mapped[str] = mapped_column(String(8), default="created", index=True)  # created | paid | failed
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reference: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    period_start: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    period_end: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    recorded_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_admins.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(TZDateTime(), nullable=True)
    plan: Mapped[Plan] = relationship(lazy="joined")
    recorded_by: Mapped[Optional["PlatformAdmin"]] = relationship(lazy="joined")


class AuditLog(StoreScoped, Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[Optional[User]] = relationship(lazy="joined")


Index("bills_store_status_created", Bill.store_id, Bill.status, Bill.created_at)
