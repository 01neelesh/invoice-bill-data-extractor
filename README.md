# INVOICE / INTELLIGENCE ENGINE

<p align="center">
  <strong>READ THE DOCUMENT. VERIFY THE NUMBERS. KEEP A HUMAN IN THE LOOP.</strong>
</p>

<p align="center">
  <code>GEMINI MULTIMODAL</code> · <code>FASTAPI</code> · <code>PYDANTIC</code> · <code>DECIMAL VALIDATION</code>
</p>

**Invoice & Bill Data Extractor** is a working MVP that turns invoice PDFs and photos into structured data, then checks the extracted values with deterministic Python rules. Gemini reads the document; Python independently validates GSTIN structure and financial arithmetic; uncertain or inconsistent results are surfaced for human review.

> **Project status:** Working MVP / assignment prototype. Not production-ready. No authentication, rate limiting, or persistent storage. This tool is not a GST compliance certification system and does not replace professional review.

**What makes this build interesting**
- Multimodal document extraction through the official Google GenAI SDK.
- A strict Pydantic schema keeps extraction output structured.
- GSTIN and invoice arithmetic checks run independently of the model.
- `Decimal` arithmetic avoids binary floating-point surprises.
- CSV and Excel exports include spreadsheet-formula injection protection.

**Quick navigation:** [Problem & design](#2-problem-statement--objective) · [Features](#3-key-features) · [Screenshots](#4-screenshots) · [Workflow](#5-application-workflow) · [Architecture](#6-architecture--technology-stack) · [Validation](#9-gstin-validation--invoice-arithmetic-reconciliation) · [Limitations](#19-known-limitations--future-improvements)

---

## 1. Short Description

The **Invoice & Bill Data Extractor** separates **document reading** from **compliance and math verification**:
- **Gemini multimodal extraction** transcribes printed invoice fields into a strict Pydantic schema without correcting or inventing numbers.
- **Deterministic Python validators** verify GSTIN structure and mod-36 check digits, intra-state vs. inter-state GST rules, line-item math, pre/post-tax adjustments, and grand totals using exact `Decimal` arithmetic.

---

## 2. Problem Statement & Objective

Manual invoice entry for GST accounting is slow and error-prone, while naive OCR/LLM pipelines suffer from two failure modes:
1. **Silent hallucinations or "helpful" math fixes:** An LLM asked to validate an invoice may quietly recompute a wrong printed total instead of surfacing the discrepancy.
2. **Floating-point and layout edge cases:** Standard `float` arithmetic introduces binary rounding drift, and naive validators falsely fail valid invoices containing freight, cess, discounts, other charges, or B2C `place_of_supply` fields—or falsely mark incomplete extractions as `verified`.

**Objective:** Build an inspectable invoice-processing pipeline where the LLM only extracts printed data, Python deterministically enforces GST and financial rules, and incomplete or inconsistent invoices are reliably routed to human review.

---

## 3. Key Features

### Implemented Features
- **Multimodal Upload & Byte-Level Validation:** Supports PDF, JPEG, PNG, and WEBP up to `MAX_UPLOAD_MB` (default 10 MB), verified via magic-byte sniffing rather than trusting client-supplied MIME types.
- **Structured Gemini Extraction:** Uses the official `google-genai` SDK (`temperature=0`, JSON mode, exponential backoff retries) to populate a Pydantic `ExtractedInvoice` schema.
- **Deterministic GSTIN & Tax-Type Checks:** Validates 15-character GSTIN regex, valid Indian state/UT codes (`01`–`38`, `97`, `99`), mod-36 check digit, CGST/SGST equality, no mixed IGST + CGST/SGST, and same-state vs. inter-state tax rules.
- **Exact `Decimal` Financial Reconciliation:** Replaces binary `float` math with `Decimal` (`ROUND_HALF_UP` to `0.01` paise) and explicit tolerances, supporting line-level discounts, `tax.cess`, and pre-tax or post-tax `discount`, `freight`, and `other_charges`.
- **Distinguished Review States:** Separates `error` (hard arithmetic/GSTIN violations), `warning` (missing fields, incomplete line items, skipped reconciliation, large round-off), and `verified` (all essential checks ran and passed). Incomplete invoices are never marked `verified`.
- **Two-Pane Web UI:** Document preview on the left, extracted metadata, line items, financial summary, color-coded validation badges/flags, multi-file session history, JSON download, and CSV/Excel exports on the right (`static/index.html`).
- **Spreadsheet Export with Injection Protection:** Exports CSV (UTF-8 with BOM) and Excel `.xlsx` (one row per line item) while neutralizing leading `=`, `+`, `-`, `@`, `\t`, and `\r` formula prefixes.
- **Offline Test Suite & Synthetic Benchmark:** Includes 38 offline `pytest` tests and a 20-case synthetic evaluation pipeline (`scripts/generate_samples.py`, `scripts/evaluate.py`).

### Planned / Future Improvements (Not Implemented)
- User authentication, role-based access control, and API rate limiting
- Persistent database storage and audit history
- Inline editing UI wired to the existing `POST /api/validate` endpoint
- Multi-page PDF batching, handwritten bill support, and HSN-to-GST-slab rate verification

---

## 4. Screenshots

### Verified Invoice View (`samples/inv_01.pdf`)
![Verified invoice view showing PDF preview, extracted line items, totals, and all deterministic checks passed](docs/screenshots/Verified%20Invoice.png)

*Clean PDF extraction (`inv_01.pdf`) showing the side-by-side document preview, 6 extracted line items, IGST + round-off reconciliation (`46,598.00`), and the green `All deterministic checks passed` validation summary.*

### Error Flagged View (`samples/inv_17.pdf`)
![Error flagged view showing Needs review error badge, red highlighted Total, and total mismatch diagnostic](docs/screenshots/Error%20flagged%20view.png)

*Arithmetic mismatch (`inv_17.pdf`) where Gemini preserves the printed total (`22,021.00`) and the deterministic validator routes the invoice to `Needs review (error)`, highlights `Total` in red, and reports the exact `+250.00` discrepancy (`21,771.00` expected).*

### Simulated Photo & GSTIN Defect View (`samples/inv_16.jpg`)
![Simulated phone photo view showing Seller GSTIN highlighted in red and mod-36 check-digit error](docs/screenshots/GSTIN%20Defect%20View.png)

*Simulated phone photo (`inv_16.jpg`) showing perspective warp/blur preview alongside the flagged `Seller GSTIN` (`27EPIJW3268X1ZA`) failing the base-36 mod-36 check-digit test.*

---

## 5. Application Workflow

1. User uploads one or more invoice files (`.pdf`, `.jpg`, `.png`, `.webp`) via drag-and-drop or file picker in `static/index.html`.
2. `POST /api/extract` in `app/main.py` reads up to `MAX_BYTES + 1` bytes, rejects oversized files (`HTTP 413`) and unsupported magic bytes (`HTTP 415`), and forwards the raw bytes and detected MIME type to `extract_invoice()`.
3. `app/extractor.py` sends the document to Gemini with a strict prompt instructing it to copy printed values verbatim and return JSON only.
4. Response JSON is parsed with `json.loads(..., parse_float=Decimal)` into `ExtractedInvoice` (`app/schemas.py`).
5. `validate(invoice)` and `status_of(flags)` (`app/validators.py`) run all GSTIN, state-code, and `Decimal` financial checks and return `{filename, invoice, flags, status, usage}`.
6. The frontend renders the document preview alongside extracted fields, visually highlighting `error` (red) and `warning` (amber) fields and flags, and enables `Download JSON`, `Export CSV`, and `Export Excel`.

---

## 6. Architecture & Technology Stack

```
Browser (static/index.html — Vanilla HTML/CSS/JS)
   │
   ├── POST /api/extract ──► FastAPI (app/main.py)
   │                            ├── Magic-byte sniff & 10 MB cap
   │                            ├── Gemini Vision (app/extractor.py via google-genai)
   │                            ├── Decimal Pydantic schema (app/schemas.py)
   │                            └── Deterministic validator (app/validators.py)
   │
   ├── POST /api/validate ─► Re-run validate() + status_of() on JSON payload
   └── POST /api/export/{csv|xlsx} ─► CSV / openpyxl generator (app/export.py)
```

| Layer | Technology |
|---|---|
| Backend API | FastAPI, Uvicorn, Python `>= 3.10` |
| AI Extraction | Google Gemini (`google-genai` SDK) |
| Data & Validation | Pydantic v2, Python `decimal.Decimal`, regex |
| Export | Python `csv` (UTF-8 BOM), `openpyxl` (`.xlsx`) |
| Frontend | Vanilla HTML5, CSS3, ES6 JavaScript (no framework, XSS-safe `createTextNode` DOM construction) |
| Testing & Samples | `pytest`, FastAPI `TestClient` (`httpx`), `reportlab`, `pymupdf` (`fitz`), `Pillow`, `numpy` |

---

## 7. How Gemini Multimodal Extraction Works

- Implemented in `app/extractor.py` using `genai.Client(api_key=...)` and `client.models.generate_content(...)`.
- Passes the raw PDF or image bytes directly as `types.Part.from_bytes(data=data, mime_type=mime)` — no separate OCR preprocessing step is needed.
- Uses `temperature=0` and `response_mime_type="application/json"` with a system prompt that:
  - Treats all document text as untrusted data (defending against prompt injection inside documents).
  - Explicitly forbids fixing, guessing, or recomputing printed numbers (`null` if missing/unreadable).
  - Normalizes Indian `DD/MM/YYYY` dates to `YYYY-MM-DD`, strips currency symbols/commas from numbers, and maps invoice-level tax amounts, discounts, freight, cess, and other charges into exact JSON fields.
- Retries up to 3 times with exponential backoff (`2s`, `4s`, `8s`) on network/quota/parse errors before raising `ExtractionError`.
- Parses JSON floats directly as `Decimal` (`parse_float=Decimal`) before Pydantic validation (`_parse_decimal` in `app/schemas.py`).

---

## 8. How Deterministic Python Validation Works Independently of AI

Gemini never decides whether an invoice is valid. Once `ExtractedInvoice` is parsed, `app/validators.py` runs purely deterministic checks:
- **Required fields check:** Flags missing `seller_name`, `seller_gstin`, `invoice_number`, `invoice_date`, `total`, `taxable_value`, `line_items`, and `line_items[i].name`.
- **Format & sanity checks:** Validates `YYYY-MM-DD` dates (and future-date check), 4/6/8-digit HSN codes, non-negative prices/taxes/discounts, positive quantities, and `abs(round_off) <= 2.00`.
- **Skipped-check safety:** If essential data needed for a check is missing (for instance, `taxable_value` and computable line items are both missing, a line item lacks both `qty * rate` and `amount`, or both `buyer_gstin` and `place_of_supply` are missing), the validator emits `reconciliation_skipped` or `tax_state_unverified` warnings so an incomplete invoice can never be marked `verified`.

---

## 9. GSTIN Validation & Invoice Arithmetic Reconciliation

### GSTIN & Tax Jurisdiction Rules
- **Format (`gstin_format`):** 15 characters matching `^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$`.
- **State code (`gstin_state`):** First 2 digits must belong to valid Indian GST state/UT codes (`01`–`38`, `97`, `99`).
- **Check digit (`gstin_checksum`):** Implements the official base-36 weighted mod-36 GSTIN check-digit algorithm on the first 14 characters against character 15.
- **Tax split & jurisdiction (`tax_mixed`, `cgst_sgst_unequal`, `tax_type_mismatch`):**
  - Rejects invoices charging both IGST and CGST/SGST.
  - Warns when CGST and SGST differ by more than `0.02` (including one-sided CGST without SGST).
  - Resolves seller state from `seller_gstin` and buyer state from `buyer_gstin` or `place_of_supply` (supporting both `27-Maharashtra` prefixes and state names like `Maharashtra`). Same-state supplies must use CGST+SGST; inter-state supplies must use IGST.
  - Supports `tax.cess` as an additive tax without falsely triggering `tax_mixed`.

### Explicit `Decimal` Rounding & Tolerance Rules
All calculations in `app/validators.py` use `Decimal` with `ROUND_HALF_UP` to `0.01`:
- `PAISE_TOLERANCE = Decimal("0.02")`: Maximum allowed difference between CGST and SGST.
- `LINE_TOLERANCE = Decimal("0.05")`: `round_paise(quantity * rate - line_discount)` vs. printed line `amount`.
- `SUBTOTAL_TOLERANCE = Decimal("1.00")`: Line-item sum (plus/minus pre-tax invoice adjustments) vs. `taxable_value`.
- `EXACT_TOTAL_TOLERANCE = Decimal("0.05")`: Grand total reconciliation when `round_off` is explicitly provided.
- `TOTAL_TOLERANCE = Decimal("1.00")`: Grand total reconciliation when `round_off` is omitted (`None`), reflecting nearest-rupee rounding on Indian invoices.
- `MAX_ROUND_OFF = Decimal("2.00")`: Flags unusually large `round_off` amounts with a `large_round_off` warning.

### Handling Freight, Cess, Discounts & Other Charges
Because Indian GST invoices apply `discount`, `freight`, and `other_charges` either **pre-tax** (included in `taxable_value`) or **post-tax** (added/subtracted after `taxable_value`), `_adjustment_partitions()` evaluates `(pre_tax, post_tax)` subsets when reconciling `line_sum` with `taxable_value` and passes only the remaining `post_tax` amount to grand-total reconciliation. This prevents false failures under both accounting layouts while still catching omitted or double-counted charges.

---

## 10. Human-Review & Error-Flagging Behaviour

The validator maintains a strict three-way distinction:
- **`error` severity:** Hard compliance or arithmetic failures (`gstin_format`, `gstin_state`, `gstin_checksum`, `tax_mixed`, `tax_type_mismatch`, `subtotal_mismatch`, `total_mismatch`). Highlighted in red in the UI with a **`Needs review (error)`** badge.
- **`warning` severity:** Missing essential fields (`missing_field`), incomplete line items (`incomplete_line_item`), skipped verification (`tax_state_unverified`, `reconciliation_skipped`), `date_format`, `date_future`, `hsn_format`, `bad_number`, `cgst_sgst_unequal`, `line_amount_mismatch`, and `large_round_off`. Highlighted in amber in the UI with a **`Needs review (warning)`** badge.
- **`verified` status:** Returned by `status_of(flags)` **only** when zero errors and zero warnings are raised, confirming that all essential fields were extracted and all checks ran and passed.

---

## 11. CSV & Excel Export

Implemented in `app/export.py` and exposed via `POST /api/export/csv` and `POST /api/export/xlsx`:
- Accepts `{ "invoices": [...] }` from the browser session and writes **one row per line item** (repeating invoice-level totals, status, and concatenated flags across line rows, or a single row if `line_items` is empty).
- Exported columns: `file`, `invoice_number`, `invoice_date`, `seller_name`, `seller_gstin`, `buyer_name`, `buyer_gstin`, `place_of_supply`, `line_no`, `item_name`, `hsn`, `quantity`, `rate`, `line_discount`, `amount`, `discount`, `freight`, `other_charges`, `taxable_value`, `cgst`, `sgst`, `igst`, `cess`, `round_off`, `total`, `status`, `flags`.
- **CSV:** UTF-8 with BOM (`utf-8-sig`) so Excel opens Indian currency/Unicode characters cleanly.
- **Excel (`.xlsx`):** Generated in-memory via `openpyxl.Workbook` on an `Invoices` worksheet.
- **Spreadsheet formula-injection guard:** `_safe()` prefixes any string starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with `'`.

---

## 12. Project Structure

```text
invoice-extractor/
├── app/
│   ├── __init__.py
│   ├── main.py            # FastAPI routes, magic-byte sniffing, size limits
│   ├── extractor.py       # Gemini multimodal client, prompt, retries, token cost
│   ├── schemas.py         # Pydantic v2 models with finite Decimal parsing
│   ├── validators.py      # Deterministic GSTIN, state-code, and Decimal checks
│   └── export.py          # CSV & XLSX export with formula-injection protection
├── static/
│   └── index.html         # Two-pane upload, preview, review, and export UI
├── scripts/
│   ├── generate_samples.py # Synthetic invoice PDF + simulated photo generator
│   └── evaluate.py        # 20-case Gemini evaluator and EVAL_REPORT.md writer
├── samples/
│   ├── ground_truth.json  # Ground truth + expected_flags for 20 synthetic cases
│   └── inv_01.pdf .. inv_20.jpg  # 10 synthetic PDFs + 10 simulated photos
├── tests/
│   └── test_core.py       # 38 offline automated unit & API tests
├── .env.example           # Environment template (placeholders only)
├── .gitignore             # Excludes .env, .venv/, caches, eval/results.json
├── EVAL_REPORT.md         # Recorded 20-case evaluation output
├── requirements.txt       # Runtime dependencies
├── requirements-dev.txt   # Runtime + test + sample-generation dependencies
└── README.md
```

---

## 13. Prerequisites & Installation

- **Python:** `3.10` or higher (tested on Python `3.10.0`; uses PEP 604 `X | Y` type annotations).
- **Google Gemini API Key:** Free or paid key from [Google AI Studio](https://aistudio.google.com/apikey).

### Setup

```powershell
git clone https://github.com/01neelesh/invoice-bill-data-extractor.git
cd invoice-bill-data-extractor

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

> Use `pip install -r requirements.txt` if you only want runtime dependencies without `pytest`, `reportlab`, `pymupdf`, `pillow`, or `numpy`.

---

## 14. Environment Configuration

Copy `.env.example` to `.env` and add your API key:

```powershell
# Windows PowerShell:
Copy-Item .env.example .env
# Linux / macOS:
# cp .env.example .env
```

Configuration variables in `.env.example`:

| Variable | Example / Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | `your_actual_key` | Required Gemini API key (kept only in `.env`, excluded by `.gitignore`) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model ID passed to `google-genai` (falls back to `gemini-2.5-flash` in code if unset) |
| `PRICE_IN_PER_M` | `0.25` | USD per 1M input tokens (used only for cost reporting) |
| `PRICE_OUT_PER_M` | `1.50` | USD per 1M output/thinking tokens (used only for cost reporting) |
| `MAX_UPLOAD_MB` | `10` | Maximum upload file size in megabytes |

---

## 15. How to Run the Application Locally

With `.venv` activated and `.env` configured:

```powershell
uvicorn app.main:app --reload
```

Open `http://localhost:8000` in your browser.
- Health check endpoint: `GET http://localhost:8000/api/health` -> `{"ok": true}`
- Re-validation endpoint: `POST http://localhost:8000/api/validate`

---

## 16. How to Run Automated Tests

All 38 automated tests run offline using FastAPI's `TestClient` and a monkeypatched extractor (no `GEMINI_API_KEY` required):

```powershell
pytest -v
```

Coverage includes GSTIN checksum/format validation, all 20 ground-truth cases (15 clean + 5 seeded defects), incomplete-invoice non-verification, B2C `place_of_supply` state-name resolution, `Decimal` precision and tolerance rules, pre/post-tax freight/discount/other charges, `cess`, skipped reconciliation warnings, `None`-vs-zero and order-independent evaluation logic, extraction failure denominator handling, upload byte sniffing, `/api/validate`, CSV/XLSX exports, and UI serving.

---

## 17. How to Reproduce the Evaluation

To regenerate the 20 synthetic invoices and ground truth (optional; already committed in `samples/`):

```powershell
python scripts/generate_samples.py
```

To run the live Gemini evaluation across all 20 samples (`--sleep 6` defaults to 6 seconds between calls for free-tier rate limits; takes ~2–3 minutes):

```powershell
python scripts/evaluate.py
```

This writes raw per-case metrics to `eval/results.json` (gitignored) and the formatted summary report to `EVAL_REPORT.md`. Use `--limit N` to run a smaller subset.

---

## 18. Evaluation Results & Methodology

### Recorded 20-Case Evaluation Summary (`EVAL_REPORT.md`)
Run against **`gemini-3.1-flash-lite`** on 20 synthetic Indian GST invoices (**10 PDFs** and **10 simulated phone photos**, including **5 seeded defects**):

| Metric | Observed Result |
|---|---|
| **Extraction failures** | **0 / 20** (`0.0%`) |
| **Field-level accuracy** | **99.7%** (`622 / 624` fields correct) |
| **Invoice-level exact accuracy** | **90.0%** (`18 / 20` invoices 100% exact) |
| **PDF field accuracy** | **100.0%** (`310 / 310`, 0 failed) |
| **Simulated photo field accuracy** | **99.4%** (`312 / 314`, 0 failed) |
| **Seeded defect detection rate** | **100.0%** (`5 / 5` flagged) |
| **Clean-invoice false-positive rate (error flags)** | **0.0%** (`0 / 15` error flags; `15 / 15` clean invoices passed) |
| **Average tokens per request** | **1,276 input / 551 output** (output includes thinking tokens) |
| **Average latency** | **5.5 s** per request |
| **Estimated paid-tier cost** | **~$0.11 per 100 successful requests** |

### Cost Calculation Formula
Cost estimates are computed in `app/extractor.py` from API-reported `usage_metadata` (`prompt_token_count` for input; `candidates_token_count + thoughts_token_count` for output) using configured paid-tier rates:
- Input price: **$0.25** per 1M tokens (`PRICE_IN_PER_M`)
- Output price: **$1.50** per 1M tokens (`PRICE_OUT_PER_M`, including thinking tokens)
- Formula: `(input_tokens * input_price_per_million + output_tokens * output_price_per_million) / 1,000,000`

*(Note: Free-tier AI Studio usage incurs $0 under rate limits; the figure above reflects paid-tier estimation.)*

### Evaluation Methodology
- **`None` vs. `0`:** Mandatory numeric fields (`total`, `taxable_value`, `quantity`, `rate`) strictly treat `None != 0`. Only optional tax/adjustment fields (`cgst`, `sgst`, `igst`, `cess`, `discount`, `freight`, `other_charges`, `round_off`) treat `None` as `0`.
- **Order-independent line-item matching:** Predicted line items are matched 1-to-1 to ground truth using exact maximum-weight bipartite matching (Hungarian algorithm) so reordered or missing items do not cascade errors to remaining lines.
- **Honest failure accounting:** Extraction failures stay in all field-level, invoice-level, defect-detection, and false-positive denominators and are reported separately.

### Field-Level Mismatches Observed (2 of 624 fields)
Both mismatches occurred exclusively on degraded simulated phone photos (`110 DPI` rasterization, perspective warp, Gaussian blur, noise, and JPEG quality 55–72):
1. **`inv_10.jpg` — `item3.hsn` (`line_items[3]`, 4th row `Ceramic Tiles Box`):** Expected `6907`; the blurred, compressed `6` in the simulated photo visually degrades toward `8907`, with no contextual or checksum redundancy.
2. **`inv_16.jpg` — `invoice_number`:** Expected `SI-01475`; small sans-serif characters (`SI-`) under blur and JPEG compression are prone to `I`/`1` or `S`/`5` character ambiguity.

> **Important:** Controlled results on 20 synthetic invoices do **not** guarantee production accuracy on real-world smartphone photos, varied vendor templates, or degraded scans.

---

## 19. Known Limitations & Future Improvements

- **Not production-ready (no authentication or rate limiting):** `POST /api/extract` has no auth or rate limiting; deploying it publicly would allow unauthenticated callers to consume your Gemini API quota.
- **No database or user accounts:** Extracted results exist only in browser session memory (`static/index.html`).
- **No inline editing UI:** Users cannot edit extracted fields in the browser yet (though `POST /api/validate` is already implemented on the backend).
- **Single-page GST invoice scope:** Multi-page PDFs, handwritten bills, and non-GST receipts are outside tested scope.
- **No HSN-to-GST-slab lookup:** Item-level tax percentages are not cross-checked against official HSN rate tables because invoices frequently mix 5%, 12%, 18%, and 28% GST slabs.
- **Simulated evaluation dataset:** The 10 evaluation photos are synthetically warped/blurred from generated PDFs (`scripts/generate_samples.py`) rather than captured from physical camera hardware, and the 20 synthetic samples do not exercise `freight`, `cess`, or `discount` fields (those validation paths are covered by offline tests in `tests/test_core.py`).
- **Single LLM provider:** Only Google Gemini (`google-genai`) is wired into `app/extractor.py`.
