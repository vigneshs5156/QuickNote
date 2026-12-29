"""Plans, trials, paid periods and plan limits.

A store has the plan it chose while it is paid up (paid_until ahead) or on trial (trial_ends_at ahead).
For GRACE_DAYS after a paid period ends it keeps the plan, with reminders. After that it is on Free: nothing
stops working, but it can't add staff or products beyond Free's limits. The billing counter never stops.
"""

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from tables import Plan, Product, Store, SubscriptionPayment, User
from tenancy import store_id_of

PERIOD_DAYS = {"monthly": 30, "yearly": 365}
GRACE_DAYS = 5
REMIND_DAYS = 7  # start reminding the owner this many days before the plan ends
INDIA = ZoneInfo("Asia/Kolkata")


def trial_days() -> int:
    return int(os.getenv("TRIAL_DAYS", "14"))


def trial_plan_code() -> str:
    return os.getenv("TRIAL_PLAN", "pro")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def end_of_day_in_india(day: date) -> datetime:
    """'Active until 31 March' means until midnight in India at the end of that day."""
    return datetime.combine(day + timedelta(days=1), time(), tzinfo=INDIA).astimezone(timezone.utc)


def price(plan: Plan, period: str) -> int:
    return plan.yearly_price if period == "yearly" else plan.monthly_price


def free_plan(db: Session) -> Plan:
    plan = db.scalar(select(Plan).where(Plan.code == "free"))
    if plan is None:
        raise RuntimeError("The Free plan is missing from the plans table.")
    return plan


@dataclass
class Standing:
    plan: Plan
    state: str  # trial | paid | grace | free
    ends_at: datetime | None  # when the current state ends (None on Free)

    @property
    def days_left(self) -> int | None:
        if self.ends_at is None:
            return None
        return max(0, (self.ends_at - _now()).days)


def standing(db: Session, store: Store, now: datetime | None = None) -> Standing:
    now = now or _now()
    if store.plan is not None and store.paid_until is not None:
        if store.paid_until > now:
            return Standing(store.plan, "paid", store.paid_until)
        if store.paid_until + timedelta(days=GRACE_DAYS) > now:
            return Standing(store.plan, "grace", store.paid_until + timedelta(days=GRACE_DAYS))
    if store.plan is not None and store.trial_ends_at is not None and store.trial_ends_at > now:
        return Standing(store.plan, "trial", store.trial_ends_at)
    return Standing(free_plan(db), "free", None)


def start_trial(db: Session, store: Store) -> None:
    plan = db.scalar(select(Plan).where(Plan.code == trial_plan_code()))
    if plan is not None and trial_days() > 0:
        store.plan, store.trial_ends_at = plan, _now() + timedelta(days=trial_days())


def lock_subscription(db: Session, store_id: int) -> Store:
    """Serialize every plan change for one store and reload its current subscription."""
    db.execute(update(Store).where(Store.id == store_id).values(next_bill_number=Store.next_bill_number))
    return db.get(Store, store_id, populate_existing=True)


def apply_payment(db: Session, store: Store, payment: SubscriptionPayment) -> None:
    """Mark a payment paid and move the store's paid-until date on.

    Paying again for the plan you have adds the period to the end of it. Switching plans starts the new one
    now, and the unused part of the old paid period is turned into extra days at the new plan's price.
    """
    if payment.status == "paid":
        return
    now = _now()
    current = standing(db, store, now)
    days = timedelta(days=PERIOD_DAYS[payment.billing_period])
    if current.state == "paid" and store.plan_id == payment.plan.id:
        start = store.paid_until
        end = start + days
    else:
        start = now
        end = now + days
        if current.state == "paid":
            old_daily = price(current.plan, store.billing_period) / PERIOD_DAYS[store.billing_period]
            new_daily = price(payment.plan, payment.billing_period) / PERIOD_DAYS[payment.billing_period]
            if new_daily > 0:
                end += (store.paid_until - now) * (old_daily / new_daily)
    store.plan, store.billing_period, store.paid_until = payment.plan, payment.billing_period, end
    payment.status, payment.paid_at, payment.period_start, payment.period_end = "paid", now, start, end


# ── Limits ──────────────────────────────────────────────────────────────────

def current_plan(db: Session) -> Plan:
    return standing(db, db.get(Store, store_id_of(db))).plan


def _limit_reached(plan: Plan, what: str, limit: int) -> HTTPException:
    return HTTPException(status_code=402, detail=f"The {plan.name} plan allows {limit} {what}. "
                                                 "Choose a bigger plan under Plan & billing to add more.")


def check_room_for_user(db: Session) -> None:
    plan = current_plan(db)
    if plan.max_users is not None:
        active = db.scalar(select(func.count(User.id)).where(User.active.is_(True)))
        if active >= plan.max_users:
            raise _limit_reached(plan, "staff account" if plan.max_users == 1 else "staff accounts", plan.max_users)


def check_room_for_product(db: Session) -> None:
    plan = current_plan(db)
    if plan.max_products is not None:
        on_sale = db.scalar(select(func.count(Product.id)).where(Product.active.is_(True)))
        if on_sale >= plan.max_products:
            raise _limit_reached(plan, "products on sale", plan.max_products)


def check_voice_entry(db: Session) -> None:
    plan = current_plan(db)
    if not plan.voice_entry:
        raise HTTPException(status_code=402, detail=f"Voice entry isn't part of the {plan.name} plan. "
                                                    "Choose a bigger plan under Plan & billing, or scan and search instead.")
