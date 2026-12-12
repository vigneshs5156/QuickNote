"""Database tables. Money is stored as integer paise (₹1 = 100) so totals never drift."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base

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


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)  # stored lower-case
    full_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))  # owner | manager | cashier
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    user: Mapped[User] = relationship(lazy="joined")


class StoreSettings(Base):
    __tablename__ = "store_settings"
    id: Mapped[int] = mapped_column(primary_key=True)  # always 1
    name: Mapped[str] = mapped_column(String(120), default="My Supermarket")
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    gstin: Mapped[str] = mapped_column(String(20), default="")
    receipt_footer: Mapped[str] = mapped_column(Text, default="Thank you for shopping with us!")
    round_to_rupee: Mapped[bool] = mapped_column(Boolean, default=True)
    cashier_max_discount_percent: Mapped[float] = mapped_column(Rate, default=5)


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    name_key: Mapped[str] = mapped_column(String(60), unique=True)


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120), unique=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    unit: Mapped[str] = mapped_column(String(8), default="pcs")  # pcs | kg | g | l | ml | pack
    mrp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price: Mapped[int] = mapped_column(Integer)  # selling price incl. GST, paise
    cost: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # purchase cost excl. GST, paise
    gst_rate: Mapped[float] = mapped_column(Rate, default=0)
    track_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    stock: Mapped[float] = mapped_column(Quantity, default=0)
    reorder_level: Mapped[Optional[float]] = mapped_column(Quantity, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None = no photo; bumps on each upload
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)
    category: Mapped[Optional[Category]] = relationship(lazy="joined")


class ProductImage(Base):
    """Product photo, kept in the database so it travels with backups and works on hosts without a disk."""
    __tablename__ = "product_images"
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Bill(Base):
    __tablename__ = "bills"
    id: Mapped[int] = mapped_column(primary_key=True)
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


class BillItem(Base):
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
    bill: Mapped[Bill] = relationship(back_populates="items")


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(8))  # cash | upi | card
    amount: Mapped[int] = mapped_column(Integer)
    reference: Mapped[str] = mapped_column(String(80), default="")
    bill: Mapped[Bill] = relationship(back_populates="payments")


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    change: Mapped[float] = mapped_column(Quantity)
    stock_after: Mapped[float] = mapped_column(Quantity)
    reason: Mapped[str] = mapped_column(String(16))  # opening | sale | void | received | damaged | correction
    note: Mapped[str] = mapped_column(Text, default="")
    bill_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bills.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    user: Mapped[Optional[User]] = relationship(lazy="joined")


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[Optional[User]] = relationship(lazy="joined")


Index("bills_status_created", Bill.status, Bill.created_at)
