"""Khata: customers buying on credit and paying later. Every change goes through change_balance, which updates
the balance in SQL (so two counters can't lose an update) and writes a ledger row."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from tables import Customer, CustomerLedger, User


def _rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def change_balance(db: Session, customer: Customer, amount: int, kind: str, user: User | None,
                   bill_id: int | None = None, method: str | None = None, note: str = "") -> None:
    customer.balance = Customer.balance + amount
    db.flush()
    db.refresh(customer, ["balance"])
    db.add(CustomerLedger(customer_id=customer.id, kind=kind, amount=amount, balance_after=customer.balance,
                          method=method, bill_id=bill_id, note=note, user_id=user.id if user else None))


def put_on_credit(db: Session, customer: Customer | None, amount: int, user: User, bill_id: int) -> None:
    """Add a bill's credit part to what the customer owes, within their limit. Raising rolls the bill back."""
    if customer is None:
        raise HTTPException(status_code=400, detail="Enter the customer's phone number to put a bill on credit.")
    label = customer.name or customer.phone
    if customer.id is None or customer.credit_limit is None:
        raise HTTPException(status_code=400, detail=f"{label} isn't allowed credit yet. A manager can set a credit limit on the Customers page.")
    change_balance(db, customer, amount, "sale", user, bill_id=bill_id)
    if customer.balance > customer.credit_limit:
        owed = customer.balance - amount
        raise HTTPException(status_code=400, detail=f"Over {label}'s credit limit: they owe {_rupees(owed)} and the limit is {_rupees(customer.credit_limit)}.")
