"""Merchant normalisation and matching keys, shared by recurring detection (M1) and leak
detection (M3).

A matching key identifies "the same payment pattern": transaction type plus the normalised
merchant ("expense:netflix"). When one merchant has several separate patterns, the key gets
suffixes: first the schedule slot ("expense:netflix:d05" for the 5th, ":mon" for Mondays),
which stays the same when the price changes, and only if still ambiguous the amount
("expense:netflix:d20:649.00"). Normalised merchants never contain ":", so the first two
parts are always the base key.
"""

import re
from decimal import Decimal

from app.core.money import format_money
from app.models.enums import TxnType

_LONG_DIGITS = re.compile(r"\d{4,}")  # order ids, UPI references, card numbers
_NON_WORD = re.compile(r"[^a-z0-9&]+")
MAX_KEY_LENGTH = 160


def normalize_merchant(merchant: str | None) -> str | None:
    """Lower-case, drop runs of 4+ digits and punctuation, collapse spaces. None if nothing
    meaningful is left. "NETFLIX.COM*8812 3341" -> "netflix com"."""
    if not merchant:
        return None
    text = _LONG_DIGITS.sub(" ", merchant.lower())
    text = " ".join(_NON_WORD.sub(" ", text).split())
    return text or None


def base_key(txn_type: TxnType, merchant: str | None) -> str | None:
    norm = normalize_merchant(merchant)
    if norm is None:
        return None
    return f"{txn_type.value}:{norm}"[:MAX_KEY_LENGTH]


def with_suffix(base: str, *parts: str) -> str:
    """base + ":part" for each part, trimming the base so the key fits 160 characters."""
    suffix = "".join(f":{p}" for p in parts)
    return base[: MAX_KEY_LENGTH - len(suffix)] + suffix


def amount_key(base: str, amount: Decimal) -> str:
    return with_suffix(base, format_money(amount))


def key_base(match_key: str) -> str:
    """The base part of a stored key ("expense:netflix:d05" -> "expense:netflix")."""
    return ":".join(match_key.split(":")[:2])
