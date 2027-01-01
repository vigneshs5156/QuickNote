"""A store's plan and paying for it online. The owner chooses; Razorpay takes the money."""

import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import get_db
from models import CheckoutOut, CheckoutRequest, PaymentConfirmation, PlanOut, SubscriptionOut, SubscriptionPaymentOut, Usage
from services import razorpay
from services.catalog import get_settings
from services.security import audit, require_role
from services.subscriptions import GRACE_DAYS, PERIOD_DAYS, apply_payment, lock_subscription, price, standing
from tables import AuditLog, Plan, Product, Store, SubscriptionPayment, User
from tenancy import all_stores, store_id_of

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["subscription"])


def plan_out(plan: Plan, stores: int = 0) -> PlanOut:
    return PlanOut(id=plan.id, code=plan.code, name=plan.name, description=plan.description,
                   monthly_price=plan.monthly_price, yearly_price=plan.yearly_price, max_users=plan.max_users,
                   max_products=plan.max_products, voice_entry=plan.voice_entry, offered=plan.offered,
                   sort_order=plan.sort_order, stores=stores)


def payment_out(payment: SubscriptionPayment) -> SubscriptionPaymentOut:
    return SubscriptionPaymentOut(
        id=payment.id, created_at=payment.created_at, paid_at=payment.paid_at, plan_name=payment.plan.name,
        billing_period=payment.billing_period, amount=payment.amount, method=payment.method, status=payment.status,
        reference=payment.reference or payment.provider_payment_id or "", period_start=payment.period_start,
        period_end=payment.period_end, recorded_by=payment.recorded_by.full_name if payment.recorded_by else None,
    )


def _subscription(db: Session) -> SubscriptionOut:
    store = db.get(Store, store_id_of(db))
    now = standing(db, store)
    plans = db.scalars(select(Plan).where(Plan.offered.is_(True)).order_by(Plan.sort_order, Plan.id)).all()
    payments = db.scalars(select(SubscriptionPayment).where(SubscriptionPayment.status == "paid")
                          .order_by(SubscriptionPayment.id.desc()).limit(50))
    return SubscriptionOut(
        plan=plan_out(now.plan), state=now.state, ends_at=now.ends_at, days_left=now.days_left,
        billing_period=store.billing_period, grace_days=GRACE_DAYS,
        usage=Usage(users=db.scalar(select(func.count(User.id)).where(User.active.is_(True))),
                    products=db.scalar(select(func.count(Product.id)).where(Product.active.is_(True)))),
        plans=[plan_out(plan) for plan in plans], payments=[payment_out(p) for p in payments],
        online_payments=razorpay.configured(),
    )


@router.get("/subscription", response_model=SubscriptionOut)
def my_subscription(_: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    return _subscription(db)


@router.post("/subscription/checkout", response_model=CheckoutOut)
def checkout(payload: CheckoutRequest, owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    """Start paying for a plan. The browser then opens Razorpay's checkout with this order."""
    if not razorpay.configured():
        raise HTTPException(status_code=503, detail="Online payment isn't set up yet. Please contact support to pay.")
    plan = db.get(Plan, payload.plan_id)
    if plan is None or not plan.offered:
        raise HTTPException(status_code=400, detail="That plan isn't available.")
    amount = price(plan, payload.billing_period)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="That plan is free; there is nothing to pay.")
    store = db.get(Store, store_id_of(db))
    settings = get_settings(db)
    try:
        order_id = razorpay.create_order(amount, receipt=f"{store.code}-{plan.code}-{payload.billing_period}",
                                         notes={"store_id": store.id, "store_code": store.code, "plan": plan.code,
                                                "period": payload.billing_period})
    except razorpay.PaymentProviderError as error:
        logger.error("Razorpay order failed: %s", error)
        raise HTTPException(status_code=502, detail="The payment service didn't answer. Please try again in a minute.") from error
    db.add(SubscriptionPayment(plan=plan, billing_period=payload.billing_period, amount=amount, method="online",
                               status="created", provider_order_id=order_id, created_by_id=owner.id))
    db.commit()
    days = PERIOD_DAYS[payload.billing_period]
    return CheckoutOut(key_id=razorpay.key_id(), order_id=order_id, amount=amount, store_name=settings.name,
                       description=f"QuickNote {plan.name}, {'1 year' if days == 365 else '1 month'}",
                       owner_name=owner.full_name, phone=settings.phone)


@router.post("/subscription/confirm", response_model=SubscriptionOut)
def confirm_payment(payload: PaymentConfirmation, owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    """Razorpay's checkout calls back with a signed payment id. Check the signature, then extend the plan."""
    payment = db.scalar(select(SubscriptionPayment).where(SubscriptionPayment.provider_order_id == payload.razorpay_order_id))
    if payment is None:
        raise HTTPException(status_code=404, detail="No such payment.")
    if not razorpay.payment_signature_valid(payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature):
        raise HTTPException(status_code=400, detail="The payment could not be verified. If money was taken, contact support.")
    store = lock_subscription(db, payment.store_id)
    db.refresh(payment)
    if payment.status != "paid":
        payment.provider_payment_id = payload.razorpay_payment_id
        apply_payment(db, store, payment)
        audit(db, owner, "subscription.paid", plan=payment.plan.name, period=payment.billing_period, total=payment.amount)
    db.commit()
    return _subscription(db)


async def _verified_webhook(request: Request, x_razorpay_signature: str = Header(default="")) -> dict:
    body = await request.body()
    if not razorpay.webhook_signature_valid(body, x_razorpay_signature):
        raise HTTPException(status_code=400, detail="Bad signature.")
    return json.loads(body)


@router.post("/payments/razorpay/webhook", include_in_schema=False)
def razorpay_webhook(event: dict = Depends(_verified_webhook), db: Session = Depends(get_db)):
    """Razorpay tells us about captured payments, so one counts even if the owner closed the browser."""
    entity = event.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = entity.get("order_id")
    if event.get("event") not in ("payment.captured", "order.paid") or not order_id:
        return {"status": "ignored"}
    with all_stores(db):
        payment = db.scalar(select(SubscriptionPayment).where(SubscriptionPayment.provider_order_id == order_id))
        if payment is None:
            return {"status": "unknown order"}
        store = lock_subscription(db, payment.store_id)
        db.refresh(payment)
        if payment.status != "paid":
            if entity.get("amount") != payment.amount:
                logger.error("Razorpay webhook: order %s paid %s, expected %s", order_id, entity.get("amount"), payment.amount)
                db.rollback()
                return {"status": "amount mismatch"}
            payment.provider_payment_id = entity.get("id")
            apply_payment(db, store, payment)
            db.add(AuditLog(store_id=payment.store_id, action="subscription.paid", detail=json.dumps(
                {"plan": payment.plan.name, "period": payment.billing_period, "total": payment.amount, "via": "Razorpay"})))
            logger.info("Payment for store %s confirmed by webhook (order %s)", payment.store_id, order_id)
        db.commit()
    return {"status": "ok"}
