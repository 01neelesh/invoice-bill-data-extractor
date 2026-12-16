"""Creates 20 synthetic Indian GST invoices (10 clean PDFs, 10 simulated phone photos) + ground truth.
All names, GSTINs and numbers are fictional. GSTINs get a correct check digit so they pass validation
(except on purpose in the defect cases)."""
import json
import random
import string
import sys
from datetime import date, timedelta
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, black, white
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.validators import gstin_checksum  # noqa: E402

OUT = Path(__file__).parent.parent / "samples"
NAMES = ["Shree Ganesh Traders", "Mathura Agro Industries", "Brij Bhoomi Textiles", "Sunrise Electronics", "Kaveri Stationers",
         "Narmada Home Furnishings", "Himalaya Organics Pvt Ltd", "Radhey Enterprises", "Taj City Distributors", "Ganga Solar Solutions",
         "Aravali Hardware Co", "Yamuna Foods LLP", "Pragati Office Supplies", "Deccan Tools & Machinery", "Lotus Packaging Works"]
STATES = {"09": "Uttar Pradesh", "07": "Delhi", "27": "Maharashtra", "29": "Karnataka", "08": "Rajasthan", "24": "Gujarat", "33": "Tamil Nadu"}
CITIES = {"09": "Mathura", "07": "New Delhi", "27": "Pune", "29": "Bengaluru", "08": "Jaipur", "24": "Surat", "33": "Chennai"}
ITEMS = [("Cotton Bedsheet Set", "6302", (450, 900), 5), ("Steel Water Bottle 1L", "7323", (250, 600), 12),
         ("LED Bulb 9W", "8539", (60, 150), 12), ("Wooden Study Table", "9403", (3500, 9000), 18),
         ("Basmati Rice 25kg", "1006", (1400, 2200), 5), ("A4 Paper Ream", "4802", (220, 320), 12),
         ("Laptop Bag", "4202", (700, 1800), 18), ("Mobile Charger 20W", "8504", (300, 900), 18),
         ("Solar Lantern", "8513", (900, 2200), 12), ("Notebook Pack of 12", "4820", (240, 480), 12),
         ("Hand Soap 500ml", "3401", (90, 180), 18), ("Ceramic Tiles Box", "6907", (500, 1100), 28),
         ("Plastic Storage Bin", "3923", (180, 420), 18), ("Ball Pen Box of 50", "9608", (150, 280), 12)]
DEFECTS = {15: "tax_type_mismatch", 16: "gstin_checksum", 17: "total_mismatch", 18: "gstin_format", 19: "total_mismatch"}


def gstin(rng, state):
    pan = "".join(rng.choices(string.ascii_uppercase, k=5)) + "".join(rng.choices(string.digits, k=4)) + rng.choice(string.ascii_uppercase)
    g14 = state + pan + "1Z"
    return g14 + gstin_checksum(g14)


def make_case(i):
    rng = random.Random(1000 + i)
    s_state = rng.choice(list(STATES))
    intra = rng.random() < 0.5
    if DEFECTS.get(i) == "tax_type_mismatch":
        intra = True  # same-state supply, but the invoice wrongly charges IGST
    b_state = s_state if intra else rng.choice([s for s in STATES if s != s_state])
    sn, bn = rng.sample(NAMES, 2)
    items, taxable, tax = [], 0.0, 0.0
    for name, hsn, (lo, hi), gst in rng.sample(ITEMS, rng.randint(2, 6)):
        q, r = rng.randint(1, 20), float(rng.randint(lo, hi))
        items.append({"name": name, "hsn": hsn, "quantity": float(q), "rate": r, "gst": gst})
        taxable += q * r
        tax += q * r * gst / 100
    cgst = sgst = igst = 0.0
    if intra:
        cgst = sgst = round(tax / 2, 2)
    else:
        igst = round(tax, 2)
    raw = taxable + cgst + sgst + igst
    total = float(round(raw))
    inv = {
        "seller_name": sn, "seller_gstin": gstin(rng, s_state), "buyer_name": bn, "buyer_gstin": gstin(rng, b_state),
        "invoice_number": rng.choice(["INV/26-27/{:04d}", "SI-{:05d}", "B{:04d}/2026"]).format(rng.randint(1, 9999)),
        "invoice_date": (date(2026, 4, 1) + timedelta(days=rng.randint(0, 230))).isoformat(),
        "line_items": [{k: v for k, v in it.items() if k != "gst"} for it in items], "_gst": [it["gst"] for it in items],
        "taxable_value": round(taxable, 2), "tax": {"cgst": cgst, "sgst": sgst, "igst": igst},
        "round_off": round(total - raw, 2), "total": total,
    }
    expected = []
    kind = DEFECTS.get(i)
    if kind == "tax_type_mismatch":
        inv["tax"] = {"cgst": 0.0, "sgst": 0.0, "igst": round(tax, 2)}
    elif kind == "gstin_checksum":
        g = inv["seller_gstin"]
        inv["seller_gstin"] = g[:14] + next(c for c in "ABCDEFGH" if c != g[14])
    elif kind == "total_mismatch":
        inv["total"] = total + rng.choice([100.0, 250.0, 500.0, 1000.0])
    elif kind == "gstin_format":
        inv["buyer_gstin"] = inv["buyer_gstin"][:13]
    if kind:
        expected = [kind]
    # fix tax_type case so seller/buyer states really are equal and tax is consistent
    if kind == "tax_type_mismatch":
        t = round(tax, 2)
        raw2 = taxable + t
        inv["total"] = float(round(raw2)); inv["round_off"] = round(inv["total"] - raw2, 2)
    return inv, expected, s_state, b_state


def fmt_date(iso, style):
    d = date.fromisoformat(iso)
    return [d.strftime("%d/%m/%Y"), d.strftime("%d-%b-%Y"), d.strftime("%d.%m.%Y")][style]


def draw_pdf(path, inv, s_state, b_state, style):
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    accent = [HexColor("#1f3a5f"), HexColor("#7a2e2e"), HexColor("#2d5a3d")][style % 3]
    if style % 2 == 0:
        c.setFillColor(accent); c.rect(0, H - 90, W, 90, fill=1, stroke=0); c.setFillColor(white)
    else:
        c.setFillColor(black)
    c.setFont("Helvetica-Bold", 20); c.drawString(40, H - 45, inv["seller_name"])
    c.setFont("Helvetica", 9); c.drawString(40, H - 62, f"{CITIES[s_state]}, {STATES[s_state]}  |  GSTIN: {inv['seller_gstin']}")
    c.setFont("Helvetica-Bold", 14); c.drawRightString(W - 40, H - 45, "TAX INVOICE")
    c.setFillColor(black); c.setFont("Helvetica", 10)
    label = ["Invoice No", "Bill No", "Tax Inv. No"][style % 3]
    c.drawString(40, H - 120, f"{label}: {inv['invoice_number']}")
    c.drawString(40, H - 135, f"Date: {fmt_date(inv['invoice_date'], style % 3)}")
    c.drawString(320, H - 120, "Bill To:"); c.setFont("Helvetica-Bold", 10); c.drawString(320, H - 135, inv["buyer_name"])
    c.setFont("Helvetica", 9); c.drawString(320, H - 149, f"{CITIES[b_state]}, {STATES[b_state]}")
    c.drawString(320, H - 162, f"GSTIN: {inv['buyer_gstin']}")
    c.drawString(320, H - 175, f"Place of Supply: {b_state}-{STATES[b_state]}")
    y = H - 215
    cols = [("S.No", 40, "l"), ("Description", 70, "l"), ("HSN", 270, "l"), ("Qty", 345, "r"), ("Rate", 415, "r"), ("GST%", 460, "r"), ("Amount", 555, "r")]
    c.setFillColor(accent); c.rect(35, y - 5, W - 70, 20, fill=1, stroke=0); c.setFillColor(white); c.setFont("Helvetica-Bold", 9)
    for t, x, a in cols:
        (c.drawRightString if a == "r" else c.drawString)(x, y, t)
    c.setFillColor(black); c.setFont("Helvetica", 9); y -= 22
    for n, (it, g) in enumerate(zip(inv["line_items"], inv["_gst"]), 1):
        amt = it["quantity"] * it["rate"]
        vals = [str(n), it["name"], it["hsn"], f"{it['quantity']:.0f}", f"{it['rate']:,.2f}", f"{g}%", f"{amt:,.2f}"]
        for (t, x, a), v in zip(cols, vals):
            (c.drawRightString if a == "r" else c.drawString)(x, y, v)
        c.setStrokeColor(HexColor("#cccccc")); c.line(35, y - 6, W - 35, y - 6); y -= 20
    y -= 15
    rows = [("Taxable Value", inv["taxable_value"])]
    t = inv["tax"]
    if t["cgst"] or t["sgst"]:
        rows += [("CGST", t["cgst"]), ("SGST", t["sgst"])]
    if t["igst"]:
        rows += [("IGST", t["igst"])]
    rows += [("Round Off", inv["round_off"])]
    for lab, v in rows:
        c.setFont("Helvetica", 10); c.drawString(380, y, lab); c.drawRightString(555, y, f"{v:,.2f}"); y -= 16
    c.setFont("Helvetica-Bold", 12); c.drawString(380, y - 4, "Grand Total (Rs.)"); c.drawRightString(555, y - 4, f"{inv['total']:,.2f}")
    c.setFont("Helvetica", 8); c.drawString(40, 60, "Goods once sold will not be taken back. Subject to local jurisdiction. This is a computer generated sample invoice.")
    c.save()


def _coeffs(dst, src):
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        B += [u, v]
    return np.linalg.solve(np.array(A, float), np.array(B, float))


def to_photo(pdf, out, rng):
    pix = fitz.open(pdf)[0].get_pixmap(dpi=110)
    page = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    w, h = page.size
    bg = Image.new("RGB", (w + 220, h + 220), tuple(rng.randint(40, 110) for _ in range(3)))
    bg.paste(page, (110, 110))
    W, H = bg.size
    j = lambda m: rng.randint(-m, m)
    dst = [(j(50), j(50)), (W + j(50), j(40)), (W + j(40), H + j(50)), (j(50), H + j(40))]
    img = bg.transform((W, H), Image.PERSPECTIVE, _coeffs(dst, [(0, 0), (W, 0), (W, H), (0, H)]), Image.BICUBIC, fillcolor=(30, 30, 30))
    img = img.rotate(rng.uniform(-4, 4), expand=False, fillcolor=(30, 30, 30))
    arr = np.asarray(img, float)
    grad = np.linspace(rng.uniform(0.75, 0.95), rng.uniform(1.0, 1.1), W)[None, :, None]
    arr = np.clip(arr * grad + np.random.default_rng(rng.randint(0, 9999)).normal(0, 6, arr.shape), 0, 255)
    img = Image.fromarray(arr.astype("uint8")).filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.9)))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.85, 1.05))
    img.save(out, "JPEG", quality=rng.randint(55, 72))


def main():
    OUT.mkdir(exist_ok=True)
    truth = []
    for i in range(1, 21):
        inv, expected, s, b = make_case(i)
        style = i % 3
        pdf = OUT / f"inv_{i:02d}.pdf"
        draw_pdf(pdf, inv, s, b, style)
        rng = random.Random(i)
        if i % 2 == 0:
            f = f"inv_{i:02d}.jpg"; to_photo(pdf, OUT / f, rng); pdf.unlink()
        else:
            f = pdf.name
        gt = {k: v for k, v in inv.items() if k != "_gst"}
        gt["place_of_supply"] = f"{b}-{STATES[b]}"
        truth.append({"id": i, "file": f, "type": "photo" if i % 2 == 0 else "pdf", "expected_flags": expected, "truth": gt})
    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=1))
    print("Wrote", len(truth), "cases to", OUT)


if __name__ == "__main__":
    main()
