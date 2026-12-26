# SpendLens

Turn UPI/bank payment screenshots into a trustworthy expense ledger. Extraction can be wrong, so the system **validates, dedupes, and routes doubt to a human review queue** instead of guessing.

Built for the Build at Damco challenge (Track A). Design details and tradeoffs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload      # open http://127.0.0.1:8000
pytest -q                          # 10 tests
```

Optional: `export ANTHROPIC_API_KEY=...` enables image uploads via a vision LLM. Without it, the offline regex extractor handles pasted text, so everything is demoable for free.

## Try it

Paste the files in `samples/` into the UI, in this order:

1. `phonepe_swiggy.txt` → accepted, Food & Dining
2. `bank_sms_swiggy_duplicate.txt` → detected as duplicate (same UTR)
3. `ocr_error_amount.txt` → ₹45,00,000 fails the sanity check, goes to review
4. `unknown_merchant.txt` → uncategorized, goes to review; fix it and watch the summary update

## API

| Endpoint | Purpose |
|---|---|
| `POST /ingest/text` `{text}` | Ingest OCR/pasted text |
| `POST /ingest/image` (file) | Ingest a screenshot (vision LLM if key set) |
| `GET /txns?status=needs_review` | Ledger / review queue |
| `POST /txns/{id}/review` | Human correction |
| `GET /summary` | Spend by category (accepted debits only) |

## Layout

```
app/extract.py   extractors (regex + LLM vision) behind one interface
app/pipeline.py  validate → dedupe → categorize → route
app/db.py        SQLite ledger
app/main.py      FastAPI
tests/           pipeline + API tests
```
