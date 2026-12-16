import io
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from app import main as app_main  # noqa: E402
from app.schemas import ExtractedInvoice  # noqa: E402
from app.validators import gstin_checksum, status_of, validate  # noqa: E402
import evaluate  # noqa: E402

TRUTH = json.loads((ROOT / "samples/ground_truth.json").read_text())


def codes(inv):
    return {f["code"] for f in validate(inv)}


def _clean_base():
    """Return a deep copy of a complete, clean invoice from ground truth."""
    return json.loads(json.dumps(next(c for c in TRUTH if not c["expected_flags"])["truth"]))


def test_valid_gstin_passes_and_bad_checksum_fails():
    g14 = "27AAPFU0939F1Z"
    good = g14 + gstin_checksum(g14)
    assert good == "27AAPFU0939F1ZV"  # widely used public example
    base = {"seller_name": "x", "invoice_number": "1", "invoice_date": "2026-01-01", "total": None}
    assert "gstin_checksum" not in codes({**base, "seller_gstin": good})
    assert "gstin_checksum" in codes({**base, "seller_gstin": g14 + "A"})
    assert "gstin_format" in codes({**base, "seller_gstin": "27AAPFU0939F1"})


@pytest.mark.parametrize("case", TRUTH, ids=lambda c: c["file"])
def test_validator_matches_seeded_defects(case):
    got = codes(case["truth"])
    if case["expected_flags"]:
        assert set(case["expected_flags"]) <= got
    else:
        assert not {f["code"] for f in validate(case["truth"]) if f["severity"] == "error"}
        assert status_of(validate(case["truth"])) == "verified"


def test_rounding_tolerance():
    inv = {
        "seller_name": "a", "invoice_number": "1", "invoice_date": "2026-01-01",
        "taxable_value": 100.0, "tax": {"cgst": 9.0, "sgst": 9.0, "igst": None},
        "total": 118.4, "line_items": [],
    }
    assert "total_mismatch" not in codes(inv)
    inv["total"] = 125
    assert "total_mismatch" in codes(inv)


def test_incomplete_invoice_never_marked_verified():
    # Empty invoice
    flags = validate({})
    assert status_of(flags) == "needs_review"
    assert any(f["code"] == "missing_field" for f in flags)

    # Only basic header fields present (no GSTINs, no line items, no taxable_value, no tax)
    minimal = {"seller_name": "Acme", "invoice_number": "INV-1", "invoice_date": "2026-06-01", "total": 1000}
    flags = validate(minimal)
    assert status_of(flags) == "needs_review"
    c = {f["code"] for f in flags}
    assert {"missing_field", "tax_state_unverified", "reconciliation_skipped"} <= c
    assert not any(f["severity"] == "error" for f in flags)

    # Missing seller_gstin on an otherwise complete invoice
    inv = _clean_base()
    inv["seller_gstin"] = None
    flags = validate(inv)
    assert status_of(flags) == "needs_review"
    assert any(f["code"] == "missing_field" and f["field"] == "seller_gstin" for f in flags)

    # Missing both buyer_gstin and place_of_supply -> state check cannot run
    inv = _clean_base()
    inv["buyer_gstin"] = None
    inv["place_of_supply"] = None
    flags = validate(inv)
    assert status_of(flags) == "needs_review"
    assert any(f["code"] == "tax_state_unverified" for f in flags)


def test_b2c_with_place_of_supply_name_verifies_cleanly():
    inv = _clean_base()
    s_code = inv["seller_gstin"][:2]
    # Pick matching state name without numeric prefix when intra-state, or state code via place_of_supply
    inv["buyer_gstin"] = None
    inv["tax"] = {"cgst": 90.0, "sgst": 90.0, "igst": 0.0}
    inv["line_items"] = [{"name": "Item A", "hsn": "8539", "quantity": 10, "rate": 100}]
    inv["taxable_value"] = 1000.0
    inv["round_off"] = 0.0
    inv["total"] = 1180.0
    from app.validators import STATE_CODES
    inv["place_of_supply"] = STATE_CODES[s_code]
    flags = validate(inv)
    assert flags == []
    assert status_of(flags) == "verified"


def test_incomplete_line_item_skips_subtotal_without_false_error():
    inv = _clean_base()
    inv["line_items"][0]["quantity"] = None
    inv["line_items"][0]["rate"] = None
    inv["line_items"][0]["amount"] = None
    flags = validate(inv)
    assert status_of(flags) == "needs_review"
    assert any(f["code"] == "incomplete_line_item" for f in flags)
    assert any(f["code"] == "reconciliation_skipped" for f in flags)
    assert not any(f["code"] == "subtotal_mismatch" for f in flags)


def test_error_warning_verified_distinction():
    inv = _clean_base()
    assert status_of(validate(inv)) == "verified"

    # Warning only (CGST != SGST slightly, or missing seller_gstin) -> needs_review, no errors
    warn_inv = _clean_base()
    warn_inv["buyer_gstin"] = None
    warn_inv["place_of_supply"] = None
    wflags = validate(warn_inv)
    assert status_of(wflags) == "needs_review"
    assert any(f["severity"] == "warning" for f in wflags)
    assert not any(f["severity"] == "error" for f in wflags)

    # One-sided CGST without SGST triggers warning
    one_side = _clean_base()
    one_side["tax"] = {"cgst": 50.0, "sgst": None, "igst": None}
    one_side["total"] = float(Decimal(str(one_side["taxable_value"])) + Decimal("50.0"))
    one_side["round_off"] = 0.0
    one_side["place_of_supply"] = one_side["seller_gstin"][:2]
    one_side["buyer_gstin"] = None
    assert "cgst_sgst_unequal" in codes(one_side)

    # Error -> needs_review, has error severity
    err_inv = _clean_base()
    err_inv["total"] += 500
    eflags = validate(err_inv)
    assert status_of(eflags) == "needs_review"
    assert any(f["severity"] == "error" for f in eflags)


def test_decimal_precision_and_explicit_rounding_rules():
    # Binary float trap: 3 * 19.99 == 59.97000000000001 in float
    inv = ExtractedInvoice.model_validate({
        "seller_name": "Seller",
        "seller_gstin": "27AAPFU0939F1ZV",
        "buyer_gstin": "27AAPFU0939F1ZV",
        "invoice_number": "INV-1",
        "invoice_date": "2026-05-01",
        "line_items": [{"name": "Pen", "hsn": "9608", "quantity": 3, "rate": 19.99, "amount": 59.97}],
        "taxable_value": 59.97,
        "tax": {"cgst": 0.1, "sgst": 0.2},
        "round_off": 0.0,
        "total": 60.27,
    })
    assert isinstance(inv.total, Decimal)
    assert inv.line_items[0].amount == Decimal("59.97")
    d = inv.model_dump()
    assert "line_amount_mismatch" not in codes(d)
    assert "total_mismatch" not in codes(d)
    assert "cgst_sgst_unequal" in codes(d)  # |0.10 - 0.20| = 0.10 > 0.02

    # Explicit round_off=0.00 enforces EXACT_TOTAL_TOLERANCE (0.05)
    d["tax"] = {"cgst": 5.40, "sgst": 5.40}
    d["round_off"] = Decimal("0.00")
    d["total"] = Decimal("70.77")
    assert validate(d) == []

    d["total"] = Decimal("71.17")  # +0.40 off when round_off=0.00 explicitly stated
    assert "total_mismatch" in codes(d)

    # Large round_off warns even when arithmetic balances
    d["round_off"] = Decimal("5.00")
    d["total"] = Decimal("75.77")
    assert "large_round_off" in codes(d)
    assert "total_mismatch" not in codes(d)

    # Reject bool and non-finite values in schema
    with pytest.raises(ValueError):
        ExtractedInvoice.model_validate({"total": True})
    with pytest.raises(ValueError):
        ExtractedInvoice.model_validate({"total": float("nan")})


def test_discounts_freight_cess_and_other_charges():
    base = {
        "seller_name": "Seller",
        "seller_gstin": "27AAPFU0939F1ZV",
        "buyer_gstin": "27AAPFU0939F1ZV",
        "invoice_number": "INV-2",
        "invoice_date": "2026-05-01",
        "line_items": [{"name": "Widget", "hsn": "8539", "quantity": 10, "rate": 100, "discount": 50, "amount": 950}],
        "tax": {"cgst": 85.5, "sgst": 85.5, "cess": 19.0},
        "round_off": 0.0,
    }
    # Line discount only + cess
    inv1 = {**base, "taxable_value": 950.0, "total": 1140.0}
    assert validate(inv1) == []

    # Pre-tax invoice discount + pre-tax freight + cess
    inv2 = {
        **base,
        "discount": 50.0,
        "freight": 100.0,
        "taxable_value": 1000.0,  # 950 - 50 + 100
        "tax": {"cgst": 90.0, "sgst": 90.0, "cess": 20.0},
        "total": 1200.0,
    }
    assert validate(inv2) == []

    # Post-tax discount + post-tax freight + post-tax other_charges
    inv3 = {
        **base,
        "discount": 40.0,
        "freight": 60.0,
        "other_charges": 30.0,
        "taxable_value": 950.0,
        "total": 1190.0,  # 950 + (85.5+85.5+19) - 40 + 60 + 30
    }
    assert validate(inv3) == []

    # Mixed: pre-tax freight, post-tax other_charges
    inv4 = {
        **base,
        "freight": 50.0,
        "other_charges": 25.0,
        "taxable_value": 1000.0,  # 950 + 50
        "tax": {"cgst": 90.0, "sgst": 90.0, "cess": 20.0},
        "total": 1225.0,  # 1000 + 200 + 25
    }
    assert validate(inv4) == []

    # Double-counting freight MUST still fail total_mismatch
    bad = {**inv2, "total": 1300.0}
    assert "total_mismatch" in codes(bad)


def test_reconciliation_impossible_reports_warning():
    inv = {
        "seller_name": "Seller",
        "seller_gstin": "27AAPFU0939F1ZV",
        "place_of_supply": "27-Maharashtra",
        "invoice_number": "INV-3",
        "invoice_date": "2026-05-01",
        "line_items": [],
        "taxable_value": None,
        "total": 1000.0,
    }
    flags = validate(inv)
    assert status_of(flags) == "needs_review"
    assert any(f["code"] == "reconciliation_skipped" and f["severity"] == "warning" for f in flags)
    assert not any(f["code"] == "total_mismatch" for f in flags)


def test_compare_handles_none_as_zero_and_fuzzy_names():
    t = next(c for c in TRUTH if c["truth"]["tax"]["igst"] == 0)["truth"]  # intra-state: IGST not charged
    pred = json.loads(json.dumps(t))
    pred["seller_name"] = t["seller_name"].upper()
    pred["tax"]["igst"] = None
    assert all(evaluate.compare(pred, t).values())
    pred["total"] += 5
    assert not evaluate.compare(pred, t)["total"]


def test_none_versus_zero_comparisons():
    assert evaluate.same_num(None, 0) is False
    assert evaluate.same_num(0, None) is False
    assert evaluate.same_num(None, None) is True
    assert evaluate.same_num(None, 0, allow_none_as_zero=True) is True

    t = _clean_base()
    t["total"] = 0.0
    t["taxable_value"] = 0.0
    t["line_items"][0]["quantity"] = 0.0
    pred = json.loads(json.dumps(t))
    pred["total"] = None
    pred["taxable_value"] = None
    pred["line_items"][0]["quantity"] = None
    cmp = evaluate.compare(pred, t)
    assert cmp["total"] is False
    assert cmp["taxable_value"] is False
    assert cmp["item0.quantity"] is False


def test_order_independent_line_item_comparison():
    t = _clean_base()
    pred = json.loads(json.dumps(t))
    pred["line_items"] = list(reversed(pred["line_items"]))
    cmp = evaluate.compare(pred, t)
    assert all(cmp.values())

    # Dropping first item should not corrupt matching of remaining items
    pred2 = json.loads(json.dumps(t))
    pred2["line_items"] = pred2["line_items"][1:]
    cmp2 = evaluate.compare(pred2, t)
    assert cmp2["line_count"] is False
    assert cmp2["item0.name"] is False
    assert all(cmp2[f"item{i}.name"] for i in range(1, len(t["line_items"])))


def test_summarize_keeps_extraction_failures_in_denominator():
    results = [
        {
            "id": 1, "file": "a.pdf", "type": "pdf",
            "fields": {"seller_name": True, "total": True},
            "flag_ok": True, "expected": [], "got": [], "errors": [],
            "latency": 1.0, "usage": {"tokens_in": 100, "tokens_out": 50, "cost_usd": 0.001}, "error": None,
        },
        {
            "id": 2, "file": "b.jpg", "type": "photo",
            "fields": {"seller_name": False, "total": False},
            "flag_ok": False, "expected": ["total_mismatch"], "got": [], "errors": [],
            "latency": 2.0, "usage": {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}, "error": "API timeout",
        },
        {
            "id": 3, "file": "c.pdf", "type": "pdf",
            "fields": {"seller_name": True, "total": True},
            "flag_ok": True, "expected": ["gstin_checksum"], "got": ["gstin_checksum"], "errors": ["gstin_checksum"],
            "latency": 1.5, "usage": {"tokens_in": 120, "tokens_out": 60, "cost_usd": 0.002}, "error": None,
        },
        {
            "id": 4, "file": "d.jpg", "type": "photo",
            "fields": {"seller_name": True, "total": False},
            "flag_ok": False, "expected": [], "got": ["total_mismatch"], "errors": ["total_mismatch"],
            "latency": 1.5, "usage": {"tokens_in": 110, "tokens_out": 55, "cost_usd": 0.001}, "error": None,
        },
    ]
    m = evaluate.summarize(results)
    assert m["total_cases"] == 4
    assert m["extraction_failures"] == 1
    assert m["extraction_successes"] == 3
    assert m["field_correct"] == 5
    assert m["field_total"] == 8  # includes failed case's 2 fields
    assert m["invoice_exact"] == 2  # cases 1 and 3
    assert m["defect_total"] == 2
    assert m["defect_detected"] == 1  # case 2 failed extraction so not detected
    assert m["clean_total"] == 2
    assert m["false_positives"] == 1  # case 4 falsely flagged


@pytest.fixture
def client(monkeypatch):
    def fake(data, mime):
        return ExtractedInvoice.model_validate(TRUTH[16]["truth"]), {"model": "fake", "tokens_in": 1, "tokens_out": 1, "cost_usd": 0.0}
    monkeypatch.setattr(app_main, "extract_invoice", fake)
    return TestClient(app_main.app)


def test_upload_flags_wrong_total(client):
    r = client.post("/api/extract", files={"file": ("a.pdf", (ROOT / "samples/inv_17.pdf").read_bytes(), "application/pdf")})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "needs_review"
    assert any(f["code"] == "total_mismatch" for f in j["flags"])


def test_revalidate_endpoint(client):
    incomplete = {"seller_name": "Acme", "total": 100}
    r1 = client.post("/api/validate", json=incomplete)
    assert r1.status_code == 200 and r1.json()["status"] == "needs_review"

    clean = _clean_base()
    clean["freight"] = 50.0
    clean["tax"]["cess"] = 10.0
    clean["total"] = float(Decimal(str(clean["total"])) + Decimal("60.0"))
    r2 = client.post("/api/validate", json=clean)
    assert r2.status_code == 200 and r2.json()["status"] == "verified"


def test_rejects_non_invoice_files(client):
    r = client.post("/api/extract", files={"file": ("a.pdf", b"MZ not a pdf", "application/pdf")})
    assert r.status_code == 415


def test_exports(client):
    r = client.post("/api/extract", files={"file": ("a.pdf", (ROOT / "samples/inv_17.pdf").read_bytes(), "application/pdf")}).json()
    r["invoice"]["freight"] = 25.0
    r["invoice"]["tax"]["cess"] = 5.0
    r["invoice"]["seller_name"] = "=CMD()"
    payload = {"invoices": [r]}
    csv_ = client.post("/api/export/csv", json=payload)
    assert csv_.status_code == 200
    assert b"invoice_number" in csv_.content
    assert b"freight" in csv_.content and b"cess" in csv_.content
    assert b"'=CMD()" in csv_.content
    wb = load_workbook(io.BytesIO(client.post("/api/export/xlsx", json=payload).content))
    headers = [c.value for c in wb.active[1]]
    assert "freight" in headers and "cess" in headers and "other_charges" in headers
    assert wb.active.max_row >= 2


def test_ui_served(client):
    html = client.get("/").text
    assert "Invoice" in html
    assert "Place of supply" in html
    assert "Needs review (error)" in html
