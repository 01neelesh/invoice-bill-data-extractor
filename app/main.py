import os
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import export
from .extractor import ExtractionError, extract_invoice
from .validators import status_of, validate

app = FastAPI(title="Invoice Extractor")
STATIC = Path(__file__).parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024


def sniff(data: bytes):
    """Trust the file's bytes, not the client-supplied content type."""
    if data[:4] == b"%PDF":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/extract")
def extract(file: UploadFile = File(...)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"File larger than {MAX_BYTES // 1024 // 1024} MB.")
    mime = sniff(data)
    if not mime:
        raise HTTPException(415, "Upload a PDF, JPG, PNG or WEBP file.")
    try:
        inv, usage = extract_invoice(data, mime)
    except ExtractionError as e:
        raise HTTPException(502, str(e))
    invoice = inv.model_dump()
    flags = validate(invoice)
    return {"filename": file.filename, "invoice": invoice, "flags": flags,
            "status": status_of(flags), "usage": usage}


@app.post("/api/validate")
def revalidate(invoice: dict = Body(...)):
    flags = validate(invoice)
    return {"flags": flags, "status": status_of(flags)}


@app.post("/api/export/{fmt}")
def export_file(fmt: str, payload: dict = Body(...)):
    items = payload.get("invoices", [])
    if fmt == "csv":
        return Response(export.to_csv(items), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=invoices.csv"})
    if fmt == "xlsx":
        return Response(export.to_xlsx(items),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=invoices.xlsx"})
    raise HTTPException(404, "Use csv or xlsx.")
