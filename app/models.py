from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class Status(str, Enum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"


class RawTxn(BaseModel):
    """What an extractor believes it saw. Nothing here is trusted yet."""

    amount: float | None = None
    currency: str = "INR"
    merchant: str | None = None
    txn_date: date | None = None
    direction: str = "debit"  # debit | credit
    upi_ref: str | None = None  # 12-digit UTR when visible
    source_app: str | None = None  # phonepe / gpay / paytm / bank_sms
    confidence: float = Field(default=0.5, ge=0, le=1)
    extractor: str = "unknown"


class Txn(RawTxn):
    id: int | None = None
    category: str = "Uncategorized"
    category_source: str = "none"  # rule | llm | user | none
    status: Status = Status.NEEDS_REVIEW
    reasons: list[str] = Field(default_factory=list)
    duplicate_of: int | None = None
