"""
Pages + JSON APIs. Upload endpoints validate input, save files into a job
folder, and hand off to a background thread; the UI polls /api/jobs/<id>.
"""
import json

from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from . import ecr_verification, jobs, notify, parcel_scanner, pnl_monitor

MAX_UPLOAD_MB = 25


# ------------------------------------------------------------------- pages

THEMES = {"console": "", "editorial": "editorial/"}  # template subdir per theme


def page(template):
    """Render the page in the active theme. ?theme=editorial|console switches
    and persists via cookie, so both designs can be compared on the same URLs."""
    def view(request):
        requested = request.GET.get("theme")
        theme = requested or request.COOKIES.get("prozo_theme") or "editorial"
        if theme not in THEMES:
            theme = "editorial"
        resp = render(request, THEMES[theme] + template)
        if requested in THEMES:
            resp.set_cookie("prozo_theme", theme, max_age=30 * 24 * 3600)
        return resp
    return view


index = page("index.html")
case1 = page("parcel_scanner.html")
case2 = page("ecr_compliance.html")
case3 = page("pnl_monitor.html")


# ------------------------------------------------------------------ helpers

def _bad(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


def _save_upload(job_id, upload, filename=None):
    dest = jobs.job_dir(job_id) / "inputs" / (filename or upload.name)
    with dest.open("wb") as fh:
        for chunk in upload.chunks():
            fh.write(chunk)


def _check_size(upload):
    return upload.size <= MAX_UPLOAD_MB * 1024 * 1024


# ------------------------------------------------------------------- case 1

@require_POST
def case1_create(request):
    files = request.FILES.getlist("files")
    if not files:
        return _bad("No images uploaded. Select one or more JPG/PNG files.")
    allowed = parcel_scanner.IMAGE_EXTS
    bad = [f.name for f in files if "." + f.name.rsplit(".", 1)[-1].lower() not in allowed]
    if bad:
        return _bad(f"Unsupported file type: {', '.join(bad[:5])}. Allowed: JPG, PNG, WEBP, BMP.")
    oversized = [f.name for f in files if not _check_size(f)]
    if oversized:
        return _bad(f"File over {MAX_UPLOAD_MB} MB: {', '.join(oversized[:5])}")

    job_id = jobs.create_job("parcel_scan")
    for f in files:
        _save_upload(job_id, f)
    jobs.run_job(job_id, parcel_scanner.process_batch)
    return JsonResponse({"job_id": job_id, "files": len(files)})


# ------------------------------------------------------------------- case 2

@require_POST
def case2_create(request):
    expected = {
        "wagesheet": (".xlsx", ".xls"),
        "pf_ecr": (".pdf",),
        "esic_ecr": (".pdf",),
    }
    uploads = {}
    for field, exts in expected.items():
        f = request.FILES.get(field)
        if not f:
            return _bad(f"Missing file: {field.replace('_', ' ')} — all three files are required.")
        if not f.name.lower().endswith(exts):
            return _bad(f"{field.replace('_', ' ')} must be {' or '.join(exts)} (got '{f.name}')")
        if not _check_size(f):
            return _bad(f"{f.name} is over {MAX_UPLOAD_MB} MB")
        uploads[field] = f

    job_id = jobs.create_job("ecr_check")
    _save_upload(job_id, uploads["wagesheet"], "wagesheet.xlsx")
    _save_upload(job_id, uploads["pf_ecr"], "pf_ecr.pdf")
    _save_upload(job_id, uploads["esic_ecr"], "esic_ecr.pdf")
    jobs.run_job(job_id, ecr_verification.process_job)
    return JsonResponse({"job_id": job_id})


# ------------------------------------------------------------------- case 3

@require_POST
def case3_create(request):
    f = request.FILES.get("data")
    if not f:
        return _bad("No data file uploaded. Provide the daily P&L CSV/Excel.")
    if not f.name.lower().endswith((".csv", ".xlsx", ".xls")):
        return _bad(f"Expected a CSV or Excel file, got '{f.name}'")
    if not _check_size(f):
        return _bad(f"{f.name} is over {MAX_UPLOAD_MB} MB")

    job_id = jobs.create_job("pnl_monitor")
    _save_upload(job_id, f)
    jobs.run_job(job_id, pnl_monitor.process_job)
    return JsonResponse({"job_id": job_id})


@require_POST
def case3_send_digest(request, job_id):
    state = jobs.get_job(job_id)
    if not state or state["kind"] != "pnl_monitor":
        return _bad("Unknown job", 404)
    if state["status"] != "done":
        return _bad("Job is not finished yet")

    try:
        body = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return _bad("Invalid JSON body")
    channel = body.get("channel")
    for_date, text, html = pnl_monitor.build_digest(state["result"], body.get("date"))

    if channel == "slack":
        ok, detail = notify.send_slack(text)
    elif channel == "email":
        to = (body.get("to") or "").strip()
        if "@" not in to:
            return _bad("Provide a valid recipient email address")
        ok, detail = notify.send_email(to, f"FC P&L digest — {for_date}", html, text)
    else:
        return _bad("channel must be 'slack' or 'email'")
    return JsonResponse({"ok": ok, "detail": detail, "date": for_date})


@require_GET
def case3_digest_preview(request, job_id):
    state = jobs.get_job(job_id)
    if not state or state["kind"] != "pnl_monitor" or state["status"] != "done":
        return _bad("Job not found or not finished", 404)
    for_date, text, html = pnl_monitor.build_digest(state["result"], request.GET.get("date"))
    return JsonResponse({"date": for_date, "text": text, "html": html,
                         "channels": notify.channels_available()})


# ------------------------------------------------------------- job plumbing

@require_GET
def job_status(request, job_id):
    state = jobs.get_job(job_id)
    if not state:
        return _bad("Unknown job id", 404)
    return JsonResponse(state)


@require_GET
def job_download(request, job_id, filename):
    if "/" in filename or "\\" in filename or ".." in filename:
        return _bad("Invalid filename")
    path = jobs.job_dir(job_id) / filename
    if not path.exists():
        return _bad("File not found", 404)
    return FileResponse(path.open("rb"), as_attachment=True, filename=filename)

