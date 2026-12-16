# Evaluation report

- **Test cases:** 20 (10 PDFs, 10 simulated phone photos), all synthetic.
- **Extraction failures:** 0/20 (0.0%) — kept in all denominators below.
- **Field-level accuracy (all cases):** 99.7% (622/624 fields correct; succeeded extractions only: 99.7%)
- **Invoice-level exact accuracy (all cases):** 90.0% (18/20; succeeded extractions only: 90.0%)
- **PDF field accuracy:** 100.0% (0 failed) · **Photo field accuracy:** 99.4% (0 failed)
- **Seeded defect detection rate:** 100.0% (5/5 seeded defects flagged)
- **Clean-invoice false-positive rate (error flags):** 0.0% (0/15 clean invoices falsely flagged with errors; 15/15 passed error-free; 0 had warnings only; 0 failed extraction)
- **Avg tokens per succeeded request:** 1276 in / 551 out · **Avg latency:** 5.5s
- **Cost per 100 succeeded requests:** ~$0.11 at the configured paid-tier prices (free tier: $0, but rate-limited)

## Accuracy by field

| Field | Correct |
|---|---|
| buyer_gstin | 100.0% (20/20) |
| buyer_name | 100.0% (20/20) |
| cgst | 100.0% (20/20) |
| igst | 100.0% (20/20) |
| invoice_date | 100.0% (20/20) |
| invoice_number | 95.0% (19/20) |
| line_items | 99.7% (383/384) |
| round_off | 100.0% (20/20) |
| seller_gstin | 100.0% (20/20) |
| seller_name | 100.0% (20/20) |
| sgst | 100.0% (20/20) |
| taxable_value | 100.0% (20/20) |
| total | 100.0% (20/20) |

## Per case

| Case | Type | Status | Fields OK | Expected flags | Flags raised | Flag check |
|---|---|---|---|---|---|---|
| inv_01.pdf | pdf | OK | 37/37 | - | - | OK |
| inv_02.jpg | photo | OK | 29/29 | - | - | OK |
| inv_03.pdf | pdf | OK | 33/33 | - | - | OK |
| inv_04.jpg | photo | OK | 37/37 | - | - | OK |
| inv_05.pdf | pdf | OK | 37/37 | - | - | OK |
| inv_06.jpg | photo | OK | 25/25 | - | - | OK |
| inv_07.pdf | pdf | OK | 25/25 | - | - | OK |
| inv_08.jpg | photo | OK | 21/21 | - | - | OK |
| inv_09.pdf | pdf | OK | 37/37 | - | - | OK |
| inv_10.jpg | photo | OK | 32/33 | - | - | OK |
| inv_11.pdf | pdf | OK | 33/33 | - | - | OK |
| inv_12.jpg | photo | OK | 37/37 | - | - | OK |
| inv_13.pdf | pdf | OK | 25/25 | - | - | OK |
| inv_14.jpg | photo | OK | 33/33 | - | - | OK |
| inv_15.pdf | pdf | OK | 37/37 | tax_type_mismatch | tax_type_mismatch | OK |
| inv_16.jpg | photo | OK | 36/37 | gstin_checksum | gstin_checksum | OK |
| inv_17.pdf | pdf | OK | 21/21 | total_mismatch | total_mismatch | OK |
| inv_18.jpg | photo | OK | 25/25 | gstin_format | gstin_format | OK |
| inv_19.pdf | pdf | OK | 25/25 | total_mismatch | total_mismatch | OK |
| inv_20.jpg | photo | OK | 37/37 | - | - | OK |

Defect cases are extracted *as printed* (the wrong total stays wrong); success means the validator flags them.
