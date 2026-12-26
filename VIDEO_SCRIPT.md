# Video script (Track A, target ~9 min, hard max 10)

Apne words mein bolo. Ye talking points hain, teleprompter nahi. Polish nahi, understanding dikhani hai.

## 1. Problem framing (2-3 min)
- "Main PhonePe, GPay, Paytm sab use karta hoon. Month end pe pata nahi kahan paisa gaya."
- Hard kyun hai: same payment do baar dikhta hai (app + bank SMS); OCR/LLM amount galat padh sakta hai; merchant names messy hain. **Number nikalna easy hai. Ye pata lagana ki wo galat hai, ye asli problem hai.**
- Scope: screenshot → ledger. Bank APIs, auth, multi-currency out of scope, aur kyun.

## 2. System design (5-6 min). docs/ARCHITECTURE.md ka diagram dikhao
- Pipeline: Extractor → Validator → Dedupe → Categorizer → Ledger → Review queue.
- Extractor interface: key ho to LLM vision, nahi to regex fallback. Dono RawTxn + confidence dete hain.
- **Core principle: LLM proposes, deterministic code disposes.**
- Validator rules: amount cap, future date, UTR format, confidence.
- Dedupe: pehle UTR, phir amount + ±1 din + merchant overlap. Duplicates link hote hain, delete nahi.
- 4 terminal states, har ek ke reasons ke saath.
- **Live demo (2 min):** 4 samples order mein paste karo: accepted → duplicate → OCR error pakda gaya → unknown merchant fix karo → summary badalti dikhao. 9 passing tests bhi dikhao.

## 3. Tradeoffs (3-4 min)
- Review queue vs auto-guess: galat ledger khali ledger se bura hai.
- Categories ke liye rules pehle, LLM baad mein: cost, speed, consistency.
- SQLite vs Postgres: abhi single user; kab switch karoge.
- LLM ki self-reported confidence calibrated nahi hoti, isliye validators uspe depend nahi karte.
- "What would change my mind": agar labelled set pe LLM >99% field accuracy aur calibrated confidence dikhaye to review threshold loose karunga.
- CorroHealth ka experience: production medical-coding pipeline mein same pattern (LLM + RAG + regex validation).

## 4. Failure modes + honesty (2 min)
- Extractor down → rejected row ke roop mein store, input kabhi lost nahi.
- OCR ₹45,00,000 → sanity cap pakadta hai.
- Honest raho: vision path benchmark nahi hua (labelled dataset nahi); categorizer LLM fallback sirf hook hai; dedupe same-amount purchases ko false-merge kar sakta hai; auth/encryption nahi hai.
- Next step: ~100 screenshots label karo, accuracy aur calibration naapo.

Tip: QuickTime ya Loom se record karo, YouTube pe **Unlisted** upload karo.
