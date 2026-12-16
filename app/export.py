import csv
import io

from openpyxl import Workbook

COLUMNS = ["file", "invoice_number", "invoice_date", "seller_name", "seller_gstin", "buyer_name", "buyer_gstin",
           "place_of_supply", "line_no", "item_name", "hsn", "quantity", "rate", "line_discount", "amount",
           "discount", "freight", "other_charges", "taxable_value", "cgst", "sgst", "igst", "cess",
           "round_off", "total", "status", "flags"]


def _safe(v):
    # stop spreadsheet formula injection from text pulled out of untrusted documents
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def rows(items):
    for it in items:
        inv, tax = it.get("invoice") or {}, (it.get("invoice") or {}).get("tax") or {}
        flags = "; ".join(f"[{f['severity']}] {f['message']}" for f in it.get("flags", []))
        base = [it.get("filename"), inv.get("invoice_number"), inv.get("invoice_date"), inv.get("seller_name"),
                inv.get("seller_gstin"), inv.get("buyer_name"), inv.get("buyer_gstin"), inv.get("place_of_supply")]
        tail = [inv.get("discount"), inv.get("freight"), inv.get("other_charges"), inv.get("taxable_value"),
                tax.get("cgst"), tax.get("sgst"), tax.get("igst"), tax.get("cess"), inv.get("round_off"),
                inv.get("total"), it.get("status"), flags]
        lines = inv.get("line_items") or [{}]
        for n, li in enumerate(lines, 1):
            has_line = bool(li)
            yield [_safe(x) for x in base + [n if has_line else None, li.get("name"), li.get("hsn"),
                                              li.get("quantity"), li.get("rate"), li.get("discount"),
                                              li.get("amount")] + tail]


def to_csv(items) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    w.writerows(rows(items))
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens it correctly


def to_xlsx(items) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"
    ws.append(COLUMNS)
    for r in rows(items):
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
