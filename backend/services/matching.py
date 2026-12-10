"""Fuzzy menu-matching service.

Replaces the old fuzzywuzzy-based logic in frontend/data.py with `thefuzz`
(the maintained fork).  Matches LLM-extracted item names against the canonical
menu and returns fully priced order items.
"""

import json
import logging
from pathlib import Path
from typing import Dict, List

from thefuzz import process as fuzz_process

from models import MenuItem, OrderItem

logger = logging.getLogger(__name__)

# ── Menu loading ────────────────────────────────────────────────────────────

_MENU_PATH = Path(__file__).resolve().parent.parent / "menu.json"


def load_menu() -> List[MenuItem]:
    """Load menu items from menu.json."""
    with open(_MENU_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return [MenuItem(**item) for item in data["items"]]


def _menu_lookup() -> Dict[str, int]:
    """Return a lowercased name → price lookup dict."""
    return {item.name.lower(): item.price for item in load_menu()}


def _menu_names() -> List[str]:
    """Return the list of lowercased canonical menu names."""
    return [item.name.lower() for item in load_menu()]


# ── Fuzzy matching ──────────────────────────────────────────────────────────

def match_item_name(raw_name: str) -> str:
    """Match *raw_name* to the closest menu item (score > 50).

    Returns the canonical (title-cased) menu name, or the original string
    if no good match is found.
    """
    menu_items = _menu_names()
    result = fuzz_process.extractOne(raw_name.lower(), menu_items)
    if result is None:
        return raw_name

    match, score = result[0], result[1]
    if score > 50:
        # Return the properly-cased name from the menu
        lookup = {item.name.lower(): item.name for item in load_menu()}
        return lookup.get(match, raw_name)
    return raw_name


def match_extracted_items(extracted: Dict[str, int]) -> List[OrderItem]:
    """Convert raw LLM extraction dict into priced OrderItem list.

    Each key in *extracted* is a (possibly misspelled) item name and the
    value is the quantity.  We fuzzy-match each name against the menu to
    get the canonical name and price.

    Parameters
    ----------
    extracted : dict
        e.g. ``{"chiken burger": 2, "veg momo": 3}``

    Returns
    -------
    list[OrderItem]
        Matched and priced order items.
    """
    lookup = _menu_lookup()
    items: List[OrderItem] = []

    for raw_name, quantity in extracted.items():
        matched_name = match_item_name(raw_name)
        price = lookup.get(matched_name.lower(), 0)
        items.append(
            OrderItem(
                name=matched_name,
                quantity=int(quantity),
                price=price,
                total=price * int(quantity),
            )
        )

    return items
