"""Owner/manager reports: sales, GST, profit and breakdowns over local dates.

Returns count on the day the goods came back: the credit note's date, not the bill's. Sales, GST, cost, profit,
the trend, payment methods and the GST summary are all after returns. Products, categories and cashiers show what
was sold.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from models import Breakdown, Kpis, ProductSales, Report, TaxBreakup, TrendPoint
from tables import Bill, BillItem, CreditNote, CreditNoteItem, Payment, User

PIECE_UNITS = ("pcs", "pack")


def local_day_bounds(start: date, end: date, tz_offset_minutes: int) -> tuple[datetime, datetime, timedelta]:
    """UTC instants for local midnight at start and after end. tz_offset is JS getTimezoneOffset()."""
    offset = timedelta(minutes=-tz_offset_minutes)

    def to_utc(day: date) -> datetime:
        return datetime(day.year, day.month, day.day, tzinfo=timezone.utc) - offset

    return to_utc(start), to_utc(end + timedelta(days=1)), offset


def _in_range(start_utc: datetime, end_utc: datetime):
    return (Bill.created_at >= start_utc, Bill.created_at < end_utc)


def _kpis(db: Session, start_utc: datetime, end_utc: datetime) -> Kpis:
    paid = (Bill.status == "paid", *_in_range(start_utc, end_utc))
    revenue, tax, cost, bills, discounts = db.execute(
        select(func.coalesce(func.sum(Bill.total), 0), func.coalesce(func.sum(Bill.tax_total), 0),
               func.coalesce(func.sum(Bill.cost_total), 0), func.count(Bill.id), func.coalesce(func.sum(Bill.discount), 0))
        .where(*paid)
    ).one()
    items_sold = db.scalar(
        select(func.coalesce(func.sum(case((BillItem.unit.in_(PIECE_UNITS), BillItem.quantity), else_=1)), 0))
        .join(Bill).where(*paid)
    )
    voids, void_amount = db.execute(
        select(func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0))
        .where(Bill.status == "void", *_in_range(start_utc, end_utc))
    ).one()
    returns, returned, returned_tax, returned_cost = db.execute(
        select(func.count(CreditNote.id), func.coalesce(func.sum(CreditNote.total), 0),
               func.coalesce(func.sum(CreditNote.tax_total), 0), func.coalesce(func.sum(CreditNote.cost_total), 0))
        .where(CreditNote.created_at >= start_utc, CreditNote.created_at < end_utc)
    ).one()
    gross = int(revenue)
    revenue, tax, cost = gross - int(returned), int(tax) - int(returned_tax), int(cost) - int(returned_cost)
    net_sales = revenue - tax
    profit = net_sales - cost
    return Kpis(
        revenue=revenue, net_sales=net_sales, tax=tax, cost=cost, profit=profit,
        margin=round(profit / net_sales * 100, 1) if net_sales else 0.0,
        bills=bills, items_sold=float(items_sold or 0), avg_bill=round(gross / bills, 2) if bills else 0.0,
        discounts=int(discounts), voids=voids, void_amount=int(void_amount), returns=returns, return_amount=int(returned),
    )


def build_report(db: Session, start: date, end: date, tz_offset_minutes: int) -> Report:
    start_utc, end_utc, offset = local_day_bounds(start, end, tz_offset_minutes)
    days = (end - start).days + 1
    prev_start, _, _ = local_day_bounds(start - timedelta(days=days), start, tz_offset_minutes)
    paid = (Bill.status == "paid", *_in_range(start_utc, end_utc))

    by_hour = days == 1
    keys = [f"{h:02d}" for h in range(24)] if by_hour else [(start + timedelta(days=i)).isoformat() for i in range(days)]
    trend = {key: TrendPoint(key=key, revenue=0, profit=0, bills=0) for key in keys}
    hourly = {f"{h:02d}": TrendPoint(key=f"{h:02d}", revenue=0, profit=0, bills=0) for h in range(24)}
    # Bucketing by local time is done here rather than in SQL, which differs between SQLite and PostgreSQL.
    for created_at, total, tax, cost in db.execute(select(Bill.created_at, Bill.total, Bill.tax_total, Bill.cost_total).where(*paid)):
        local = created_at + offset
        profit = total - tax - cost
        for point in (trend[local.strftime("%H") if by_hour else local.date().isoformat()], hourly[local.strftime("%H")]):
            point.revenue += total
            point.profit += profit
            point.bills += 1
    in_period = (CreditNote.created_at >= start_utc, CreditNote.created_at < end_utc)
    for created_at, total, tax, cost in db.execute(
        select(CreditNote.created_at, CreditNote.total, CreditNote.tax_total, CreditNote.cost_total).where(*in_period)
    ):
        local = created_at + offset
        for point in (trend[local.strftime("%H") if by_hour else local.date().isoformat()], hourly[local.strftime("%H")]):
            point.revenue -= total
            point.profit -= total - tax - cost

    net = BillItem.line_total - BillItem.discount_share - BillItem.tax_amount
    line_cost = func.coalesce(BillItem.unit_cost * BillItem.quantity, 0)
    missing = func.sum(case((BillItem.unit_cost.is_(None), 1), else_=0))
    top = db.execute(
        select(BillItem.name, func.max(BillItem.unit), func.sum(BillItem.quantity),
               func.sum(BillItem.line_total - BillItem.discount_share), func.sum(net), func.sum(line_cost), missing)
        .join(Bill).where(*paid).group_by(BillItem.name)
        .order_by(func.sum(BillItem.line_total - BillItem.discount_share).desc()).limit(25)
    ).all()
    top_products = []
    for name, unit, quantity, revenue, net_sales, cost, missing_count in top:
        profit = int(net_sales) - round(float(cost))
        top_products.append(ProductSales(
            name=name, unit=unit, quantity=float(quantity), revenue=int(revenue), profit=profit,
            margin=round(profit / int(net_sales) * 100, 1) if net_sales else 0.0, cost_known=not missing_count,
        ))
    missing_names = db.scalars(
        select(BillItem.name).join(Bill).where(*paid, BillItem.unit_cost.is_(None)).distinct().order_by(BillItem.name)
    ).all()

    categories = [
        Breakdown(name=name or "Uncategorised", revenue=int(revenue), bills=bills, profit=int(net_sales) - round(float(cost)))
        for name, revenue, bills, net_sales, cost in db.execute(
            select(BillItem.category_name, func.sum(BillItem.line_total - BillItem.discount_share),
                   func.count(func.distinct(BillItem.bill_id)), func.sum(net), func.sum(line_cost))
            .join(Bill).where(*paid).group_by(BillItem.category_name)
            .order_by(func.sum(BillItem.line_total - BillItem.discount_share).desc())
        )
    ]
    payments = [
        Breakdown(name=method, revenue=int(amount), bills=count)
        for method, amount, count in db.execute(
            select(Payment.method, func.sum(Payment.amount), func.count(func.distinct(Payment.bill_id)))
            .join(Bill).where(*paid).group_by(Payment.method).order_by(func.sum(Payment.amount).desc())
        )
    ]
    refunds = dict(db.execute(
        select(CreditNote.refund_method, func.sum(CreditNote.total)).where(*in_period).group_by(CreditNote.refund_method)
    ).all())
    for method, amount in refunds.items():
        row = next((p for p in payments if p.name == method), None)
        if row is None:
            payments.append(Breakdown(name=method, revenue=-int(amount), bills=0))
        else:
            row.revenue -= int(amount)
    cashiers = [
        Breakdown(name=name or "Unknown", revenue=int(revenue), bills=count)
        for name, revenue, count in db.execute(
            select(User.full_name, func.sum(Bill.total), func.count(Bill.id))
            .select_from(Bill).outerjoin(User, Bill.cashier_id == User.id).where(*paid)
            .group_by(User.full_name).order_by(func.sum(Bill.total).desc())
        )
    ]
    gst: dict[float, list[int]] = defaultdict(lambda: [0, 0])
    for rate, taxable, tax in db.execute(
        select(BillItem.gst_rate, func.sum(net), func.sum(BillItem.tax_amount)).join(Bill).where(*paid).group_by(BillItem.gst_rate)
    ):
        gst[float(rate)][0] += int(taxable)
        gst[float(rate)][1] += int(tax)
    for rate, amount, tax in db.execute(
        select(CreditNoteItem.gst_rate, func.sum(CreditNoteItem.amount), func.sum(CreditNoteItem.tax_amount))
        .join(CreditNote).where(*in_period).group_by(CreditNoteItem.gst_rate)
    ):
        gst[float(rate)][0] -= int(amount) - int(tax)
        gst[float(rate)][1] -= int(tax)

    return Report(
        start=start.isoformat(), end=end.isoformat(), granularity="hour" if by_hour else "day",
        kpis=_kpis(db, start_utc, end_utc), previous=_kpis(db, prev_start, start_utc),
        trend=list(trend.values()), hourly=list(hourly.values()), top_products=top_products,
        categories=categories, payments=payments, cashiers=cashiers,
        gst=[TaxBreakup(rate=rate, taxable=v[0], tax=v[1]) for rate, v in sorted(gst.items())],
        items_missing_cost=list(missing_names),
    )
