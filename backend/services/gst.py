"""GST rules: financial years, invoice and credit note numbers, GSTIN checks and unit codes for returns."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from tables import DocumentCounter

# Indian Standard Time. GST periods and financial years follow it, wherever the server runs.
IST = timezone(timedelta(hours=5, minutes=30))

# GST's Unique Quantity Codes for the units the app sells in (GSTR-1, HSN summary).
UQC = {"pcs": "NOS", "pack": "PAC", "kg": "KGS", "g": "GMS", "l": "LTR", "ml": "MLT"}

GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_PATTERN = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}


def fiscal_year(moment: datetime | None = None) -> str:
    """'25-26' for 1 April 2025 to 31 March 2026, in Indian time."""
    local = (moment or datetime.now(timezone.utc)).astimezone(IST)
    start = local.year if local.month >= 4 else local.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def take_document_number(db: Session, kind: str, year: str) -> int:
    """The next number in a store's series for this financial year. Call it only while holding the store row's
    lock (taking the bill number does), so two counters never get the same number."""
    counter = db.scalar(select(DocumentCounter).where(DocumentCounter.kind == kind, DocumentCounter.fiscal_year == year))
    if counter is None:
        counter = DocumentCounter(kind=kind, fiscal_year=year, next_number=1)
        db.add(counter)
    number = counter.next_number
    counter.next_number = number + 1
    db.flush()
    return number


def invoice_number(prefix: str, year: str, number: int) -> str:
    """'FM/25-26/42', or '25-26/42' without a prefix. GST allows 16 characters."""
    return f"{prefix}/{year}/{number}" if prefix else f"{year}/{number}"


def credit_note_number(year: str, number: int) -> str:
    return f"CN/{year}/{number}"


def gstin_checksum_ok(gstin: str) -> bool:
    """The 15th character of a GSTIN is a check digit over the first 14 (a Luhn mod 36)."""
    if len(gstin) != 15 or any(ch not in GSTIN_CHARS for ch in gstin):
        return False
    total = 0
    for index, ch in enumerate(gstin[:14]):
        product = GSTIN_CHARS.index(ch) * (2 if index % 2 else 1)
        total += product // 36 + product % 36
    return GSTIN_CHARS[(36 - total % 36) % 36] == gstin[14]


def state_of(gstin: str) -> str:
    return STATES.get(gstin[:2], "") if gstin else ""
