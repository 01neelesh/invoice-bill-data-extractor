"""Deterministic checks on extracted data. The LLM never decides whether the math is right."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Explicit Decimal precision and tolerance rules (all monetary amounts in INR)
ZERO = Decimal("0.00")
PAISE = Decimal("0.01")
ROUNDING_MODE = ROUND_HALF_UP

PAISE_TOLERANCE = Decimal("0.02")        # CGST vs SGST split rounding tolerance
LINE_TOLERANCE = Decimal("0.05")         # Line item qty*rate - discount vs printed amount
SUBTOTAL_TOLERANCE = Decimal("1.00")     # Line items sum (with pre-tax adjustments) vs taxable_value
EXACT_TOTAL_TOLERANCE = Decimal("0.05")  # Expected total vs printed total when round_off is explicitly present
TOTAL_TOLERANCE = Decimal("1.00")        # Expected total vs printed total when round_off is omitted (nearest-rupee rounding)
MAX_ROUND_OFF = Decimal("2.00")          # Flag suspiciously large round_off values for manual review

STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman & Nicobar", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory", "99": "Centre Jurisdiction",
}

_STATE_NAME_TO_CODE = {
    re.sub(r"[^a-z]", "", name.lower()): code for code, name in STATE_CODES.items()
}
_STATE_NAME_TO_CODE.update({
    "newdelhi": "07",
    "orissa": "21",
    "pondicherry": "34",
    "uttaranchal": "05",
    "jammukashmir": "01",
    "jammuandkashmir": "01",
})


def round_paise(val: Decimal) -> Decimal:
    """Round a Decimal monetary value to 2 decimal places using ROUND_HALF_UP."""
    return val.quantize(PAISE, rounding=ROUNDING_MODE)


def gstin_checksum(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        prod = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return CHARS[(36 - total % 36) % 36]


def normalize_gstin(g):
    return re.sub(r"\s+", "", g).upper() if g else None


def check_gstin(g, field):
    """Returns a list of flags for one GSTIN."""
    g = normalize_gstin(g)
    if not g:
        return []
    if not GSTIN_RE.match(g):
        return [_f("gstin_format", "error", field, f"'{g}' is not a valid GSTIN format (15 chars: 2-digit state, PAN, entity, Z, check digit).")]
    out = []
    if g[:2] not in STATE_CODES:
        out.append(_f("gstin_state", "error", field, f"State code {g[:2]} in '{g}' does not exist."))
    if gstin_checksum(g[:14]) != g[14]:
        out.append(_f("gstin_checksum", "error", field, f"'{g}' fails the GSTIN check-digit test (likely a typo or OCR error)."))
    return out


def _f(code, severity, field, message):
    return {"code": code, "severity": severity, "field": field, "message": message}


def _d(x):
    """Convert int/float/Decimal/numeric string to finite Decimal, or None."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, Decimal):
        return x if x.is_finite() else None
    if isinstance(x, int):
        return Decimal(x)
    if isinstance(x, float):
        try:
            d = Decimal(str(x))
            return d if d.is_finite() else None
        except InvalidOperation:
            return None
    if isinstance(x, str):
        cleaned = x.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            d = Decimal(cleaned)
            return d if d.is_finite() else None
        except InvalidOperation:
            return None
    return None


def _is_blank(val) -> bool:
    return val is None or (isinstance(val, str) and not val.strip())


def _state_of(gstin, place=None):
    g = normalize_gstin(gstin)
    if g and len(g) >= 2 and g[:2] in STATE_CODES:
        return g[:2]
    if place and isinstance(place, str):
        m = re.match(r"\s*(\d{2})\b", place)
        if m and m.group(1) in STATE_CODES:
            return m.group(1)
        alpha = re.sub(r"[^a-z]", "", place.lower())
        if alpha in _STATE_NAME_TO_CODE:
            return _STATE_NAME_TO_CODE[alpha]
    return None


def _adjustment_partitions(adj_values: list[Decimal]) -> list[tuple[Decimal, Decimal]]:
    """All (pre_tax, post_tax) sums across subsets of invoice-level adjustments."""
    n = len(adj_values)
    seen = set()
    out = []
    for mask in range(1 << n):
        pre = sum((adj_values[i] for i in range(n) if mask & (1 << i)), ZERO)
        post = sum((adj_values[i] for i in range(n) if not (mask & (1 << i))), ZERO)
        key = (pre, post)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def validate(inv: dict) -> list:
    flags = []
    for key, label in [
        ("seller_name", "Seller name"),
        ("seller_gstin", "Seller GSTIN"),
        ("invoice_number", "Invoice number"),
        ("invoice_date", "Invoice date"),
    ]:
        if _is_blank(inv.get(key)):
            flags.append(_f("missing_field", "warning", key, f"{label} was not found on the document."))

    total = _d(inv.get("total"))
    if total is None:
        flags.append(_f("missing_field", "warning", "total", "Total was not found on the document."))

    taxable = _d(inv.get("taxable_value"))
    if taxable is None:
        flags.append(_f("missing_field", "warning", "taxable_value", "Taxable value was not found on the document."))

    flags += check_gstin(inv.get("seller_gstin"), "seller_gstin")
    flags += check_gstin(inv.get("buyer_gstin"), "buyer_gstin")

    d = inv.get("invoice_date")
    if isinstance(d, str) and d.strip():
        try:
            parsed = datetime.strptime(d.strip(), "%Y-%m-%d").date()
            if parsed > date.today():
                flags.append(_f("date_future", "warning", "invoice_date", f"Invoice date {d} is in the future."))
        except ValueError:
            flags.append(_f("date_format", "warning", "invoice_date", f"'{d}' is not a valid YYYY-MM-DD date."))

    # ---- line items
    raw_items = inv.get("line_items") or []
    if not raw_items:
        flags.append(_f("missing_field", "warning", "line_items", "No line items were extracted; line-level checks could not be performed."))

    line_sum = ZERO
    incomplete_lines = False
    for i, it in enumerate(raw_items, start=1):
        if _is_blank(it.get("name")):
            flags.append(_f("missing_field", "warning", f"line_items[{i}].name", f"Item {i}: description/name is missing."))
        q = _d(it.get("quantity"))
        r = _d(it.get("rate"))
        line_disc = _d(it.get("discount"))
        a = _d(it.get("amount"))
        hsn = it.get("hsn")
        if hsn and not re.fullmatch(r"\d{4}|\d{6}|\d{8}", re.sub(r"\s", "", str(hsn))):
            flags.append(_f("hsn_format", "warning", f"line_items[{i}].hsn", f"Item {i}: HSN '{hsn}' should be 4, 6 or 8 digits."))
        if (q is not None and q <= ZERO) or (r is not None and r < ZERO):
            flags.append(_f("bad_number", "warning", f"line_items[{i}]", f"Item {i}: quantity must be positive and rate non-negative."))
        if line_disc is not None and line_disc < ZERO:
            flags.append(_f("bad_number", "warning", f"line_items[{i}].discount", f"Item {i}: discount must be non-negative."))
        if a is not None and a < ZERO:
            flags.append(_f("bad_number", "warning", f"line_items[{i}].amount", f"Item {i}: amount must be non-negative."))

        computed = round_paise(q * r - (line_disc or ZERO)) if (q is not None and r is not None) else None
        if computed is not None and a is not None and abs(computed - round_paise(a)) > LINE_TOLERANCE:
            flags.append(_f("line_amount_mismatch", "warning", f"line_items[{i}]",
                            f"Item {i}: net qty x rate = {computed:.2f} but printed amount is {round_paise(a):.2f}."))

        if computed is not None:
            line_sum += computed
        elif a is not None:
            line_sum += round_paise(a)
        else:
            incomplete_lines = True
            flags.append(_f("incomplete_line_item", "warning", f"line_items[{i}]",
                            f"Item {i}: missing quantity/rate and amount; line total could not be computed."))

    if raw_items and incomplete_lines and taxable is not None:
        flags.append(_f("reconciliation_skipped", "warning", "taxable_value",
                        "Subtotal check skipped because one or more line items are missing quantity, rate, or amount."))

    line_sum_ready = bool(raw_items) and not incomplete_lines

    # ---- invoice-level charges and discounts
    disc = _d(inv.get("discount"))
    freight = _d(inv.get("freight"))
    other_charges = _d(inv.get("other_charges"))
    round_off = _d(inv.get("round_off"))

    for key, val, label in [
        ("taxable_value", taxable, "Taxable value"),
        ("discount", disc, "Discount"),
        ("freight", freight, "Freight"),
        ("other_charges", other_charges, "Other charges"),
        ("total", total, "Total"),
    ]:
        if val is not None and val < ZERO:
            flags.append(_f("bad_number", "warning", key, f"{label} must be non-negative."))

    if round_off is not None and abs(round_off) > MAX_ROUND_OFF:
        flags.append(_f("large_round_off", "warning", "round_off",
                        f"Round-off amount ({round_off:+.2f}) exceeds Rs {MAX_ROUND_OFF:.2f}."))

    adj_values = []
    if disc is not None and disc != ZERO:
        adj_values.append(-disc)
    if freight is not None and freight != ZERO:
        adj_values.append(freight)
    if other_charges is not None and other_charges != ZERO:
        adj_values.append(other_charges)
    partitions = _adjustment_partitions(adj_values)

    # ---- subtotal reconciliation (line_sum vs taxable_value)
    base = None
    post_adj_candidates = [ZERO]
    if line_sum_ready and taxable is not None:
        base = taxable
        matching = [(pre, post) for pre, post in partitions if abs((line_sum + pre) - taxable) <= SUBTOTAL_TOLERANCE]
        if matching:
            post_adj_candidates = list(dict.fromkeys(post for _, post in matching))
        else:
            flags.append(_f("subtotal_mismatch", "error", "taxable_value",
                            f"Line items add up to {line_sum:.2f} (plus/minus charges/discounts) which does not match printed taxable value {taxable:.2f}."))
            post_adj_candidates = list(dict.fromkeys(post for _, post in partitions))
    elif taxable is not None:
        base = taxable
        post_adj_candidates = list(dict.fromkeys(post for _, post in partitions))
    elif line_sum_ready:
        base = line_sum
        post_adj_candidates = [sum(adj_values, ZERO)]

    # ---- tax split and state check
    t = inv.get("tax") or {}
    cgst = _d(t.get("cgst"))
    sgst = _d(t.get("sgst"))
    igst = _d(t.get("igst"))
    cess = _d(t.get("cess"))

    for tax_key, tax_val, tax_label in [
        ("tax.cgst", cgst, "CGST"),
        ("tax.sgst", sgst, "SGST"),
        ("tax.igst", igst, "IGST"),
        ("tax.cess", cess, "Cess"),
    ]:
        if tax_val is not None and tax_val < ZERO:
            flags.append(_f("bad_number", "warning", tax_key, f"{tax_label} must be non-negative."))

    cgst_v = cgst or ZERO
    sgst_v = sgst or ZERO
    igst_v = igst or ZERO
    cess_v = cess or ZERO
    tax_total = cgst_v + sgst_v + igst_v + cess_v

    if igst_v > ZERO and (cgst_v > ZERO or sgst_v > ZERO):
        flags.append(_f("tax_mixed", "error", "tax", "Both IGST and CGST/SGST are charged; only one type is allowed."))
    if (cgst_v > ZERO or sgst_v > ZERO) and abs(cgst_v - sgst_v) > PAISE_TOLERANCE:
        flags.append(_f("cgst_sgst_unequal", "warning", "tax", f"CGST ({cgst_v:.2f}) and SGST ({sgst_v:.2f}) should be equal."))

    s_state = _state_of(inv.get("seller_gstin"))
    b_state = _state_of(inv.get("buyer_gstin"), inv.get("place_of_supply"))
    if s_state and b_state:
        if s_state == b_state and igst_v > ZERO:
            flags.append(_f("tax_type_mismatch", "error", "tax", "Seller and buyer are in the same state, so CGST+SGST applies, but IGST is charged."))
        if s_state != b_state and (cgst_v > ZERO or sgst_v > ZERO):
            flags.append(_f("tax_type_mismatch", "error", "tax", "Seller and buyer are in different states, so IGST applies, but CGST/SGST is charged."))
    else:
        if not b_state:
            flags.append(_f("tax_state_unverified", "warning", "place_of_supply",
                            "Intra-state vs inter-state tax type could not be verified because buyer GSTIN and place of supply are missing or unrecognized."))
        elif not s_state and _is_blank(inv.get("seller_gstin")):
            flags.append(_f("tax_state_unverified", "warning", "seller_gstin",
                            "Intra-state vs inter-state tax type could not be verified because seller GSTIN is missing."))

    # ---- grand total reconciliation
    if total is None or base is None:
        if total is not None and base is None:
            flags.append(_f("reconciliation_skipped", "warning", "total",
                            "Grand total could not be reconciled because taxable value and computable line items are missing."))
        elif total is None:
            flags.append(_f("reconciliation_skipped", "warning", "total",
                            "Grand total could not be reconciled because total is missing."))
    else:
        total_tol = EXACT_TOTAL_TOLERANCE if round_off is not None else TOTAL_TOLERANCE
        ro_v = round_off or ZERO
        candidates = [round_paise(base + tax_total + ro_v + p_adj) for p_adj in post_adj_candidates]
        if not any(abs(exp - total) <= total_tol for exp in candidates):
            closest = min(candidates, key=lambda exp: abs(exp - total))
            flags.append(_f("total_mismatch", "error", "total",
                            f"Base {base:.2f} + tax {tax_total:.2f} + adjustments/round-off = {closest:.2f}, but printed total is {total:.2f} (difference {total - closest:+.2f})."))

    return flags


def status_of(flags) -> str:
    return "needs_review" if any(f["severity"] in ("error", "warning") for f in flags) else "verified"
