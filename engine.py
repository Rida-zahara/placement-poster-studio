import copy
import json
import re
import zipfile
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

BASE = Path(__file__).parent
TEMPLATES_DIR = BASE / "templates"
TEMPLATES_DIR.mkdir(exist_ok=True)

# Fields drawn as text on the poster, in the order they appear in the editor
TEXT_FIELDS = ["name", "role", "company", "qualification", "course", "department", "batch"]
# Everything extracted from a message (link feeds the QR code, it is not drawn as text)
RECORD_FIELDS = TEXT_FIELDS + ["link"]

# Bump this whenever the default text positions change. Saved templates with an
# older version are upgraded to the current default text positions on load.
LAYOUT_VERSION = 2

LABELS = {
    "name": "Student name",
    "role": "Position / role",
    "company": "Placed company",
    "qualification": "Qualification",
    "course": "Course",
    "department": "Department",
    "batch": "Batch",
    "link": "LinkedIn / portfolio link",
}

SAMPLE_RECORD = {
    "name": "Amrutha K",
    "role": "Software Engineer",
    "company": "MRV Technologies",
    "qualification": "Bachelor’s Degree",
    "course": "B.Tech",
    "department": "CSE",
    "batch": "2023 – 2027",
    "link": "https://linkedin.com/in/amrutha-k",
}

# Positions are percentages of the poster (y is the vertical centre of each line).
# Font sizes are percentages of the poster width. Rows are spaced so none overlap.
DEFAULT_LAYOUT = {
    "photo": {"x": 50, "y": 27, "size": 20, "style": "circle"},
    "qr": {"x": 86, "y": 90, "size": 10},
    "fields": {
        "name":          {"x": 50, "y": 50.0, "size": 6.5, "min_size": 3.0, "max_width": 80, "color": "#1B1B1B"},
        "role":          {"x": 50, "y": 57.0, "size": 3.6, "min_size": 2.2, "max_width": 70, "color": "#3A3A3A"},
        "company":       {"x": 50, "y": 63.5, "size": 4.8, "min_size": 2.8, "max_width": 80, "color": "#0E6BA8"},
        "qualification": {"x": 50, "y": 70.0, "size": 3.0, "min_size": 2.0, "max_width": 70, "color": "#3A3A3A"},
        "course":        {"x": 50, "y": 75.0, "size": 3.0, "min_size": 2.0, "max_width": 70, "color": "#3A3A3A"},
        "department":    {"x": 50, "y": 79.5, "size": 3.0, "min_size": 2.0, "max_width": 60, "color": "#3A3A3A"},
        "batch":         {"x": 50, "y": 85.0, "size": 2.8, "min_size": 2.0, "max_width": 45, "color": "#666666"},
    },
}

FONT_CANDIDATES = [
    BASE / "fonts" / "Poppins-Bold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]

# Optional features: the app runs without them and reports their status in the sidebar.
try:
    import qrcode
except ImportError:
    qrcode = None

try:
    from rembg import remove as _rembg_remove
except ImportError:
    _rembg_remove = None

try:
    import fitz  # PyMuPDF, used to read PDF templates exported from Canva
except ImportError:
    fitz = None

QR_AVAILABLE = qrcode is not None
REMBG_AVAILABLE = _rembg_remove is not None
PDF_AVAILABLE = fitz is not None


# ---------- fonts ----------

@lru_cache(maxsize=128)
def _font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)  # Pillow >= 10.1


def _fit_font(draw, text, max_px, min_px, max_width):
    """Shrink the font until the text fits the allowed width."""
    size = max_px
    while size > min_px:
        font = _font(size)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return _font(min_px)


# ---------- backgrounds ----------

def load_background(data: bytes, filename: str, max_side: int = 2400) -> Image.Image:
    """Load a PNG, JPG, WEBP, or PDF (first page, e.g. a Canva export) as an RGB image."""
    if filename.lower().endswith(".pdf"):
        if fitz is None:
            raise RuntimeError("PDF support needs PyMuPDF. Run: pip install pymupdf")
        with fitz.open(stream=data, filetype="pdf") as doc:
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(3, 3), alpha=True)  # about 216 DPI
            img = Image.frombytes("RGBA", [pix.width, pix.height], pix.samples)
    else:
        img = Image.open(BytesIO(data)).convert("RGBA")

    # Flatten transparency onto white so transparent areas don't turn black
    flat = Image.new("RGB", img.size, (255, 255, 255))
    flat.paste(img, mask=img.getchannel("A"))

    if max(flat.size) > max_side:
        flat.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return flat


def blank_canvas(w=1080, h=1350):
    return Image.new("RGB", (w, h), (248, 249, 252))


def starter_background(w=1080, h=1350):
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    top, bottom = (255, 255, 255), (214, 234, 246)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    draw.rectangle((0, 0, w, 18), fill=(14, 107, 168))
    draw.rectangle((0, h - 18, w, h), fill=(14, 107, 168))
    return img


# ---------- photos ----------

def remove_background(photo_bytes: bytes) -> bytes:
    if _rembg_remove is None:
        raise RuntimeError("rembg is not installed")
    return _rembg_remove(photo_bytes)


def _circle_photo(photo_bytes: bytes, d: int) -> Image.Image:
    img = ImageOps.fit(Image.open(BytesIO(photo_bytes)).convert("RGBA"), (d, d))
    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d - 1, d - 1), fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    ImageDraw.Draw(img).ellipse(
        (0, 0, d - 1, d - 1), outline="#FFFFFF", width=max(4, d // 40)
    )
    return img


def _cutout_photo(photo_bytes: bytes, d: int) -> Image.Image:
    img = Image.open(BytesIO(photo_bytes)).convert("RGBA")
    img.thumbnail((d, d), Image.Resampling.LANCZOS)
    return img


def _placeholder_photo(d: int) -> Image.Image:
    out = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse((0, 0, d - 1, d - 1), fill=(218, 224, 232, 255))
    return out


# ---------- QR ----------

def make_qr(url: str, d: int):
    if not qrcode or not url:
        return None
    qr = qrcode.QRCode(border=1, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1B1B1B", back_color="white").convert("RGB")
    return img.resize((d, d), Image.Resampling.LANCZOS)


# ---------- rendering ----------

def render_poster(background, record, photo_bytes, layout, style=None):
    poster = background.convert("RGBA").copy()
    W, H = poster.size

    # Photo
    ph = layout["photo"]
    style = style or ph.get("style", "circle")
    d = int(ph["size"] / 100 * W)
    cx, cy = int(ph["x"] / 100 * W), int(ph["y"] / 100 * H)
    if photo_bytes:
        photo = _cutout_photo(photo_bytes, d) if style == "cutout" else _circle_photo(photo_bytes, d)
    else:
        photo = _placeholder_photo(d)
    poster.alpha_composite(photo, (cx - photo.width // 2, cy - photo.height // 2))

    # QR code from the student's link
    qr_cfg = layout.get("qr")
    link = str(record.get("link") or "").strip()
    if qr_cfg and link:
        qd = int(qr_cfg["size"] / 100 * W)
        qr = make_qr(link, qd)
        if qr is not None:
            poster.paste(qr, (int(qr_cfg["x"] / 100 * W) - qd // 2, int(qr_cfg["y"] / 100 * H) - qd // 2))

    # Text fields
    draw = ImageDraw.Draw(poster)
    for key in TEXT_FIELDS:
        text = str(record.get(key) or "").strip()
        f = layout["fields"].get(key)
        if not text or f is None:
            continue
        font = _fit_font(
            draw,
            text,
            max_px=int(f["size"] / 100 * W),
            min_px=int(f["min_size"] / 100 * W),
            max_width=int(f["max_width"] / 100 * W),
        )
        draw.text(
            (int(f["x"] / 100 * W), int(f["y"] / 100 * H)),
            text,
            font=font,
            fill=f["color"],
            anchor="mm",
        )
    return poster.convert("RGB")


# ---------- rule-based message parsing ----------

def _norm_label(text: str) -> str:
    """'Position / Role' -> 'positionrole', 'Placed Company' -> 'placedcompany'."""
    return re.sub(r"[^a-z]", "", text.lower())


KEY_ALIASES = {
    "name": {"name", "student", "studentname", "fullname"},
    "role": {"role", "position", "positionrole", "designation", "jobtitle", "post"},
    "company": {"company", "placedcompany", "placedat", "employer", "organization", "organisation", "recruiter"},
    "qualification": {"qualification", "qual", "degree"},
    "course": {"course", "program", "programme", "stream"},
    "department": {"department", "dept", "branch", "specialization", "specialisation"},
    "batch": {"batch", "year", "batchyear", "passingyear", "graduationyear"},
    "link": {"link", "linkedin", "portfolio", "profile", "url"},
}
ALIAS_LOOKUP = {alias: key for key, aliases in KEY_ALIASES.items() for alias in aliases}

LINE_RE = re.compile(r"^\s*[-*•]?\s*([A-Za-z][A-Za-z /&().]{1,40}?)\s*[:=\-–]\s*(.+?)\s*$")
BLOCK_SPLIT_RE = re.compile(r"\n\s*\n+|^\s*[-*_]{3,}\s*$", flags=re.M)


def parse_message(text: str) -> list[dict]:
    """
    Turn a pasted message into student records.
    Blank lines or '---' separate students. Each line is 'Key: value'.
    A keyless first line in a block is treated as the student's name.
    """
    records = []
    for block in BLOCK_SPLIT_RE.split(text or ""):
        if not block or not block.strip():
            continue
        rec = {k: "" for k in RECORD_FIELDS}
        loose = []
        for raw in block.splitlines():
            line = raw.strip()
            if not line:
                continue
            m = LINE_RE.match(line)
            field = ALIAS_LOOKUP.get(_norm_label(m.group(1))) if m else None
            if field:
                rec[field] = m.group(2).strip()
            else:
                loose.append(line)
        if not rec["name"] and loose:
            rec["name"] = loose.pop(0)
        if not rec["link"]:
            url = next((l for l in loose if re.search(r"https?://|linkedin\.com", l)), None)
            if url:
                rec["link"] = url
        if rec["name"]:
            records.append(rec)
    return records


# ---------- template storage ----------

def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "student"


def list_templates() -> dict[str, str]:
    """Returns {display name: folder id}."""
    result = {}
    for folder in sorted(TEMPLATES_DIR.iterdir()):
        meta = folder / "layout.json"
        if meta.exists():
            data = json.loads(meta.read_text(encoding="utf-8"))
            result[data["name"]] = folder.name
    return result


def load_template(tid: str):
    folder = TEMPLATES_DIR / tid
    data = json.loads((folder / "layout.json").read_text(encoding="utf-8"))
    bg = Image.open(folder / "background.png").convert("RGB")
    layout = data["layout"]

    # Older templates get the current default text positions, so rows never overlap.
    # Photo and QR positions are kept as saved.
    if layout.get("layout_version") != LAYOUT_VERSION:
        layout["fields"] = copy.deepcopy(DEFAULT_LAYOUT["fields"])
        layout["layout_version"] = LAYOUT_VERSION

    layout.setdefault("qr", copy.deepcopy(DEFAULT_LAYOUT["qr"]))
    layout.setdefault("photo", copy.deepcopy(DEFAULT_LAYOUT["photo"]))
    return bg, layout, data["name"]


def save_template(tid: str, name: str, background, layout: dict):
    folder = TEMPLATES_DIR / tid
    folder.mkdir(exist_ok=True)
    if background is not None:
        background.save(folder / "background.png")
    layout = {**layout, "layout_version": LAYOUT_VERSION}
    (folder / "layout.json").write_text(
        json.dumps({"name": name, "layout": layout}, indent=2), encoding="utf-8"
    )


def ensure_starter_template():
    if not list_templates():
        save_template("classic_blue", "Classic Blue", starter_background(), DEFAULT_LAYOUT)


# ---------- export ----------

def make_zip(files: list[tuple[str, bytes]]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, data in files:
            z.writestr(fname, data)
    return buf.getvalue()