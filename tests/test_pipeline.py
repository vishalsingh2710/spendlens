import os
import tempfile
from datetime import date

os.environ["SPENDLENS_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.extract import TextExtractor  # noqa: E402
from app.main import app  # noqa: E402
from app.models import RawTxn, Status  # noqa: E402
from app.pipeline import process, validate  # noqa: E402

PHONEPE = """PhonePe
Payment Successful
Paid to Swiggy
₹450.00
12 Dec 2026
UTR 412345678901"""

SMS = "Rs.450.00 debited from A/c XX1234 on 12-12-2026 to SWIGGY UPI Ref 412345678901"


def test_extract_phonepe():
    r = TextExtractor().extract(PHONEPE)
    assert r.amount == 450 and r.merchant == "Swiggy" and r.upi_ref == "412345678901"
    assert r.txn_date == date(2026, 12, 12) and r.confidence >= 0.9


def test_sms_merchant_trimmed():
    assert TextExtractor().extract(SMS).merchant == "SWIGGY"


def test_missing_amount_rejected():
    assert validate(RawTxn(merchant="x"))[0] is Status.REJECTED


def test_ocr_error_amount_goes_to_review():
    r = RawTxn(amount=4_500_000, merchant="Swiggy", txn_date=date(2026, 12, 1), confidence=0.9)
    status, why = validate(r, today=date(2026, 12, 26))
    assert status is Status.NEEDS_REVIEW and "sanity cap" in why[0]


def test_future_date_flagged():
    r = RawTxn(amount=10, merchant="x", txn_date=date(2027, 6, 1), confidence=0.9)
    assert validate(r, today=date(2026, 12, 26))[0] is Status.NEEDS_REVIEW


def test_dedupe_same_payment_two_sources():
    first = process(TextExtractor().extract(PHONEPE), [], today=date(2026, 12, 26))
    first.id = 1
    second = process(TextExtractor().extract(SMS), [first], today=date(2026, 12, 26))
    assert second.status is Status.DUPLICATE and second.duplicate_of == 1


def test_dedupe_without_utr_uses_amount_date_merchant():
    a = process(RawTxn(amount=99, merchant="Uber India", txn_date=date(2026, 12, 3), confidence=0.9), [], date(2026, 12, 26))
    a.id = 7
    b = process(RawTxn(amount=99, merchant="UBER", txn_date=date(2026, 12, 4), confidence=0.9), [a], date(2026, 12, 26))
    assert b.status is Status.DUPLICATE


def test_distinct_payments_not_merged():
    a = process(TextExtractor().extract(PHONEPE), [], date(2026, 12, 26))
    a.id = 1
    other = RawTxn(amount=450, merchant="Zomato", txn_date=date(2026, 12, 12), confidence=0.9)
    assert process(other, [a], date(2026, 12, 26)).status is not Status.DUPLICATE


def test_unknown_merchant_routed_to_review():
    r = RawTxn(amount=50, merchant="Ramesh Chai Stall", txn_date=date(2026, 12, 20), confidence=0.95)
    t = process(r, [], date(2026, 12, 26))
    assert t.status is Status.NEEDS_REVIEW and t.category == "Uncategorized"


def test_api_end_to_end_and_review_flow():
    c = TestClient(app)
    t1 = c.post("/ingest/text", json={"text": PHONEPE}).json()
    assert t1["status"] == "accepted" and t1["category"] == "Food & Dining"
    t2 = c.post("/ingest/text", json={"text": SMS}).json()
    assert t2["status"] == "duplicate"
    t3 = c.post("/ingest/text", json={"text": "Paid to Ramesh Chai Stall ₹50 20 Dec 2026"}).json()
    assert t3["status"] == "needs_review"
    fixed = c.post(f"/txns/{t3['id']}/review", json={"category": "Food & Dining"}).json()
    assert fixed["status"] == "accepted" and fixed["category_source"] == "user"
    s = c.get("/summary").json()
    assert s["total"] == 500 and s["by_category"]["Food & Dining"] == 500
