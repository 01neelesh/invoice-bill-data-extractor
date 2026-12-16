# Demo Script — Invoice & Bill Data Extractor (3–5 Minutes)

**Goal:** Walk through the working application, show how Gemini extraction and deterministic Python validation work together, demonstrate human-review flagging and CSV/Excel exports, and summarize the 20-case evaluation.

**Before recording:**
1. Open PowerShell in `D:\invoice-extractor`, activate `.venv` (`.\.venv\Scripts\Activate.ps1`), and start the server (`uvicorn app.main:app --reload`).
2. Open `http://localhost:8000` in your browser and have VS Code / Explorer open in the background (`README.md`, `app/validators.py`, `EVAL_REPORT.md`).
3. Keep `.env` closed so no API key appears on screen.

---

## 0:00 – 0:45 | Introduction & Architecture
- **Show:** `http://localhost:8000` (clean two-pane interface) and briefly switch to `README.md` or `app/validators.py`.
- **Say:**
  > "This is the Invoice & Bill Data Extractor for Indian GST invoices. The core architectural rule is that **the LLM only reads, and deterministic Python validates**. Gemini transcribes numbers exactly as printed without fixing errors, and then Python verifies GSTIN format, state codes, mod-36 check digits, intra-state vs. inter-state tax rules, and `Decimal` arithmetic."

## 0:45 – 1:45 | Upload a Clean Invoice (`samples/inv_01.pdf`)
- **Action:** Click **Upload invoice** (or drag and drop) and select `samples/inv_01.pdf`.
- **Point out:**
  - Left pane shows the PDF preview; right pane populates **Extracted Party & Invoice Details**, **Extracted Line Items**, and **Extracted Totals & Taxes**.
  - Top status bar shows the green **`Verified`** badge alongside the model (`gemini-3.1-flash-lite`), token count, and estimated request cost.
  - Bottom **Validation results** box confirms all deterministic checks passed (`0 errors, 0 warnings`).
- **Say:**
  > "Notice that `inv_01.pdf` is an inter-state invoice from Tamil Nadu (`33`) to Delhi (`07`) charging IGST with a `-0.14` round-off. Every line item, subtotal, tax split, and grand total reconciles within explicit `Decimal` tolerances, so the invoice is marked `Verified`."

## 1:45 – 3:00 | Demonstrate Validation & Human Review (`samples/inv_17.pdf` and `samples/inv_16.jpg`)
- **Action 1:** Upload `samples/inv_17.pdf` (seeded `total_mismatch` defect).
- **Point out:**
  - The status badge switches to red **`Needs review (error)`**.
  - The printed `Total` field is highlighted in red, and the **Validation results** box displays the exact `total_mismatch` difference (`+250.00`).
- **Action 2:** Upload `samples/inv_16.jpg` (simulated degraded phone photo with a seeded `gstin_checksum` defect).
- **Point out:**
  - Left pane displays the tilted, blurred, compressed phone photo simulation.
  - `Seller GSTIN` (`27EPIJW3268X1ZA`) is flagged with **`gstin_checksum`** because the 15th check digit fails the base-36 mod-36 check.
  - Switch between uploaded invoices using the session history bar at the top of the right panel.
- **Say:**
  > "When an invoice has a mathematical error or a corrupted GSTIN check digit, Gemini extracts the bad value as printed, and our deterministic validator flags the exact offending field for human review. Separately, incomplete extractions trigger `warning` flags so missing data can never be falsely marked `Verified`."

## 3:00 – 3:45 | Demonstrate JSON, CSV & Excel Export
- **Action:** Click **Download JSON** on the current invoice, then click **Export CSV** and **Export Excel** in the header.
- **Point out (optionally open the downloaded CSV/XLSX briefly):**
  - Exports generate one row per line item with all header, tax, charge, status, and flag columns.
  - Formula-injection protection prefixes values starting with `=`, `+`, `-`, `@`, `\t`, or `\r`.
- **Say:**
  > "Once reviewed, users can download per-invoice JSON or export the entire batch to UTF-8 CSV or `.xlsx` Excel with spreadsheet formula-injection protection."

## 3:45 – 4:30 | Evaluation, Tests & Closing
- **Show:** `EVAL_REPORT.md` and run `pytest -v` in terminal (or show pre-run 38/38 pass).
- **Point out:**
  - **Offline tests:** `38/38` automated tests pass without an API key, covering validation edge cases, `Decimal` precision, freight/cess/discount partitions, and evaluation logic.
  - **20-case synthetic evaluation (`gemini-3.1-flash-lite`):** `99.7%` field-level accuracy (`622/624`), `90.0%` invoice-level exact accuracy (`18/20`), `100.0%` PDF accuracy, `99.4%` simulated photo accuracy, `100%` seeded defect detection (`5/5`), `0%` false-positive error rate (`0/15`), `5.5s` avg latency, `~$0.11` per 100 requests.
  - Mention the two photo mismatches honestly (`inv_10.jpg` `item3.hsn` and `inv_16.jpg` `invoice_number` due to simulated photo blur/compression) and note limitations (single-page scope, no auth/DB/rate limiting yet).
- **Closing statement:**
  > "This MVP demonstrates reliable structured extraction paired with strict deterministic financial and GSTIN verification. Thank you for watching."
