"""
Case Study 1 — Parcel images -> shipment data.

Two extraction engines, picked automatically:

1. Local OCR (default, fully free/offline): RapidOCR (ONNX PaddleOCR models)
   reads all text in the photo, then regex heuristics pull out AWB / weight /
   dimensions. OCR cannot *see* scenes, so scene problems are inferred from
   text evidence (no text -> NO_PARCEL, two distinct AWBs -> MULTIPLE_PARCELS).

2. Gemini vision (optional): if GEMINI_API_KEY is set (Google AI Studio free
   tier), each image is classified + extracted by the vision model, which can
   genuinely distinguish "no parcel" / "label blocked by hand" / "partial
   parcel". Falls back to OCR on any API failure.

Status taxonomy (a wrong extraction is worse than an honest flag):
    EXTRACTED         clean, confident read
    NEEDS_REVIEW      values found but confidence low — human should confirm
    NO_PARCEL         nothing resembling a parcel/label in frame
    MULTIPLE_PARCELS  more than one distinct shipment label detected
    PARTIAL_PARCEL    parcel only partly in frame (vision engine)
    LABEL_BLOCKED     label covered by hand/object (vision engine)
    LABEL_UNREADABLE  label present but text cannot be read cleanly
    INVALID_IMAGE     file is not a readable image
"""
import base64
import csv
import json
import os
import re

from PIL import Image

from . import jobs

# ---------------------------------------------------------------- OCR engine

# Small hosts (e.g. Render's free 512MB tier) cannot fit the local OCR models
# in memory — loading them mid-batch gets the instance OOM-killed. With
# LOW_MEMORY_MODE=1 the local reader is never loaded: extraction runs on the
# Gemini vision API alone (cross-checks that need OCR are skipped and noted).
def _low_memory():
    return os.environ.get("LOW_MEMORY_MODE") == "1"


_ocr = None


def _get_ocr():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


# ------------------------------------------------------------- text parsing

# NOTE: OCR text is joined with " | " between boxes; label and value often land
# in different boxes, so separator classes below must allow the "|" delimiter.
AWB_KEYWORD = re.compile(r"\b(AWB|TRACKING|TRACK|WAYBILL|TRK|DOCKET|CN|BARCODE)\b[\s#:NO.|]*([A-Z0-9_-]{8,25})", re.I)
AWB_TOKEN = re.compile(r"\b(?=[A-Z0-9_-]*\d{6,})[A-Z0-9][A-Z0-9_-]{8,24}\b")
WEIGHT = re.compile(r"([\d,]+(?:\.\d+)?)\s*(KG|KGS|G|GM|GMS|GRAMS?)\b", re.I)
# station overlays label the real weight and also print volumetric weight — never confuse them
WEIGHT_LABELED = re.compile(r"\b(?:A\.?\s?W|ACTUAL\s*WEIGHT|WEIGHT|WT)\b[\s:.|]*([\d,]+(?:\.\d+)?)\s*(KG|KGS|GM|GMS|GRAMS?|G)\b", re.I)
VOLUMETRIC = re.compile(r"\b(?:V\.?\s?W|R\.?\s?VOL\w*|VOL\w*)\b[\s:.|]*[\d,]+(?:\.\d+)?\s*(?:KG|KGS|GM|GMS|G)?", re.I)
DIMENSIONS = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*[xX*]\s*(\d{1,3}(?:\.\d+)?)\s*[xX*]\s*(\d{1,3}(?:\.\d+)?)\s*(CM|IN|MM)?", re.I)
# "Dim(L/W/H):0579/0428/0333mm"  (sorter-station overlay)
DIM_SLASH = re.compile(r"DIM\W*L/W/H\W*[\s:.|]*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(MM|CM)?", re.I)
# "Length: 60.300 cm ... Width: 39.900 cm ... Height: 40.300 cm"  and  "L: 56.8 cm W: 55.5 cm H: 18 cm"
DIM_LABELED = re.compile(r"\bL(?:ENGTH)?\b[\s:.|]*(\d+(?:\.\d+)?)\s*(?:CM|MM)?\b.*?"
                         r"\bW(?:IDTH)?\b[\s:.|]*(\d+(?:\.\d+)?)\s*(?:CM|MM)?\b.*?"
                         r"\bH(?:EIGHT)?\b[\s:.|]*(\d+(?:\.\d+)?)\s*(CM|MM)?\b", re.I)
NOISE_TOKENS = re.compile(r"\b(GSTIN|GST|PHONE|MOB|PIN|PINCODE|INVOICE|ORDER)\b", re.I)

# Scanning stations burn telemetry into the frame. Markers split into ones that
# only ever appear in overlays vs ones a courier label may also carry.
STATION_ONLY_MARKERS = re.compile(r"\b(LOCATION|TIME|R\.?\s?VOL|MID|INDEX|BDN|V\.?\s?W)\b", re.I)
ANY_MARKERS = re.compile(r"\b(LOCATION|AWB|LENGTH|WIDTH|HEIGHT|R\.?\s?VOL|WEIGHT|TIME|MID|BARCODE|DIM|BDN|A\.?\s?W|V\.?\s?W|INDEX)\b", re.I)


def _is_station_overlay(texts):
    """True when the shipment data is software-composited into the frame
    (vs printed on a physical label). Requires at least one station-only
    marker so a data-rich courier label is never misclassified."""
    joined = " ".join(texts)
    if not STATION_ONLY_MARKERS.search(joined):
        return False
    return len({m.upper().replace(" ", "").replace(".", "") for m in ANY_MARKERS.findall(joined)}) >= 3


def _resolve_awb_token(token):
    """Compound station codes like '41306503_19109110324251' join a bag code
    and the AWB — pick the AWB-looking segment, never the concatenation."""
    token = token.strip("_-")
    if "_" not in token:
        return token
    segments = [s for s in token.split("_")
                if len(s) >= 9 and sum(c.isdigit() for c in s) >= 6]
    return max(segments, key=len) if segments else ""


def _fmt_num(value):
    return f"{float(value):g}"  # 7.760 -> 7.76, 18.0 -> 18, no precision loss


def _parse_weight(full):
    cleaned = VOLUMETRIC.sub(" ", full)  # drop V.W / R.Vol values before searching
    m = WEIGHT_LABELED.search(cleaned) or WEIGHT.search(cleaned)
    if not m:
        return None
    value, unit = float(m.group(1).replace(",", "")), m.group(2).lower()
    if not unit.startswith("k"):          # grams — express big values in kg
        if value >= 1000:
            return f"{round(value / 1000, 3)} kg"
        return f"{_fmt_num(value)} g"
    return f"{_fmt_num(value)} kg"


def _parse_dimensions(full):
    m = DIMENSIONS.search(full)
    if m:
        unit = (m.group(4) or "cm").lower()
        return f"{m.group(1)}x{m.group(2)}x{m.group(3)} {unit}"
    m = DIM_SLASH.search(full)
    if m:
        vals = [float(m.group(i)) for i in (1, 2, 3)]
        if (m.group(4) or "").lower() == "mm":
            vals = [v / 10 for v in vals]
        return "x".join(_fmt_num(v) for v in vals) + " cm"
    m = DIM_LABELED.search(full)
    if m:
        vals = [float(m.group(i)) for i in (1, 2, 3)]
        if (m.group(4) or "").lower() == "mm":
            vals = [v / 10 for v in vals]
        return "x".join(_fmt_num(v) for v in vals) + " cm"
    return None


def parse_label_text(lines):
    """lines: list of (text, confidence). Returns fields + evidence."""
    full = " | ".join(t for t, _ in lines)
    awbs = []

    for text, conf in lines:
        if NOISE_TOKENS.search(text):
            continue
        m = AWB_KEYWORD.search(text)
        if m:
            tok = _resolve_awb_token(m.group(2).upper())
            if tok:
                awbs.append((tok, conf, True))
    if not any(kw for _, _, kw in awbs):
        for text, conf in lines:
            if NOISE_TOKENS.search(text):
                continue
            for raw in AWB_TOKEN.findall(text.upper().replace(" ", "")):
                tok = _resolve_awb_token(raw)
                if tok:
                    awbs.append((tok, conf, False))

    # de-duplicate while keeping best confidence
    uniq = {}
    for tok, conf, kw in awbs:
        if tok not in uniq or conf > uniq[tok][0]:
            uniq[tok] = (conf, kw)
    awb_list = sorted(uniq.items(), key=lambda kv: -kv[1][0])

    return awb_list, _parse_weight(full), _parse_dimensions(full)


def extract_with_ocr(image_path):
    result, _ = _get_ocr()(str(image_path))
    boxes = [(text, float(conf), box) for box, text, conf in (result or [])]
    lines = [(text, conf) for text, conf, _ in boxes]

    record = {"awb": "", "weight": "", "dimensions": "", "confidence": 0.0,
              "notes": "", "source": "-"}

    if not lines:
        record.update(status="NO_PARCEL", notes="No text detected in frame")
        return record
    overlay = _is_station_overlay([t for t, _ in lines])
    record["source"] = "station_overlay" if overlay else "courier_label"
    if len(lines) < 3:  # a real shipping label always yields several text boxes
        record.update(status="LABEL_UNREADABLE",
                      notes="Barely any readable text — parcel may be blurred, blocked or label-less")
        return record

    awb_list, weight, dims = parse_label_text(lines)
    avg_conf = sum(c for _, c in lines) / len(lines)
    record.update(weight=weight or "", dimensions=dims or "", confidence=round(avg_conf, 2))

    if not awb_list:
        record.update(status="LABEL_UNREADABLE",
                      notes="Text visible but no AWB/tracking pattern found")
        return record

    if len(awb_list) > 1:
        record.update(status="MULTIPLE_PARCELS", weight="", dimensions="",
                      notes="Multiple distinct AWB candidates: " + ", ".join(t for t, _ in awb_list[:4]))
        return record

    awb, (conf, from_keyword) = awb_list[0]
    record["awb"] = awb
    # A truncated physical label reads as a plausible shorter number. Station
    # overlays are software-composited, so framing cannot cut them off — the
    # edge guard only applies to physical labels.
    if not overlay and _touches_edge(awb, boxes, image_path):
        record.update(status="NEEDS_REVIEW",
                      notes="AWB text touches the image border — parcel may be partially in "
                            "frame and the number cut off; verify before use")
        return record
    if conf >= 0.85 and (from_keyword or avg_conf >= 0.85):
        record.update(status="EXTRACTED", notes="")
    else:
        record.update(status="NEEDS_REVIEW",
                      notes=f"Low OCR confidence ({conf:.2f}) — verify before use")
    return record


def _touches_edge(awb, boxes, image_path, margin_frac=0.01):
    """A truncated AWB reads as a plausible shorter number — the worst failure
    mode. If the text box containing the AWB touches the frame border, the
    number may be cut off, so flag instead of trusting it."""
    with Image.open(image_path) as im:
        width, height = im.size
    mx, my = width * margin_frac, height * margin_frac
    for text, _, box in boxes:
        if awb not in text.upper().replace(" ", ""):
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        return (min(xs) <= mx or max(xs) >= width - mx
                or min(ys) <= my or max(ys) >= height - my)
    return False


# ---------------------------------------------------------- Gemini (optional)

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"  # override with GEMINI_MODEL env var
GEMINI_PROMPT = """You are reading a warehouse photo of a courier parcel.
Reply with STRICT JSON only, no markdown:
{"status": one of ["EXTRACTED","NO_PARCEL","MULTIPLE_PARCELS","PARTIAL_PARCEL","LABEL_BLOCKED","LABEL_UNREADABLE"],
 "awb": "tracking/AWB number or empty string",
 "weight": "e.g. '0.5 kg' or empty",
 "dimensions": "e.g. '30x20x10 cm' or empty",
 "notes": "one short sentence"}
Rules: status EXTRACTED only if ONE parcel with a clearly readable AWB.
If unsure of any character in the AWB, use LABEL_UNREADABLE and leave awb empty.
If the parcel or its label is cut off by the frame edge, use PARTIAL_PARCEL and
leave awb empty — the visible digits may be crisp but the number can continue
outside the image.
If the photo is blurred or out of focus enough that any digit could be misread,
use LABEL_UNREADABLE and leave awb empty.
Scanning-station overlays sometimes show a compound code like
41306503_19109110324251 — that is a bag code plus the AWB. Report only the
AWB segment; NEVER join separate numbers or segments into one.
Overlays may list Actual Weight (A.W) and Volumetric Weight (V.W) — report the
actual weight, never the volumetric one.
A wrong extraction is worse than an honest flag."""


def extract_with_gemini(image_path, api_key):
    import requests
    model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    mime = "image/png" if str(image_path).lower().endswith("png") else "image/jpeg"
    payload = {
        "contents": [{"parts": [
            {"text": GEMINI_PROMPT},
            {"inline_data": {"mime_type": mime,
                             "data": base64.b64encode(image_path.read_bytes()).decode()}},
        ]}],
        "generationConfig": {"temperature": 0, "response_mime_type": "application/json"},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    resp = requests.post(url, json=payload, timeout=60,
                         headers={"X-goog-api-key": api_key})
    resp.raise_for_status()
    text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    data = json.loads(text)
    return {
        "status": data.get("status", "LABEL_UNREADABLE"),
        "awb": (data.get("awb") or "").strip().upper(),
        "weight": data.get("weight") or "",
        "dimensions": data.get("dimensions") or "",
        "confidence": "",
        "notes": data.get("notes") or "",
        "source": "-",
    }


# --------------------------------------------------------------- batch runner

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
CSV_COLUMNS = ["image", "status", "awb", "weight", "dimensions", "confidence",
               "source", "notes", "engine"]


def extract_one(path):
    try:
        with Image.open(path) as im:
            im.verify()
    except Exception:
        return {"status": "INVALID_IMAGE", "awb": "", "weight": "", "dimensions": "",
                "confidence": "", "notes": "File is not a readable image",
                "engine": "-", "source": "-"}

    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        try:
            rec = extract_with_gemini(path, api_key)
            rec["engine"] = "gemini"
            if rec["status"] == "EXTRACTED" and rec["awb"]:
                rec = _sanitize_gemini_awb(rec)
            if rec["status"] == "EXTRACTED" and rec["awb"]:
                if _low_memory():
                    rec["notes"] = (rec["notes"] + " (low-memory server: OCR "
                                    "cross-check skipped)").strip()
                else:
                    rec = _cross_check_with_ocr(path, rec)
            return rec
        except Exception as exc:
            if _low_memory():
                return {"status": "NEEDS_REVIEW", "awb": "", "weight": "",
                        "dimensions": "", "confidence": "", "engine": "gemini",
                        "source": "-",
                        "notes": f"AI reader failed ({type(exc).__name__}) and this "
                                 "low-memory server cannot run the local reader — "
                                 "retry, or process this image locally"}
            note = f"Gemini failed ({type(exc).__name__}), used local OCR. "
            rec = extract_with_ocr(path)
            rec["notes"] = note + rec["notes"]
            rec["engine"] = "ocr-fallback"
            return rec

    rec = extract_with_ocr(path)
    rec["engine"] = "ocr"
    return rec


def _sanitize_gemini_awb(rec):
    """Backstop against the model joining separate codes into one 'AWB'."""
    awb = rec["awb"].replace(" ", "")
    if "_" in awb:
        awb = _resolve_awb_token(awb)
        if not awb:
            rec.update(status="NEEDS_REVIEW", awb="",
                       notes=f"Compound code '{rec['awb']}' — could not isolate the AWB segment")
            return rec
        rec["awb"] = awb
    if len(awb) > 20:
        rec.update(status="NEEDS_REVIEW", awb="",
                   notes=f"Suspiciously long AWB read '{awb}' — looks like multiple codes joined; verify manually")
    return rec


def _cross_check_with_ocr(path, rec):
    """Second opinion on a Gemini EXTRACTED read using OCR evidence:
    1. source classification (station overlay vs physical courier label);
    2. edge guard — a physical label cut by the frame reads as a plausible
       shorter number (overlays are composited, so exempt);
    3. superstring check — OCR saw a longer number containing Gemini's read;
    4. disagreement check — OCR confidently read a *different* AWB.
    OCR silence is never treated as contradiction (OCR fails on photos
    Gemini handles fine)."""
    try:
        result, _ = _get_ocr()(str(path))
    except Exception:
        return rec
    boxes = [(text, float(conf), box) for box, text, conf in (result or [])]
    lines = [(text, conf) for text, conf, _ in boxes]
    overlay = _is_station_overlay([t for t, _ in lines])
    rec["source"] = "station_overlay" if overlay else "courier_label"
    awb = rec["awb"].replace(" ", "")

    if not overlay and _touches_edge(awb, boxes, path):
        rec.update(status="NEEDS_REVIEW", awb="",
                   notes="AWB text touches the image border — number may be cut off; "
                         f"Gemini read '{awb}', verify manually")
        return rec

    for text, _, _ in boxes:  # per box — joining boxes would merge unrelated tokens
        for token in AWB_TOKEN.findall(text.upper().replace(" ", "")):
            if _resolve_awb_token(token) == awb:
                continue  # compound code whose AWB segment matches — agreement
            if token != awb and awb in token:
                rec.update(status="NEEDS_REVIEW", awb="",
                           notes=f"Engines disagree: Gemini read '{awb}' but OCR sees a "
                                 f"longer number '{token}' — verify manually")
                return rec

    # OCR's own confident, keyword-anchored read differing from Gemini's is a
    # red flag for hallucination — surface both, decide neither.
    ocr_awbs, _, _ = parse_label_text(lines)
    if ocr_awbs:
        top, (conf, from_keyword) = ocr_awbs[0]
        if (from_keyword and conf >= 0.85 and len(ocr_awbs) == 1
                and top != awb and top not in awb and awb not in top):
            rec.update(status="NEEDS_REVIEW", awb="",
                       notes=f"Engines disagree: Gemini read '{awb}' but OCR reads "
                             f"'{top}' — verify manually")
    return rec


def process_batch(job_id):
    if _low_memory() and not os.environ.get("GEMINI_API_KEY"):
        raise ValueError(
            "This server runs in low-memory mode: the local photo reader is "
            "disabled and no GEMINI_API_KEY is configured. Add the key on the "
            "server, or run the app locally where the local reader works.")
    jdir = jobs.job_dir(job_id)
    images = sorted(p for p in (jdir / "inputs").iterdir() if p.suffix.lower() in IMAGE_EXTS)
    rows = []
    for i, path in enumerate(images, 1):
        jobs.update_progress(job_id, i - 1, len(images), f"Reading {path.name}")
        rec = extract_one(path)
        rec["image"] = path.name
        rows.append(rec)

    out = jdir / "parcel_scan_results.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    jobs.update_progress(job_id, len(images), len(images), "done")
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"rows": rows, "counts": counts, "csv": "parcel_scan_results.csv", "total": len(rows)}
