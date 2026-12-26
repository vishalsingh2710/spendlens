"""Extraction layer.

Two interchangeable extractors behind one interface:
  * TextExtractor  - deterministic regex parser for OCR/pasted text (offline, free, testable)
  * LLMVisionExtractor - Claude vision with a JSON-only contract (used when ANTHROPIC_API_KEY is set)

The pipeline never trusts either: output is a RawTxn with a confidence score
and goes through validation regardless of who produced it.
"""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, datetime
from typing import Protocol

from .models import RawTxn

APP_HINTS = {
    "phonepe": "phonepe",
    "google pay": "gpay",
    "gpay": "gpay",
    "paytm": "paytm",
    "sms": "bank_sms",
    "a/c": "bank_sms",
}

AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
UTR_RE = re.compile(r"\b(\d{12})\b")
DATE_FORMATS = ["%d %b %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y", "%d %b, %Y", "%b %d, %Y", "%Y-%m-%d"]
DATE_RE = re.compile(
    r"(\d{1,2}[ -/](?:[A-Za-z]{3,9}|\d{1,2})[ -/,]*\d{4}|[A-Za-z]{3,9} \d{1,2}, \d{4}|\d{4}-\d{2}-\d{2})"
)
MERCHANT_RE = re.compile(
    r"(?:paid to|sent to|to|at|merchant|payment to|paid at)[:\s]+([A-Za-z0-9&.' \-]{2,40})", re.I
)


class Extractor(Protocol):
    name: str

    def extract(self, payload: bytes | str) -> RawTxn: ...


def _parse_date(text: str) -> date | None:
    m = DATE_RE.search(text)
    if not m:
        return None
    s = re.sub(r"\s+", " ", m.group(1).strip().replace(",", ", ").replace(",  ", ", "))
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


class TextExtractor:
    name = "regex"

    def extract(self, payload: bytes | str) -> RawTxn:
        text = payload.decode("utf-8", "ignore") if isinstance(payload, bytes) else payload
        low = text.lower()

        amounts = [float(a.replace(",", "")) for a in AMOUNT_RE.findall(text)]
        # Most prominent amount wins; if several distinct amounts, confidence drops.
        amount = amounts[0] if amounts else None

        m = MERCHANT_RE.search(text)
        merchant = None
        if m:
            merchant = m.group(1).split("\n")[0]
            # cut trailing noise like "UPI Ref ...", "on <date>", "Ref No", "UTR"
            merchant = re.split(r"\b(?:upi|ref|utr|on|via|txn|transaction)\b", merchant, flags=re.I)[0]
            merchant = merchant.strip(" .-") or None
        utr = UTR_RE.search(text)
        app = next((v for k, v in APP_HINTS.items() if k in low), None)
        direction = "credit" if re.search(r"received|credited|refund", low) else "debit"
        d = _parse_date(text)

        conf = 0.2
        conf += 0.3 if amount is not None else 0
        conf += 0.2 if merchant else 0
        conf += 0.15 if d else 0
        conf += 0.15 if utr else 0
        if len(set(amounts)) > 1:
            conf -= 0.15  # ambiguity: which number is the payment?

        return RawTxn(
            amount=amount,
            merchant=merchant,
            txn_date=d,
            direction=direction,
            upi_ref=utr.group(1) if utr else None,
            source_app=app,
            confidence=round(max(0.0, min(conf, 1.0)), 2),
            extractor=self.name,
        )


LLM_PROMPT = (
    "You read a screenshot of an Indian UPI/bank payment confirmation. Return ONLY JSON with keys: "
    "amount (number), merchant (string), txn_date (YYYY-MM-DD), direction ('debit'|'credit'), "
    "upi_ref (12-digit string or null), source_app (phonepe|gpay|paytm|bank_sms|other), "
    "confidence (0-1, your honest certainty). Use null for anything not clearly visible. Never guess."
)


class LLMVisionExtractor:
    name = "llm_vision"

    def __init__(self, model: str | None = None):
        import anthropic  # imported lazily so the app runs without the SDK/key

        self.client = anthropic.Anthropic()
        self.model = model or os.getenv("SPENDLENS_MODEL", "claude-sonnet-5-6")

    def extract(self, payload: bytes | str) -> RawTxn:
        if isinstance(payload, str):
            raise ValueError("LLMVisionExtractor needs image bytes")
        b64 = base64.standard_b64encode(payload).decode()
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=400,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
                        {"type": "text", "text": LLM_PROMPT},
                    ],
                }
            ],
        )
        raw = resp.content[0].text
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0)) if m else {}
        data["extractor"] = self.name
        return RawTxn(**{k: v for k, v in data.items() if k in RawTxn.model_fields})


def get_extractor(kind: str, payload: bytes | str) -> Extractor:
    """Pick an extractor; fall back to regex if the LLM path is unavailable."""
    if kind == "image" and os.getenv("ANTHROPIC_API_KEY"):
        try:
            return LLMVisionExtractor()
        except Exception:
            pass
    return TextExtractor()
