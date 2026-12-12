"""Match item names picked out of speech to products in the catalogue."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session
from thefuzz import fuzz, process as fuzz_process

from models import VoiceItem
from tables import Product

logger = logging.getLogger(__name__)

MIN_SCORE = 70


def match_extracted_items(db: Session, extracted: dict[str, float]) -> list[VoiceItem]:
    """Turn {"amul butter": 2} into catalogue matches. Unmatched names come back with matched=False."""
    products = db.execute(select(Product.id, Product.name).where(Product.active.is_(True))).all()
    choices = {product_id: name.casefold() for product_id, name in products}
    names = dict(products)

    items: list[VoiceItem] = []
    for heard, quantity in extracted.items():
        try:
            quantity = float(quantity)
        except (TypeError, ValueError):
            continue
        if quantity <= 0:
            continue
        best = fuzz_process.extractOne(heard.casefold(), choices, scorer=fuzz.WRatio) if choices else None
        if best and best[1] >= MIN_SCORE:
            product_id = best[2]
            items.append(VoiceItem(product_id=product_id, name=names[product_id], heard=heard, quantity=quantity, matched=True))
        else:
            items.append(VoiceItem(product_id=None, name=heard, heard=heard, quantity=quantity, matched=False))
    return items
