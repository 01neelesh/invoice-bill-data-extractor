"""Runs the extractor on every sample, compares with ground truth, writes EVAL_REPORT.md.
Usage: python scripts/evaluate.py [--sleep 6] [--limit N]
"""
import argparse
import difflib
import json
import re
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from app.extractor import extract_invoice  # noqa: E402
from app.validators import ZERO, _d, validate  # noqa: E402

HEADER_TEXT = ["seller_name", "buyer_name", "seller_gstin", "buyer_gstin", "invoice_number", "invoice_date"]
HEADER_NUM = ["total", "taxable_value"]
OPTIONAL_NUM = ["discount", "freight", "other_charges", "round_off"]
TAX = ["cgst", "sgst", "igst"]


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def same_text(a, b, fuzzy=False):
    a_n, b_n = norm(a), norm(b)
    if not a_n and not b_n:
        return True
    if not a_n or not b_n:
        return False
    return difflib.SequenceMatcher(None, a_n, b_n).ratio() >= 0.85 if fuzzy else a_n == b_n


def same_num(a, b, tol=Decimal("0.01"), allow_none_as_zero=False):
    """Compare numeric values using Decimal.

    None is only treated as zero when allow_none_as_zero=True (for optional taxes/charges).
    For required fields (total, taxable_value, quantity, rate), None != 0.
    """
    da, db = _d(a), _d(b)
    if allow_none_as_zero:
        da = ZERO if da is None else da
        db = ZERO if db is None else db
    else:
        if da is None and db is None:
            return True
        if da is None or db is None:
            return False
    return abs(da - db) <= tol


def _item_score(p: dict, t: dict) -> float:
    name_ratio = difflib.SequenceMatcher(None, norm(p.get("name")), norm(t.get("name"))).ratio()
    score = 1e-6 + 0.5 * name_ratio
    if same_text(p.get("name"), t.get("name"), fuzzy=True):
        score += 1.0
    if norm(p.get("hsn")) == norm(t.get("hsn")):
        score += 1.0
    if same_num(p.get("quantity"), t.get("quantity"), allow_none_as_zero=False):
        score += 1.0
    if same_num(p.get("rate"), t.get("rate"), allow_none_as_zero=False):
        score += 1.0
    return score


def _max_weight_match(weights: list[list[float]]) -> list[int | None]:
    """Exact maximum-weight 1-to-1 assignment (Hungarian algorithm) from rows to cols."""
    n = len(weights)
    if n == 0:
        return []
    m = len(weights[0])
    if m == 0:
        return [None] * n
    size = max(n, m)
    max_w = max((w for row in weights for w in row), default=0.0)
    cost = [[0.0] * (size + 1)]
    for i in range(size):
        row = [0.0]
        for j in range(size):
            w = weights[i][j] if (i < n and j < m) else 0.0
            row.append(max_w - w)
        cost.append(row)
    u = [0.0] * (size + 1)
    v = [0.0] * (size + 1)
    p = [0] * (size + 1)
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, size + 1):
                if not used[j]:
                    cur = cost[i0][j] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    assign: list[int | None] = [None] * n
    for j in range(1, size + 1):
        i = p[j] - 1
        if 0 <= i < n and 0 <= (j - 1) < m:
            assign[i] = j - 1
    return assign


def compare(pred: dict, truth: dict) -> dict:
    """Returns {field_name: bool} with order-independent line-item matching."""
    r = {}
    for k in HEADER_TEXT:
        r[k] = same_text(pred.get(k), truth.get(k), fuzzy=k.endswith("_name"))
    for k in HEADER_NUM:
        r[k] = same_num(pred.get(k), truth.get(k), allow_none_as_zero=False)
    for k in OPTIONAL_NUM:
        if k == "round_off" and truth.get(k) is None and _d(pred.get(k)) in (None, ZERO):
            continue
        if k != "round_off" and truth.get(k) is None and _d(pred.get(k)) in (None, ZERO):
            continue
        r[k] = same_num(pred.get(k), truth.get(k), allow_none_as_zero=True)

    ptax, ttax = pred.get("tax") or {}, truth.get("tax") or {}
    for k in TAX:
        r[k] = same_num(ptax.get(k), ttax.get(k), allow_none_as_zero=True)
    if ttax.get("cess") is not None or _d(ptax.get("cess")) not in (None, ZERO):
        r["cess"] = same_num(ptax.get("cess"), ttax.get("cess"), allow_none_as_zero=True)

    pi, ti = pred.get("line_items") or [], truth.get("line_items") or []
    r["line_count"] = len(pi) == len(ti)
    weights = [[_item_score(p, t) for p in pi] for t in ti]
    matched = _max_weight_match(weights)
    for n, t in enumerate(ti):
        j = matched[n]
        p = pi[j] if j is not None else {}
        r[f"item{n}.name"] = same_text(p.get("name"), t.get("name"), fuzzy=True)
        r[f"item{n}.hsn"] = norm(p.get("hsn")) == norm(t.get("hsn"))
        r[f"item{n}.quantity"] = same_num(p.get("quantity"), t.get("quantity"), allow_none_as_zero=False)
        r[f"item{n}.rate"] = same_num(p.get("rate"), t.get("rate"), allow_none_as_zero=False)
        if t.get("discount") is not None or _d(p.get("discount")) not in (None, ZERO):
            r[f"item{n}.discount"] = same_num(p.get("discount"), t.get("discount"), allow_none_as_zero=True)
    return r


def group(field):
    return "line_items" if field.startswith("item") or field == "line_count" else field


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "n/a"


def summarize(results: list[dict]) -> dict:
    """Compute evaluation metrics keeping extraction failures in the denominator."""
    total_cases = len(results)
    failed = [r for r in results if r.get("error") is not None]
    succeeded = [r for r in results if r.get("error") is None]

    field_correct = sum(sum(r["fields"].values()) for r in results)
    field_total = sum(len(r["fields"]) for r in results)
    ext_field_correct = sum(sum(r["fields"].values()) for r in succeeded)
    ext_field_total = sum(len(r["fields"]) for r in succeeded)

    invoice_exact = sum(1 for r in results if r.get("error") is None and all(r["fields"].values()))

    by_type = {}
    for t in ("pdf", "photo"):
        rs = [r for r in results if r["type"] == t]
        by_type[t] = (
            sum(sum(r["fields"].values()) for r in rs),
            sum(len(r["fields"]) for r in rs),
            len(rs),
            sum(1 for r in rs if r.get("error") is not None),
        )

    by_field = {}
    for r in results:
        for f, v in r["fields"].items():
            a = by_field.setdefault(group(f), [0, 0])
            a[0] += int(bool(v))
            a[1] += 1

    defects = [r for r in results if r["expected"]]
    defect_detected = sum(1 for r in defects if r.get("error") is None and set(r["expected"]) <= set(r["got"]))

    clean = [r for r in results if not r["expected"]]
    clean_failed = sum(1 for r in clean if r.get("error") is not None)
    false_positives = sum(1 for r in clean if r.get("error") is None and r.get("errors"))
    clean_passed = sum(1 for r in clean if r.get("error") is None and not r.get("errors"))
    clean_warning_only = sum(1 for r in clean if r.get("error") is None and not r.get("errors") and r.get("got"))

    tin = statistics.mean(r["usage"]["tokens_in"] for r in succeeded) if succeeded else 0.0
    tout = statistics.mean(r["usage"]["tokens_out"] for r in succeeded) if succeeded else 0.0
    cost = statistics.mean(r["usage"]["cost_usd"] for r in succeeded) if succeeded else 0.0
    lat = statistics.mean(r["latency"] for r in results) if results else 0.0

    return {
        "total_cases": total_cases,
        "extraction_successes": len(succeeded),
        "extraction_failures": len(failed),
        "field_correct": field_correct,
        "field_total": field_total,
        "ext_field_correct": ext_field_correct,
        "ext_field_total": ext_field_total,
        "invoice_exact": invoice_exact,
        "by_type": by_type,
        "by_field": by_field,
        "defect_total": len(defects),
        "defect_detected": defect_detected,
        "clean_total": len(clean),
        "clean_failed": clean_failed,
        "false_positives": false_positives,
        "clean_passed": clean_passed,
        "clean_warning_only": clean_warning_only,
        "tokens_in": tin,
        "tokens_out": tout,
        "cost_usd": cost,
        "latency": lat,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sleep", type=float, default=6.0, help="seconds between calls (free-tier rate limits)")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    cases = json.loads((ROOT / "samples/ground_truth.json").read_text())
    if args.limit:
        cases = cases[: args.limit]
    mimes = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png"}
    results = []
    for c in cases:
        path = ROOT / "samples" / c["file"]
        t0 = time.time()
        try:
            inv, usage = extract_invoice(path.read_bytes(), mimes[path.suffix])
            pred = inv.model_dump(mode="json")
            err = None
        except Exception as e:
            pred, usage, err = {}, {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}, str(e)
        latency = time.time() - t0
        if err is None:
            cmp = compare(pred, c["truth"])
            flags = validate(pred)
            codes = {f["code"] for f in flags}
            errors = {f["code"] for f in flags if f["severity"] == "error"}
            want = set(c["expected_flags"])
            flag_ok = want <= codes if want else not errors
        else:
            cmp = {k: False for k in compare({}, c["truth"])}
            codes = set()
            errors = set()
            flag_ok = False
        results.append({
            "id": c["id"],
            "file": c["file"],
            "type": c["type"],
            "fields": cmp,
            "flag_ok": flag_ok,
            "expected": sorted(c["expected_flags"]),
            "got": sorted(codes),
            "errors": sorted(errors),
            "latency": latency,
            "usage": usage,
            "error": err,
        })
        ok = sum(cmp.values())
        print(f"{c['file']}: {ok}/{len(cmp)} fields, flags {'OK' if flag_ok else 'WRONG'} {sorted(codes)} {err or ''}")
        time.sleep(args.sleep)
    (ROOT / "eval").mkdir(exist_ok=True)
    (ROOT / "eval/results.json").write_text(json.dumps(results, indent=1))
    write_report(results)


def write_report(results):
    m = summarize(results)
    by_type = m["by_type"]
    L = [
        "# Evaluation report",
        "",
        f"- **Test cases:** {m['total_cases']} ({by_type['pdf'][2]} PDFs, {by_type['photo'][2]} simulated phone photos), all synthetic.",
        f"- **Extraction failures:** {m['extraction_failures']}/{m['total_cases']} ({pct(m['extraction_failures'], m['total_cases'])}) — kept in all denominators below.",
        f"- **Field-level accuracy (all cases):** {pct(m['field_correct'], m['field_total'])} ({m['field_correct']}/{m['field_total']} fields correct; succeeded extractions only: {pct(m['ext_field_correct'], m['ext_field_total'])})",
        f"- **Invoice-level exact accuracy (all cases):** {pct(m['invoice_exact'], m['total_cases'])} ({m['invoice_exact']}/{m['total_cases']}; succeeded extractions only: {pct(m['invoice_exact'], m['extraction_successes'])})",
        f"- **PDF field accuracy:** {pct(by_type['pdf'][0], by_type['pdf'][1])} ({by_type['pdf'][3]} failed) · **Photo field accuracy:** {pct(by_type['photo'][0], by_type['photo'][1])} ({by_type['photo'][3]} failed)",
        f"- **Seeded defect detection rate:** {pct(m['defect_detected'], m['defect_total'])} ({m['defect_detected']}/{m['defect_total']} seeded defects flagged)",
        f"- **Clean-invoice false-positive rate (error flags):** {pct(m['false_positives'], m['clean_total'])} ({m['false_positives']}/{m['clean_total']} clean invoices falsely flagged with errors; {m['clean_passed']}/{m['clean_total']} passed error-free; {m['clean_warning_only']} had warnings only; {m['clean_failed']} failed extraction)",
        f"- **Avg tokens per succeeded request:** {m['tokens_in']:.0f} in / {m['tokens_out']:.0f} out · **Avg latency:** {m['latency']:.1f}s",
        f"- **Cost per 100 succeeded requests:** ~${m['cost_usd'] * 100:.2f} at the configured paid-tier prices (free tier: $0, but rate-limited)",
        "",
        "## Accuracy by field",
        "",
        "| Field | Correct |",
        "|---|---|",
    ]
    L += [f"| {f} | {pct(*v)} ({v[0]}/{v[1]}) |" for f, v in sorted(m["by_field"].items())]
    L += [
        "",
        "## Per case",
        "",
        "| Case | Type | Status | Fields OK | Expected flags | Flags raised | Flag check |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        state = "FAILED" if r.get("error") else "OK"
        L.append(
            f"| {r['file']} | {r['type']} | {state} | {sum(r['fields'].values())}/{len(r['fields'])} | "
            f"{', '.join(r['expected']) or '-'} | {', '.join(r['got']) or '-'} | {'OK' if r['flag_ok'] else 'WRONG'} |"
        )
    L += [
        "",
        "Defect cases are extracted *as printed* (the wrong total stays wrong); success means the validator flags them.",
    ]
    (ROOT / "EVAL_REPORT.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:14]))


if __name__ == "__main__":
    main()
