"""Validate -> dedupe -> categorize -> route.

Design rule: the LLM/extractor *proposes*, deterministic code *disposes*.
Every transaction ends in exactly one of: accepted, needs_review, duplicate, rejected.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from .models import RawTxn, Status, Txn

MAX_SANE_AMOUNT = 500_000.0  # single UPI txn cap is ~1L-5L; above this is almost surely an OCR error
REVIEW_THRESHOLD = 0.7

# ---- categorization: cheap rules first, LLM only for the leftovers -------------------------
RULES: list[tuple[str, re.Pattern]] = [
    ("Food & Dining", re.compile(r"swiggy|zomato|domino|mcdonald|cafe|restaurant|starbucks|kfc", re.I)),
    ("Groceries", re.compile(r"bigbasket|blinkit|zepto|dmart|grocery|instamart|kirana", re.I)),
    ("Transport", re.compile(r"uber|ola|rapido|irctc|metro|fuel|petrol|indian oil|hpcl|bpcl", re.I)),
    ("Bills & Utilities", re.compile(r"airtel|jio|bses|electricity|broadband|gas|vodafone|recharge", re.I)),
    ("Shopping", re.compile(r"amazon|flipkart|myntra|ajio|meesho", re.I)),
    ("Entertainment", re.compile(r"netflix|spotify|bookmyshow|hotstar|prime video", re.I)),
    ("Health", re.compile(r"pharmacy|apollo|medplus|1mg|hospital|clinic|pharmeasy", re.I)),
]


def categorize(merchant: str | None) -> tuple[str, str]:
    if not merchant:
        return "Uncategorized", "none"
    for cat, rx in RULES:
        if rx.search(merchant):
            return cat, "rule"
    return "Uncategorized", "none"  # LLM fallback is a hook, see ARCHITECTURE.md


# ---- validation ---------------------------------------------------------------------------
def validate(raw: RawTxn, today: date | None = None) -> tuple[Status, list[str]]:
    today = today or date.today()
    reasons: list[str] = []

    if raw.amount is None:
        return Status.REJECTED, ["no amount found"]
    if raw.amount <= 0:
        return Status.REJECTED, ["non-positive amount"]
    if raw.amount > MAX_SANE_AMOUNT:
        reasons.append(f"amount {raw.amount:,.0f} above sanity cap (possible OCR error)")
    if raw.txn_date and raw.txn_date > today + timedelta(days=1):
        reasons.append("date is in the future")
    if raw.txn_date and raw.txn_date < today - timedelta(days=366 * 3):
        reasons.append("date older than 3 years")
    if raw.upi_ref and not re.fullmatch(r"\d{12}", raw.upi_ref):
        reasons.append("UTR is not 12 digits")
    if not raw.merchant:
        reasons.append("merchant missing")
    if not raw.txn_date:
        reasons.append("date missing")
    if raw.confidence < REVIEW_THRESHOLD:
        reasons.append(f"low extractor confidence ({raw.confidence})")

    return (Status.NEEDS_REVIEW if reasons else Status.ACCEPTED), reasons


# ---- dedupe -------------------------------------------------------------------------------
def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def find_duplicate(raw: RawTxn, existing: list[Txn]) -> int | None:
    """Same payment often appears twice (PhonePe screenshot + bank SMS).

    1. Exact UTR match -> certain duplicate.
    2. Else same amount + direction, dates within 1 day, and merchant names that overlap.
    """
    for t in existing:
        if raw.upi_ref and t.upi_ref == raw.upi_ref:
            return t.id
    for t in existing:
        if t.amount != raw.amount or t.direction != raw.direction:
            continue
        if raw.txn_date and t.txn_date and abs((raw.txn_date - t.txn_date).days) > 1:
            continue
        a, b = _norm(raw.merchant), _norm(t.merchant)
        if a and b and (a in b or b in a):
            return t.id
    return None


def process(raw: RawTxn, existing: list[Txn], today: date | None = None) -> Txn:
    status, reasons = validate(raw, today)
    txn = Txn(**raw.model_dump(), status=status, reasons=reasons)

    if status is Status.REJECTED:
        return txn

    dup = find_duplicate(raw, existing)
    if dup is not None:
        txn.status = Status.DUPLICATE
        txn.duplicate_of = dup
        txn.reasons.append(f"duplicate of #{dup}")
        return txn

    txn.category, txn.category_source = categorize(raw.merchant)
    if txn.category == "Uncategorized" and txn.status is Status.ACCEPTED:
        txn.status = Status.NEEDS_REVIEW
        txn.reasons.append("merchant not categorized")
    return txn
