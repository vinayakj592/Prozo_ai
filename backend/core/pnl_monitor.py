"""
Case Study 3 — Daily FC P&L monitor & alert digest.

Reads a CSV/Excel of day-level FC cost & revenue data, computes CM1/CM2 and
every cost line as % of revenue, flags anomalies against target ranges,
writes a plain-language insight per anomalous day, and builds a colour-coded
digest per FC plus a central dashboard matrix.

Business rules (from the brief):
    CM1 = Revenue - Manpower - Packaging          CM1 target 65-70% (flag beyond +/-3pp)
    CM2 = CM1 - all remaining costs               CM2 target 15-30% (flag beyond +/-3pp)
    Colour: Red CM2 < 12 | Yellow 12-14.9 or 30-32.9 | Green 15-30 | Blue >= 33

Per-line-item target ranges default to TARGETS below (stated assumption —
override by adding a "Targets" sheet with columns: Line Item, Min %, Max %).
"""
import re
from datetime import date, datetime

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from . import jobs

COST_LINES = ["Manpower Cost", "Packaging Cost", "Power & Fuel",
              "FC Rent", "Equipment Rentals", "Overheads"]
CM1_LINES = ["Manpower Cost", "Packaging Cost"]

# Default %-of-revenue target ranges (assumption, documented in README;
# chosen to be internally consistent with CM1 65-70% and CM2 15-30%).
TARGETS = {
    "Manpower Cost": (22.0, 28.0),
    "Packaging Cost": (5.0, 9.0),
    "Power & Fuel": (4.0, 8.0),
    "FC Rent": (22.0, 28.0),
    "Equipment Rentals": (3.0, 6.0),
    "Overheads": (7.0, 11.0),
}
CM1_BAND = (65.0, 70.0)
CM2_BAND = (15.0, 30.0)
CM_FLAG_MARGIN = 3.0

COLOR_HEX = {"RED": "F8CBAD", "YELLOW": "FFE699", "GREEN": "C6EFCE", "BLUE": "BDD7EE"}


# ----------------------------------------------------------------- loading

# Aliases match as whole words ("rent" hits "FC Rent" but not "Equipment
# Rentals"). Order matters: "fc" is last so it can never steal "FC Rent" —
# by then that column is already claimed.
HEADER_ALIASES = {
    "date": ["day", "date"],
    "Revenue": ["revenue"],
    "Manpower Cost": ["manpower"],
    "Packaging Cost": ["packaging"],
    "Power & Fuel": ["power"],
    "Equipment Rentals": ["equipment"],
    "FC Rent": ["rent"],
    "Overheads": ["overheads", "overhead"],
    "fc": ["fc", "centre", "center", "warehouse", "site"],
}


def _alias_match(key, aliases):
    return any(re.search(rf"\b{re.escape(a)}\b", key) for a in aliases)


def load_daily_data(path):
    """Handles both layouts seen in practice:
    - the real Prozo workbook: targets on an 'Ideal FC Criteria' tab as
      "25 - 27%" range strings, data on 'Day Wise PnL' with a padding column,
      the header a few rows down, and Day as a plain index (1..N);
    - the generic layout: data on the first sheet/CSV with a Day/Date column,
      optional 'Targets' sheet with numeric Min %/Max % columns."""
    path = str(path)
    targets = dict(TARGETS)
    df = None
    if path.lower().endswith(".csv"):
        df = _extract_daily_table(pd.read_csv(path, header=None, dtype=object))
    else:
        xls = pd.ExcelFile(path)
        for sheet in xls.sheet_names:
            raw = xls.parse(sheet, header=None, dtype=object)
            targets.update(_targets_from_raw(raw))
            if df is None:
                df = _extract_daily_table(raw)
    if df is None:
        raise ValueError("Could not find a data table — need a header row with "
                         f"Day/Date and Revenue, then columns {', '.join(COST_LINES)}.")

    rename = {}
    for col in df.columns:
        key = str(col).strip().lower()
        for canon, aliases in HEADER_ALIASES.items():
            if _alias_match(key, aliases) and canon not in rename.values():
                rename[col] = canon
                break
    df = df.rename(columns=rename)

    missing = [c for c in ["date", "Revenue"] + COST_LINES if c not in df.columns]
    if missing:
        raise ValueError(f"Data file is missing columns: {', '.join(missing)}. "
                         f"Expected: Day, Revenue, {', '.join(COST_LINES)} (FC optional).")

    if "fc" not in df.columns:
        df["fc"] = "FC-1"
    df = df.dropna(subset=["date", "Revenue"])

    # Day may be a calendar date or a plain day index (real Prozo sheet: 1..100)
    numeric = pd.to_numeric(df["date"], errors="coerce")
    if len(df) and numeric.notna().all() and (numeric % 1 == 0).all() and numeric.max() < 100000:
        df["_sort"] = numeric
        df["date"] = numeric.astype(int).map("Day {}".format)
    else:
        parsed = pd.to_datetime(df["date"], errors="coerce")  # ISO/US first
        retry = parsed.isna()
        if retry.any():  # then Indian day-first (05-07-2026)
            parsed[retry] = pd.to_datetime(df.loc[retry, "date"], errors="coerce", dayfirst=True)
        df = df[parsed.notna()].copy()
        df["_sort"] = parsed[parsed.notna()]
        df["date"] = df["_sort"].dt.strftime("%Y-%m-%d")

    for col in ["Revenue"] + COST_LINES:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    if df.empty:
        raise ValueError("No usable data rows found (need Day + Revenue at minimum).")
    return df.sort_values(["_sort", "fc"]).drop(columns="_sort"), targets


def _extract_daily_table(raw):
    """Locate the header row (Day/Date + Revenue) anywhere in the first rows,
    tolerate padding columns/title rows above, return the table below it."""
    for i in range(min(12, len(raw))):
        cells = ["" if pd.isna(c) else str(c).strip().lower() for c in raw.iloc[i]]
        if any(c in ("day", "date") for c in cells) and any("revenue" in c for c in cells):
            df = raw.iloc[i + 1:].copy()
            df.columns = [f"_pad{j}" if pd.isna(h) else str(h).strip()
                          for j, h in enumerate(raw.iloc[i])]
            df = df.loc[:, [c for c in df.columns if not c.startswith("_pad")]]
            return df.dropna(how="all").reset_index(drop=True)
    return None


RANGE_TEXT = re.compile(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*%")


def _targets_from_raw(raw):
    """Per-line-item target ranges, wherever and however they appear:
    a row naming a cost line plus either a "25 - 27%" range string (real Prozo
    'Ideal FC Criteria' tab) or a numeric min/max pair (generic Targets sheet)."""
    out = {}
    cost_aliases = {canon: HEADER_ALIASES[canon] for canon in COST_LINES}
    for _, row in raw.iterrows():
        cells = [c for c in row if not pd.isna(c)]
        texts = [str(c).strip() for c in cells if isinstance(c, str)]
        canon = None
        for text in texts:
            key = text.lower()
            canon = next((c for c, aliases in cost_aliases.items()
                          if len(key) < 40 and _alias_match(key, aliases)), None)
            if canon:
                break
        if not canon:
            continue
        rng = next((m for t in texts for m in [RANGE_TEXT.search(t)] if m), None)
        if rng:
            lo, hi = float(rng.group(1)), float(rng.group(2))
        else:
            nums = [float(c) for c in cells if isinstance(c, (int, float))]
            pair = [n for n in nums if 0 < n <= 100]
            if len(pair) < 2:
                continue
            lo, hi = pair[-2], pair[-1]
        if 0 < lo < hi <= 100:
            out[canon] = (lo, hi)
    return out


# --------------------------------------------------------------- computation

def color_for_cm2(cm2_pct):
    if cm2_pct < 12:
        return "RED"
    if cm2_pct < 15:
        return "YELLOW"
    if cm2_pct <= 30:
        return "GREEN"
    if cm2_pct < 33:
        return "YELLOW"
    return "BLUE"


def compute_day(row, targets):
    rev = float(row["Revenue"])
    if rev <= 0:
        return None
    pct = {line: round(100 * float(row[line]) / rev, 1) for line in COST_LINES}
    cm1 = rev - sum(float(row[l]) for l in CM1_LINES)
    cm2 = cm1 - sum(float(row[l]) for l in COST_LINES if l not in CM1_LINES)
    cm1_pct, cm2_pct = round(100 * cm1 / rev, 1), round(100 * cm2 / rev, 1)

    anomalies = []
    for line in COST_LINES:
        lo, hi = targets[line]
        if pct[line] < lo or pct[line] > hi:
            anomalies.append({
                "line_item": line, "pct": pct[line], "target": f"{lo}-{hi}%",
                "status": "ABOVE MAX" if pct[line] > hi else "BELOW MIN",
                "impact": round(pct[line] - (hi if pct[line] > hi else lo), 1),
            })
    for label, value, (lo, hi) in (("CM1%", cm1_pct, CM1_BAND), ("CM2%", cm2_pct, CM2_BAND)):
        if value < lo - CM_FLAG_MARGIN or value > hi + CM_FLAG_MARGIN:
            anomalies.append({
                "line_item": label, "pct": value, "target": f"{lo}-{hi}% (±{CM_FLAG_MARGIN}pp)",
                "status": "ABOVE MAX" if value > hi else "BELOW MIN",
                "impact": round(value - (hi if value > hi else lo), 1),
            })

    day = {
        "date": str(row["date"]), "fc": str(row["fc"]),
        "revenue": round(rev, 2), "pct": pct,
        "cm1": round(cm1, 2), "cm1_pct": cm1_pct,
        "cm2": round(cm2, 2), "cm2_pct": cm2_pct,
        "color": color_for_cm2(cm2_pct), "anomalies": anomalies,
    }
    day["insight"] = build_insight(day)
    return day


def build_insight(day):
    if not day["anomalies"]:
        return ""
    try:  # "2026-07-05" -> "Jul 05"; day-index labels ("Day 27") pass through
        nice_date = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%b %d")
    except ValueError:
        nice_date = day["date"]
    parts = [f"On {nice_date}, {day['fc']}: CM2 = {day['cm2_pct']}%"]
    cm2_anom = next((a for a in day["anomalies"] if a["line_item"] == "CM2%"), None)
    if cm2_anom:
        parts[0] += " (below threshold)" if cm2_anom["status"] == "BELOW MIN" \
            else " (suspiciously high — check for underreported costs)"
    line_anoms = sorted((a for a in day["anomalies"] if a["line_item"] not in ("CM1%", "CM2%")),
                        key=lambda a: -abs(a["impact"]))
    if line_anoms:
        breaches = ", ".join(f"{a['line_item']} = {a['pct']}% ({a['status'].lower()} {a['target']}, "
                             f"{'+' if a['impact'] > 0 else ''}{a['impact']}pp)"
                             for a in line_anoms)
        parts.append(f"Breached lines by impact: {breaches}")
        worst = line_anoms[0]
        if day["color"] == "BLUE":
            action = "Verify cost entries — margins this high usually mean missing/underreported costs."
        elif worst["status"] == "ABOVE MAX":
            action = f"Recommend cost audit starting with {worst['line_item']}."
        else:
            action = f"Investigate unusually low {worst['line_item']} — possible data entry gap."
        parts.append(action)
    elif cm2_anom or any(a["line_item"] == "CM1%" for a in day["anomalies"]):
        parts.append("Margin outside band with no single line breach — review pricing/revenue for the day.")
    return " ".join(parts)


# ------------------------------------------------------------- job pipeline

def process_job(job_id):
    jdir = jobs.job_dir(job_id)
    files = [p for p in (jdir / "inputs").iterdir() if p.suffix.lower() in (".csv", ".xlsx", ".xls")]
    if not files:
        raise ValueError("No CSV/Excel file uploaded")
    df, targets = load_daily_data(files[0])

    days, total = [], len(df)
    for i, (_, row) in enumerate(df.iterrows(), 1):
        jobs.update_progress(job_id, i, total, f"Computing {row['fc']} {row['date']}")
        day = compute_day(row, targets)
        if day:
            days.append(day)
    if not days:
        raise ValueError("All rows had zero/invalid revenue — nothing to compute.")

    anomaly_log = [
        {"date": d["date"], "fc": d["fc"], **a}
        for d in days for a in d["anomalies"]
    ]
    fcs = sorted({d["fc"] for d in days})
    # rows arrive chronologically sorted; keep that order (lexicographic sort
    # would put "Day 10" before "Day 2")
    dates = list(dict.fromkeys(d["date"] for d in days))
    matrix = {d["date"] + "|" + d["fc"]: {"color": d["color"], "cm2_pct": d["cm2_pct"]} for d in days}

    _write_workbook(jdir / "fc_pnl_report.xlsx", days, anomaly_log, targets)
    return {
        "days": days, "anomalies": anomaly_log,
        "fcs": fcs, "dates": dates, "matrix": matrix,
        "targets": {k: list(v) for k, v in targets.items()},
        "xlsx": "fc_pnl_report.xlsx",
    }


def build_digest(result, for_date=None):
    """Text + HTML digest for one date (default: latest) across FCs."""
    dates = result["dates"]
    for_date = for_date if for_date in dates else dates[-1]
    day_rows = [d for d in result["days"] if d["date"] == for_date]
    lines = [f"Prozo FC P&L digest — {for_date}"]
    html_rows = []
    for d in day_rows:
        emoji = {"RED": "🔴", "YELLOW": "🟡", "GREEN": "🟢", "BLUE": "🔵"}[d["color"]]
        lines.append(f"{emoji} {d['fc']}: CM2 {d['cm2_pct']}% ({d['color']}), CM1 {d['cm1_pct']}%"
                     + (f" — {len(d['anomalies'])} flag(s)" if d["anomalies"] else " — all clear"))
        if d["insight"]:
            lines.append(f"   {d['insight']}")
        html_rows.append(
            f"<tr><td style='padding:6px 10px'><b>{d['fc']}</b></td>"
            f"<td style='padding:6px 10px;background:#{COLOR_HEX[d['color']]}'>{d['color']}</td>"
            f"<td style='padding:6px 10px'>{d['cm2_pct']}%</td>"
            f"<td style='padding:6px 10px'>{d['insight'] or 'All within targets'}</td></tr>")
    html = (f"<h3>Prozo FC P&L digest — {for_date}</h3>"
            "<table style='border-collapse:collapse;font-family:sans-serif;font-size:14px'>"
            "<tr><th style='padding:6px 10px'>FC</th><th>Status</th><th>CM2%</th><th>Insight</th></tr>"
            + "".join(html_rows) + "</table>")
    return for_date, "\n".join(lines), html


# ------------------------------------------------------------ Excel report

def _write_workbook(path, days, anomaly_log, targets):
    wb = Workbook()
    ws = wb.active
    ws.title = "Daily P&L"
    headers = (["Date", "FC", "Revenue"] + [f"{l} %" for l in COST_LINES]
               + ["CM1", "CM1 %", "CM2", "CM2 %", "Colour", "Insight"])
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for d in days:
        ws.append([d["date"], d["fc"], d["revenue"]]
                  + [d["pct"][l] for l in COST_LINES]
                  + [d["cm1"], d["cm1_pct"], d["cm2"], d["cm2_pct"], d["color"], d["insight"]])
        for c in ws[ws.max_row]:
            c.fill = PatternFill("solid", fgColor=COLOR_HEX[d["color"]])
    ws.column_dimensions["A"].width = 12
    ws.column_dimensions[chr(ord("A") + len(headers) - 1)].width = 80

    ws2 = wb.create_sheet("Anomalies")
    ws2.append(["Date", "FC", "Line Item", "% of Revenue", "Target Range", "Status", "Deviation (pp)"])
    for c in ws2[1]:
        c.font = Font(bold=True)
    for a in anomaly_log:
        ws2.append([a["date"], a["fc"], a["line_item"], a["pct"], a["target"], a["status"], a["impact"]])
    for col, w in zip("ABCDEFG", (12, 10, 18, 14, 18, 12, 14)):
        ws2.column_dimensions[col].width = w

    ws3 = wb.create_sheet("Targets Used")
    ws3.append(["Line Item", "Min %", "Max %"])
    for line, (lo, hi) in targets.items():
        ws3.append([line, lo, hi])
    ws3.append(["CM1 %", *CM1_BAND])
    ws3.append(["CM2 %", *CM2_BAND])
    for c in ws3[1]:
        c.font = Font(bold=True)
    ws3.column_dimensions["A"].width = 20

    wb.save(path)
