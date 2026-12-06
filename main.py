from io import BytesIO
import os
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from PIL import Image
from pydantic import BaseModel
import pypdf
import pytesseract

if os.name == "nt":
    default_win_tesseract = r"C:\Users\HP\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"
    if os.path.exists(default_win_tesseract):
        pytesseract.pytesseract.tesseract_cmd = default_win_tesseract

app = FastAPI(title="M.S.H AutoFill Pro")


class PinVerifyRequest(BaseModel):
    pin: str = ""


def get_configured_pin() -> str:
    return (os.environ.get("PORTAL_PIN") or "").strip()


def verify_pin_value(provided_pin: str | None) -> None:
    expected_pin = get_configured_pin()
    if not expected_pin:
        return
    clean_provided = (provided_pin or "").strip()
    if clean_provided != expected_pin:
        raise HTTPException(status_code=401, detail="Galat PIN hai. Kripya sahi PIN daalein.")


def read_document_bytes(filename: str, data: bytes) -> str:
    ext = filename.split(".")[-1].lower() if "." in filename else ""
    if ext in ["jpg", "jpeg", "png"]:
        img = Image.open(BytesIO(data))
        return pytesseract.image_to_string(img)
    elif ext == "pdf":
        reader = pypdf.PdfReader(BytesIO(data))
        return "\n".join([(page.extract_text() or "") for page in reader.pages])
    raise ValueError("Unsupported file format. Please upload PDF, PNG, or JPG.")


def extract_after_colon_dash(text: str) -> list[dict]:
    items = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or ":-" not in line:
            continue
        parts = line.split(":-", 1)
        label = " ".join(parts[0].strip().split())
        value = " ".join(parts[1].strip().split())
        if value:
            items.append({
                "label": label if label else "Field",
                "value": value
            })
    return items


@app.get("/", response_class=HTMLResponse)
async def serve_portal():
    html_path = os.path.join(os.path.dirname(__file__), "index.html")
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@app.post("/api/verify-pin")
async def verify_pin_endpoint(payload: PinVerifyRequest):
    expected_pin = get_configured_pin()
    if not expected_pin:
        return {"ok": True, "pin_required": False}
    clean_provided = (payload.pin or "").strip()
    if clean_provided != expected_pin:
        raise HTTPException(status_code=401, detail="Galat PIN hai. Kripya sahi PIN daalein.")
    return {"ok": True, "pin_required": True}


@app.post("/api/extract")
async def extract_document(
    file: UploadFile = File(...),
    x_portal_pin: str | None = Header(default=None, alias="X-Portal-Pin")
):
    verify_pin_value(x_portal_pin)

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded.")

    data = await file.read()
    if len(data) > 200 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File exceeds 200 MB limit.")

    try:
        raw_text = read_document_bytes(file.filename, data)
        parsed_items = extract_after_colon_dash(raw_text)
        return {
            "filename": file.filename,
            "size_bytes": len(data),
            "raw_text": raw_text,
            "parsed_items": parsed_items
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt(request: Request):
    base_url = str(request.base_url).rstrip("/")
    return f"User-agent: *\nAllow: /\nSitemap: {base_url}/sitemap.xml\n"


@app.get("/sitemap.xml")
async def sitemap_xml(request: Request):
    base_url = str(request.base_url).rstrip("/")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{base_url}/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>"""
    return Response(content=xml, media_type="application/xml")