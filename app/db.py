from __future__ import annotations

import json
import os
import sqlite3
from datetime import date

from .models import Status, Txn

DB_PATH = os.getenv("SPENDLENS_DB", "spendlens.db")


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute(
        """CREATE TABLE IF NOT EXISTS txns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL, currency TEXT, merchant TEXT, txn_date TEXT, direction TEXT,
            upi_ref TEXT, source_app TEXT, confidence REAL, extractor TEXT,
            category TEXT, category_source TEXT, status TEXT, reasons TEXT, duplicate_of INTEGER
        )"""
    )
    return c


def _row(r: sqlite3.Row) -> Txn:
    d = dict(r)
    d["reasons"] = json.loads(d["reasons"] or "[]")
    d["txn_date"] = date.fromisoformat(d["txn_date"]) if d["txn_date"] else None
    return Txn(**d)


def all_txns() -> list[Txn]:
    with conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM txns ORDER BY id")]


def insert(t: Txn) -> Txn:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO txns (amount,currency,merchant,txn_date,direction,upi_ref,source_app,confidence,"
            "extractor,category,category_source,status,reasons,duplicate_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                t.amount, t.currency, t.merchant, t.txn_date.isoformat() if t.txn_date else None,
                t.direction, t.upi_ref, t.source_app, t.confidence, t.extractor, t.category,
                t.category_source, t.status.value, json.dumps(t.reasons), t.duplicate_of,
            ),
        )
        t.id = cur.lastrowid
    return t


def review_update(txn_id: int, fields: dict) -> Txn | None:
    allowed = {"amount", "merchant", "txn_date", "category"}
    sets = {k: v for k, v in fields.items() if k in allowed and v is not None}
    with conn() as c:
        if sets:
            cols = ", ".join(f"{k}=?" for k in sets)
            c.execute(f"UPDATE txns SET {cols}, status=?, category_source=? WHERE id=?",
                      (*sets.values(), Status.ACCEPTED.value, "user", txn_id))
        r = c.execute("SELECT * FROM txns WHERE id=?", (txn_id,)).fetchone()
    return _row(r) if r else None


def summary() -> dict:
    out: dict[str, float] = {}
    for t in all_txns():
        if t.status is Status.ACCEPTED and t.direction == "debit":
            out[t.category] = out.get(t.category, 0) + (t.amount or 0)
    return {"by_category": out, "total": sum(out.values())}
