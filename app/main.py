from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import db
from .extract import get_extractor
from .models import Status, Txn
from .pipeline import process

app = FastAPI(title="SpendLens")
STATIC = Path(__file__).parent / "static"


class TextIn(BaseModel):
    text: str


class ReviewIn(BaseModel):
    amount: float | None = None
    merchant: str | None = None
    txn_date: str | None = None
    category: str | None = None


def _ingest(kind: str, payload: bytes | str) -> Txn:
    try:
        raw = get_extractor(kind, payload).extract(payload)
    except Exception as e:  # extractor failure must never lose the input silently
        from .models import RawTxn

        raw = RawTxn(confidence=0.0, extractor="failed")
        t = Txn(**raw.model_dump(), status=Status.REJECTED, reasons=[f"extractor error: {e}"])
        return db.insert(t)
    return db.insert(process(raw, db.all_txns()))


@app.post("/ingest/text", response_model=Txn)
def ingest_text(body: TextIn):
    return _ingest("text", body.text)


@app.post("/ingest/image", response_model=Txn)
async def ingest_image(file: UploadFile = File(...)):
    return _ingest("image", await file.read())


@app.get("/txns", response_model=list[Txn])
def txns(status: Status | None = None):
    rows = db.all_txns()
    return [t for t in rows if status is None or t.status == status]


@app.post("/txns/{txn_id}/review", response_model=Txn)
def review(txn_id: int, body: ReviewIn):
    return db.review_update(txn_id, body.model_dump())


@app.get("/summary")
def summary():
    return db.summary()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
