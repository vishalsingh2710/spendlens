# SpendLens: Architecture

## Problem
I pay through PhonePe, GPay, Paytm and bank cards. Spending is scattered across apps, and the same payment often shows up twice (app screenshot + bank SMS). Existing trackers either need bank access or break on screenshots. I want: drop a screenshot in, get a trustworthy ledger out.

**Why it needs a system, not a script:** a script can extract an amount. It can't tell you *when it is wrong*. The hard part is trust: OCR/LLM errors, duplicates, ambiguous merchants. A wrong ledger is worse than no ledger.

## Scope
In: screenshot/text → structured transaction → validate → dedupe → categorize → review queue → monthly summary.
Out (deliberately): bank API integration, multi-user auth, multi-currency, receipts with line items.

## Pipeline

```
 screenshot / pasted text
          │
   ┌──────▼───────┐   LLM vision (if API key)  or  regex parser (offline fallback)
   │  Extractor   │   returns RawTxn + self-reported confidence
   └──────┬───────┘
   ┌──────▼───────┐   deterministic checks: amount present / sane, date not future/ancient,
   │  Validator   │   UTR is 12 digits, merchant+date present, confidence >= 0.7
   └──────┬───────┘   → REJECTED (no amount) | NEEDS_REVIEW (any doubt) | continue
   ┌──────▼───────┐   1) same UTR  2) same amount+direction, date ±1 day, merchant overlap
   │   Dedupe     │   → DUPLICATE (linked to original, never silently dropped)
   └──────┬───────┘
   ┌──────▼───────┐   regex rules first; unknown merchant → NEEDS_REVIEW
   │ Categorizer  │
   └──────┬───────┘
   ┌──────▼───────┐   SQLite ledger; only ACCEPTED debits count in summaries
   │    Ledger    │◄── human fix via /txns/{id}/review (becomes category_source="user")
   └──────────────┘
```

Every transaction ends in exactly one state: `accepted | needs_review | duplicate | rejected`, with a list of human-readable `reasons`.

## Key decisions and tradeoffs

| Decision | Alternative | Why / what would change my mind |
|---|---|---|
| **LLM proposes, deterministic code disposes** | Trust LLM output directly | LLMs return plausible wrong numbers. Hard validators are cheap and explainable. I'd relax this only if I measured the LLM's confidence as well-calibrated on a labelled set. |
| **Two extractors behind one interface** | Vision LLM only | Regex fallback keeps the system working offline, makes tests deterministic and free, and degrades gracefully when the API is down. |
| **Route doubt to a review queue** | Auto-correct / best guess | Silent wrong data destroys trust. A 10-second human fix is cheaper than a bad monthly report. |
| **Duplicates are linked, not deleted** | Hard delete | Auditable; lets a user undo a wrong merge. |
| **Rules before LLM for categories** | LLM for everything | Rules are free, instant and consistent for the ~80% head of merchants. LLM only for the tail. |
| **SQLite** | Postgres | Single user, zero ops. Schema is plain SQL, so moving to Postgres is mechanical. Move when multi-user. |
| **Self-reported LLM confidence** | Calibrated probability | Known weakness: self-reported confidence is poorly calibrated. Mitigated by validators being independent of it. |

## Failure modes

| Failure | Behaviour |
|---|---|
| Extractor throws / API down | Row stored as `rejected` with the error; input never silently lost. Regex fallback used if key missing. |
| OCR misreads ₹4,500 as ₹45,00,000 | Sanity cap → `needs_review`, not added to totals. |
| Two different payments, same amount, same day, similar merchant | Could be wrongly merged. Mitigation: UTR match is preferred; heuristic requires merchant overlap. Residual risk, see below. |
| Merchant not recognised | `needs_review`, never guessed into a category. |
| Screenshot has several amounts (fee, cashback) | Confidence penalised; first amount used; flagged by low confidence. |

## What's honestly broken / next
- The LLM vision path is implemented but not benchmarked. No labelled screenshot set yet. First next step: build ~100 labelled screenshots and measure field-level accuracy and confidence calibration.
- The categorizer's LLM fallback is a hook, not implemented. Today unknown merchants go to review.
- Dedupe heuristic (no UTR) can false-merge two genuine same-amount purchases at the same merchant in 24h. Needs a threshold/UX to un-merge.
- Regex parser is tuned to a handful of formats (PhonePe/GPay/Paytm/SMS text); real OCR noise will break it, which is exactly why the validator exists.
- No auth, no multi-user, no encryption at rest. Financial data would need all three before real use.
- Review UI is minimal (prompt boxes).
