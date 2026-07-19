"""
Case Study 2 — Wagesheet vs PF/ESIC ECR verification.

Inputs (per job): wagesheet.xlsx, pf_ecr.pdf, esic_ecr.pdf
Output: per-employee verdict for PF and ESIC separately + summary, as an
Excel workbook and JSON for the UI.

Parsing strategy (works on the sample AND on real multi-hundred-page ECRs):
- PF ECR: any text line containing a 12-digit number is treated as a member
  row (UAN). The employee's PF (EE share) is identified as the number on the
  line closest to 12% of another number on the same line (the EPF wage) —
  column order in EPFO PDFs varies, this relation does not. Falls back to the
  5th numeric column (standard EPFO order), then to the last number.
- ESIC ECR: same idea with a 10-digit IP number and IP contribution ~ 0.75%
  of wages (ESIC rounds UP to the next rupee).

Matching tolerance (documented in README):
- Identifiers: compared on digits only.
- Names: normalised (uppercase, punctuation stripped, MR/MRS/SHRI/SMT
  dropped), then fuzzy: token_sort_ratio / token_set_ratio >= 85, or an
  initials rule ("R KUMAR" matches "RAJESH KUMAR"). Below that -> NAME_MISMATCH.
- Amounts: difference <= Rs 2 is treated as rounding, not a mismatch.
"""
import math
import re

import pdfplumber
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from rapidfuzz import fuzz

from . import jobs

AMOUNT_TOLERANCE = 2.0
NAME_THRESHOLD = 85

HONORIFICS = {"MR", "MRS", "MS", "SHRI", "SMT", "KUM"}
# common interchangeable spellings in Indian payroll data
TOKEN_ALIASES = {"MD": "MOHAMMED", "MOHD": "MOHAMMED", "MOHAMMAD": "MOHAMMED", "MOHAMED": "MOHAMMED"}


# ------------------------------------------------------------- name matching

def normalize_name(name):
    name = re.sub(r"[^A-Za-z ]", " ", str(name or "")).upper()
    tokens = [TOKEN_ALIASES.get(t, t) for t in name.split() if t and t not in HONORIFICS]
    return " ".join(tokens)


def initials_compatible(a, b):
    """True when every token of the shorter name matches a token of the longer
    one exactly or as a single-letter initial (R KUMAR ~ RAJESH KUMAR)."""
    ta, tb = a.split(), b.split()
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    used = set()
    for tok in short:
        hit = next((i for i, lt in enumerate(long_)
                    if i not in used and (lt == tok or (len(tok) == 1 and lt.startswith(tok))
                                          or (len(lt) == 1 and tok.startswith(lt)))), None)
        if hit is None:
            return False
        used.add(hit)
    return True


def name_score(a, b):
    a, b = normalize_name(a), normalize_name(b)
    if not a or not b:
        return 0
    score = max(fuzz.token_sort_ratio(a, b), fuzz.token_set_ratio(a, b))
    if score < NAME_THRESHOLD and initials_compatible(a, b):
        score = 90
    return round(score)


# ---------------------------------------------------------- wagesheet parsing

WAGESHEET_COLS = {
    "name": ["name", "employee"],
    "uan": ["uan"],
    "ip": ["ip number", "ip no", "esic no", "ip"],
    "agency": ["agency", "vendor"],
    "state": ["state"],
    "esic_amt": ["esic"],
    "pf_amt": ["pf"],
}


def parse_wagesheet(path):
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    rows = [[c for c in row] for row in ws.iter_rows(values_only=True)]
    header_idx, mapping = None, {}
    for i, row in enumerate(rows[:10]):
        cells = [str(c).strip().lower() if c is not None else "" for c in row]
        m = {}
        for key, aliases in WAGESHEET_COLS.items():
            for j, cell in enumerate(cells):
                if any(cell.startswith(a) or a in cell for a in aliases) and j not in m.values():
                    m[key] = j
                    break
        if {"name", "uan", "ip"} <= set(m):
            header_idx, mapping = i, m
            break
    if header_idx is None:
        raise ValueError("Wagesheet: could not find a header row with Name/UAN/IP Number columns")

    employees = []
    for row in rows[header_idx + 1:]:
        get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else None
        name = get("name")
        if not name or not str(name).strip():
            continue
        employees.append({
            "name": str(name).strip(),
            "uan": re.sub(r"\D", "", str(get("uan") or "")),
            "ip": re.sub(r"\D", "", str(get("ip") or "")),
            "agency": str(get("agency") or "").strip(),
            "state": str(get("state") or "").strip(),
            "esic_amt": _to_amount(get("esic_amt")),
            "pf_amt": _to_amount(get("pf_amt")),
        })
    if not employees:
        raise ValueError("Wagesheet: no employee rows found under the header")
    return employees


def _to_amount(value):
    if value is None:
        return None
    try:
        return round(float(re.sub(r"[^\d.]", "", str(value)) or 0), 2)
    except ValueError:
        return None


# --------------------------------------------------------------- ECR parsing

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text):
    return [float(t.replace(",", "")) for t in NUM.findall(text)]


def _name_from_line(line):
    words = re.findall(r"[A-Za-z]{1,}", line)
    words = [w for w in words if w.upper() not in
             {"UAN", "IP", "NO", "NAME", "MEMBER", "INSURED", "PERSON", "RS"}]
    # real EPFO ECRs print the name twice ("as per ECR" + "as per UAN
    # repository") — collapse when both copies agree
    half = len(words) // 2
    if words and len(words) % 2 == 0 and words[:half] == words[half:]:
        words = words[:half]
    return " ".join(words)


def parse_pf_ecr(path):
    """UAN -> {name, ee_share}. Rows with the same UAN (arrears) are summed."""
    members = {}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for line in (page.extract_text() or "").splitlines():
                m = re.search(r"\b(\d{12})\b", line)
                if not m:
                    continue
                uan = m.group(1)
                rest = line.replace(uan, " ")
                nums = _numbers(rest)
                ee = _pick_contribution(nums, rate=0.12, rounding=round)
                if ee is None:
                    continue
                entry = members.setdefault(uan, {"name": _name_from_line(rest), "ee_share": 0.0})
                entry["ee_share"] = round(entry["ee_share"] + ee, 2)
    if not members:
        raise ValueError("PF ECR: no member rows (12-digit UAN + amounts) found — is this a PF ECR PDF?")
    return members


def parse_esic_ecr(path):
    """IP number -> {name, ip_contribution}."""
    members = {}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for line in (page.extract_text() or "").splitlines():
                m = re.search(r"\b(\d{10})\b", line)
                if not m:
                    continue
                ip = m.group(1)
                rest = line.replace(ip, " ")
                nums = _numbers(rest)
                contrib = _pick_contribution(nums, rate=0.0075, rounding=math.ceil)
                if contrib is None:
                    continue
                entry = members.setdefault(ip, {"name": _name_from_line(rest), "ip_contribution": 0.0})
                entry["ip_contribution"] = round(entry["ip_contribution"] + contrib, 2)
    if not members:
        raise ValueError("ESIC ECR: no insured-person rows (10-digit IP + amounts) found — is this an ESIC ECR PDF?")
    return members


def _pick_contribution(nums, rate, rounding):
    """Find the number that is ~rate * (another number on the line).
    Column order varies between PDF layouts; this arithmetic relation doesn't.
    Guards: real ECR rows also carry serial numbers, day counts and NCP days —
    tiny numbers that must never be paired as wage/contribution (a serial of 10
    with NCP 0 would otherwise 'satisfy' 12% of 10 ≈ 0). Wages are monthly
    amounts (>= 1000) and statutory contributions are never trivial (>= 20)."""
    best = None
    for wage in nums:
        if wage < 1000:
            continue
        expected = rounding(wage * rate)
        if expected < 20:
            continue
        for n in nums:
            if n is wage:
                continue
            diff = abs(n - expected)
            if diff <= 2 and (best is None or diff < best[0]):
                best = (diff, n)
    if best:
        return best[1]
    # No pair satisfies the rate — the deposited amount genuinely differs from
    # rate * wage (that is exactly an amount-mismatch case). Fall back to the
    # EPFO column order: ... EE, EPS, ER, NCP -> EE sits 4th from the end.
    if len(nums) >= 6:
        return nums[-4]
    return nums[-1] if nums else None


# ---------------------------------------------------------------- verdicts

def verdict(emp, id_key, amt_key, ecr, ecr_amt_key, label):
    """One employee vs one ECR -> dict(status, reason, ecr_name, ecr_amt, diff)."""
    ident = emp[id_key]
    if not ident:
        return dict(status="MISSING", reason=f"No {label} identifier in wagesheet",
                    ecr_name="", ecr_amt="", diff="")
    entry = ecr.get(ident)
    if entry is None:
        return dict(status="MISSING", reason=f"{label} identifier {ident} not found in ECR",
                    ecr_name="", ecr_amt="", diff="")

    score = name_score(emp["name"], entry["name"])
    if score < NAME_THRESHOLD:
        return dict(status="NAME_MISMATCH",
                    reason=f"ECR name '{entry['name']}' vs wagesheet '{emp['name']}' (similarity {score})",
                    ecr_name=entry["name"], ecr_amt=entry[ecr_amt_key], diff="")

    ws_amt, ecr_amt = emp[amt_key], entry[ecr_amt_key]
    if ws_amt is None:
        return dict(status="AMOUNT_MISMATCH", reason="No amount in wagesheet",
                    ecr_name=entry["name"], ecr_amt=ecr_amt, diff="")
    diff = round(ws_amt - ecr_amt, 2)
    if abs(diff) <= AMOUNT_TOLERANCE:
        return dict(status="MATCHED", reason=f"Name similarity {score}, amount within Rs {AMOUNT_TOLERANCE}",
                    ecr_name=entry["name"], ecr_amt=ecr_amt, diff=diff)
    return dict(status="AMOUNT_MISMATCH",
                reason=f"Wagesheet Rs {ws_amt} vs ECR Rs {ecr_amt} (diff Rs {diff})",
                ecr_name=entry["name"], ecr_amt=ecr_amt, diff=diff)


# ------------------------------------------------------------- batch runner

STATUS_FILL = {
    "MATCHED": "C6EFCE", "NAME_MISMATCH": "FFEB9C",
    "AMOUNT_MISMATCH": "FCD5B4", "MISSING": "FFC7CE",
}


def process_job(job_id):
    jdir = jobs.job_dir(job_id)
    inputs = jdir / "inputs"
    jobs.update_progress(job_id, 0, 4, "Parsing wagesheet")
    employees = parse_wagesheet(inputs / "wagesheet.xlsx")
    jobs.update_progress(job_id, 1, 4, f"Parsing PF ECR ({len(employees)} employees)")
    pf = parse_pf_ecr(inputs / "pf_ecr.pdf")
    jobs.update_progress(job_id, 2, 4, "Parsing ESIC ECR")
    esic = parse_esic_ecr(inputs / "esic_ecr.pdf")
    jobs.update_progress(job_id, 3, 4, "Matching employees")

    rows = []
    for emp in employees:
        pf_v = verdict(emp, "uan", "pf_amt", pf, "ee_share", "UAN")
        es_v = verdict(emp, "ip", "esic_amt", esic, "ip_contribution", "IP")
        rows.append({**emp, "pf": pf_v, "esic": es_v})

    summary = {"total": len(rows)}
    for kind in ("pf", "esic"):
        counts = {}
        for r in rows:
            counts[r[kind]["status"]] = counts.get(r[kind]["status"], 0) + 1
        summary[kind] = counts

    _write_workbook(jdir / "compliance_verification.xlsx", rows, summary)
    jobs.update_progress(job_id, 4, 4, "done")
    return {"rows": rows, "summary": summary, "xlsx": "compliance_verification.xlsx"}


def _write_workbook(path, rows, summary):
    wb = Workbook()

    def sheet(ws, kind, ws_amt_key, ecr_amt_label):
        headers = ["Name", "Identifier", "Agency", "State",
                   f"Wagesheet {ecr_amt_label}", f"ECR {ecr_amt_label}", "Difference",
                   "ECR Name", "Status", "Reason"]
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        id_key = "uan" if kind == "pf" else "ip"
        for r in rows:
            v = r[kind]
            ws.append([r["name"], r[id_key], r["agency"], r["state"],
                       r[ws_amt_key], v["ecr_amt"], v["diff"], v["ecr_name"],
                       v["status"], v["reason"]])
            fill = STATUS_FILL.get(v["status"])
            if fill:
                for c in ws[ws.max_row]:
                    c.fill = PatternFill("solid", fgColor=fill)
        for col, width in zip("ABCDEFGHIJ", (28, 16, 14, 12, 16, 16, 12, 28, 18, 55)):
            ws.column_dimensions[col].width = width

    ws_pf = wb.active
    ws_pf.title = "PF Verification"
    sheet(ws_pf, "pf", "pf_amt", "PF (12%)")
    sheet(wb.create_sheet("ESIC Verification"), "esic", "esic_amt", "ESIC (0.75%)")

    ws_sum = wb.create_sheet("Summary")
    ws_sum.append(["", "PF", "ESIC"])
    for status in ("MATCHED", "NAME_MISMATCH", "AMOUNT_MISMATCH", "MISSING"):
        ws_sum.append([status, summary["pf"].get(status, 0), summary["esic"].get(status, 0)])
    ws_sum.append(["TOTAL EMPLOYEES", summary["total"], summary["total"]])
    for c in ws_sum["A"] + ws_sum[1]:
        c.font = Font(bold=True)
    ws_sum.column_dimensions["A"].width = 22

    wb.save(path)
