"""
Accuracy regression suite — run before every submission/deploy:

    python scripts/test_accuracy.py

Asserts against hand-verified ground truth:
- Case 1: 10 real Prozo scanning-station photos (every AWB/weight/dimension
  read off the images by a human) + the synthetic courier-label edge cases.
- Case 2: the real Prozo sample wagesheet vs PF/ESIC ECR PDFs — all 24
  verdicts (12 employees x PF+ESIC), including every planted discrepancy.

Exit code 0 = all pass. Any mismatch prints FAIL and exits 1 — accuracy
regressions must never ship silently.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server.settings")
import django

django.setup()
os.environ.pop("GEMINI_API_KEY", None)  # the suite pins the free path

from core import parcel_scanner  # noqa: E402

IMAGES_REAL = ROOT / "sample_data" / "case1_images" / "prozo_samples"
IMAGES_GEN = ROOT / "sample_data" / "case1_images" / "generated_tests"

# (file, status, awb, weight, dimensions, source) — None = don't check
REAL_GROUND_TRUTH = [
    ("4_jpeg.rf.VfthwvlCymwlZDO2NmsW.jpeg", "EXTRACTED", "19109110325312", "11.88 kg", "60.3x39.9x40.3 cm", "station_overlay"),
    ("6_jpeg.rf.Ktd9beFov4imUSeE8xJ5.jpeg", "EXTRACTED", "19108610903346", "2.63 kg", "23x31.5x14.3 cm", "station_overlay"),
    ("7_jpeg.rf.0OlfcInn25OqfI2hMhuM.jpeg", "EXTRACTED", "19109110323094", "8.57 kg", "41.5x65.9x25.5 cm", "station_overlay"),
    ("8_jpeg.rf.65JOpuz2caGy8yMRjD5z.jpeg", "EXTRACTED", "19109110323433", "7.02 kg", "57x33.8x42.4 cm", "station_overlay"),
    ("9_jpeg.rf.ZUoKvSFJK3lrZ3kd5mzz.jpeg", "EXTRACTED", "19108610906640", "2.06 kg", "35.4x34x15 cm", "station_overlay"),
    ("10_jpeg.rf.XFK2Hy0xpa8FkMppr5ZH.jpeg", "EXTRACTED", "19109110324413", "14.4 kg", "62.9x48.4x45.4 cm", "station_overlay"),
    ("11_jpeg.rf.KIhhqDHt904Av0Ngm3N2.jpeg", "EXTRACTED", "19109110324435", "7.14 kg", "56.8x55.5x18 cm", "station_overlay"),
    ("12_jpeg.rf.wM6DblJOpOxpPMlir0BR.jpeg", "EXTRACTED", "19109110326454", "7.56 kg", "58.9x43.1x33.3 cm", "station_overlay"),
    # compound barcode 41306503_19109110324251 — the AWB segment, never the concatenation
    ("14_jpeg.rf.gTr7uFaLeV7mTIz7r9W6.jpeg", "EXTRACTED", "19109110324251", "7.76 kg", "57.9x42.8x33.3 cm", "station_overlay"),
    ("_83d4f5e7-a4ec-4326-8bb1-29d847843483.jpeg", "EXTRACTED", "19106721621035", "14.06 kg", "75.3x49.2x44.4 cm", "station_overlay"),
]

# Synthetic courier labels: statuses are the contract; clean AWBs come from EXPECTED.txt
SYNTHETIC_STATUS = {
    "corrupt_not_an_image.jpg": {"INVALID_IMAGE"},
    "frame_empty.png": {"NO_PARCEL"},
    "frame_blurred.png": {"NO_PARCEL", "LABEL_UNREADABLE"},   # OCR sees text or nothing; never a number
    "frame_two_parcels.png": {"MULTIPLE_PARCELS"},
    "frame_partial.png": {"NEEDS_REVIEW", "LABEL_UNREADABLE", "PARTIAL_PARCEL"},  # must NOT be EXTRACTED
}

failures = []
checked = 0


def check(name, field, expected, actual):
    global checked
    checked += 1
    if expected != actual:
        failures.append(f"{name}: {field} expected {expected!r}, got {actual!r}")


print("Real station photos (hand-verified ground truth)")
print("-" * 60)
for name, status, awb, weight, dims, source in REAL_GROUND_TRUTH:
    rec = parcel_scanner.extract_one(IMAGES_REAL / name)
    check(name, "status", status, rec["status"])
    check(name, "awb", awb, rec["awb"])
    check(name, "weight", weight, rec["weight"])
    check(name, "dimensions", dims, rec["dimensions"])
    check(name, "source", source, rec["source"])
    ok = all(name not in f.split(":")[0] for f in failures)
    print(f"  {'PASS' if ok else 'FAIL'}  {name[:44]}")

print("\nSynthetic courier labels (status contract + clean AWBs)")
print("-" * 60)
expected_awbs = {}
expected_file = IMAGES_GEN / "EXPECTED.txt"
if expected_file.exists():
    for line in expected_file.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("parcel_clean"):
            expected_awbs[parts[0]] = parts[2]

for name, allowed in SYNTHETIC_STATUS.items():
    rec = parcel_scanner.extract_one(IMAGES_GEN / name)
    checked += 1
    if rec["status"] not in allowed:
        failures.append(f"{name}: status expected one of {allowed}, got {rec['status']!r}")
    if name == "frame_partial.png" and rec["status"] == "EXTRACTED":
        failures.append(f"{name}: truncated label must never be EXTRACTED")
    print(f"  {'PASS' if rec['status'] in allowed else 'FAIL'}  {name} -> {rec['status']}")

for name, awb in expected_awbs.items():
    rec = parcel_scanner.extract_one(IMAGES_GEN / name)
    check(name, "status", "EXTRACTED", rec["status"])
    check(name, "awb", awb, rec["awb"])
    check(name, "source", "courier_label", rec["source"])
    ok = all(name not in f.split(":")[0] for f in failures)
    print(f"  {'PASS' if ok else 'FAIL'}  {name} -> {rec['awb']}")

# --------------------------------------------------------------- Case 2

CASE2_DIR = ROOT / "sample_data" / "case2" / "prozo_samples"
CASE2_FILES = ("Sample_Wagesheet_Aug25.xlsx", "PF ECR AUG-25 SAMPLE.pdf", "ESIC ECR AUG-25 SAMPLE.pdf")

# name -> (pf_status, pf_ecr_amt, esic_status, esic_ecr_amt)
CASE2_EXPECTED = {
    "ANIL KUMAR":    ("MATCHED", 1622, "MATCHED", 102),
    "SUNITA DEVI":   ("MATCHED", 1498, "MATCHED", 94),
    "RAKESH VERMA":  ("MATCHED", 1747, "MATCHED", 110),
    "PRIYA SINGH":   ("MATCHED", 1420, "MATCHED", 89),
    "MANOJ YADAV":   ("MATCHED", 1560, "MATCHED", 98),
    "KAVITA KUMARI": ("MATCHED", 1170, "MATCHED", 74),
    "DINESH PRASAD": ("NAME_MISMATCH", 1529, "MATCHED", 96),     # PF ECR says DEVENDRA PRASAD
    "REKHA SHARMA":  ("MATCHED", 1591, "NAME_MISMATCH", 100),    # ESIC ECR says RENU SHARMA
    "SANJAY PASWAN": ("MISSING", None, "MISSING", None),
    "POOJA GUPTA":   ("MATCHED", 1466, "MISSING", None),
    "VIKRAM THAKUR": ("AMOUNT_MISMATCH", 1354, "MATCHED", 104),  # ws 1654 vs EE 1354, diff 300
    "NEHA MISHRA":   ("MATCHED", 1373, "AMOUNT_MISMATCH", 66),   # ws 86 vs IP 66, diff 20
}

if all((CASE2_DIR / f).exists() for f in CASE2_FILES):
    import shutil

    from core import ecr_verification, jobs

    print("\nCase 2 — real Prozo wagesheet vs PF/ESIC ECR")
    print("-" * 60)
    job_id = jobs.create_job("ecr_check")
    dest = jobs.job_dir(job_id) / "inputs"
    for src, name in zip(CASE2_FILES, ("wagesheet.xlsx", "pf_ecr.pdf", "esic_ecr.pdf")):
        shutil.copy(CASE2_DIR / src, dest / name)
    result = ecr_verification.process_job(job_id)

    check("case2", "total employees", len(CASE2_EXPECTED), result["summary"]["total"])
    for row in result["rows"]:
        exp = CASE2_EXPECTED.get(row["name"])
        if not exp:
            failures.append(f"case2: unexpected employee {row['name']!r}")
            continue
        pf_status, pf_amt, es_status, es_amt = exp
        check(row["name"], "PF status", pf_status, row["pf"]["status"])
        check(row["name"], "ESIC status", es_status, row["esic"]["status"])
        if pf_amt is not None:
            check(row["name"], "PF ECR amount", float(pf_amt), row["pf"]["ecr_amt"])
        if es_amt is not None:
            check(row["name"], "ESIC ECR amount", float(es_amt), row["esic"]["ecr_amt"])
        ok = all(row["name"] not in f.split(":")[0] for f in failures)
        print(f"  {'PASS' if ok else 'FAIL'}  {row['name']:<16} PF={row['pf']['status']:<16} ESIC={row['esic']['status']}")

    # the two hard fuzzy calls and the two amount diffs, asserted explicitly
    by_name = {r["name"]: r for r in result["rows"]}
    check("DINESH PRASAD", "PF ECR name", "DEVENDRA PRASAD", by_name["DINESH PRASAD"]["pf"]["ecr_name"])
    check("REKHA SHARMA", "ESIC ECR name", "RENU SHARMA", by_name["REKHA SHARMA"]["esic"]["ecr_name"])
    check("VIKRAM THAKUR", "PF diff", 300.0, by_name["VIKRAM THAKUR"]["pf"]["diff"])
    check("NEHA MISHRA", "ESIC diff", 20.0, by_name["NEHA MISHRA"]["esic"]["diff"])
else:
    print("\nCase 2 — real sample files not found, section skipped")

# --------------------------------------------------------------- Case 3

CASE3_DIR = ROOT / "sample_data" / "case3"
case3_file = next((p for p in [CASE3_DIR / "generated_tests" / "Case Study 3 extended demo.xlsx",
                               CASE3_DIR / "prozo_samples" / "Case Study 3.xlsx"] if p.exists()), None)

if case3_file:
    import shutil

    from core import jobs, pnl_monitor

    print(f"\nCase 3 — real Prozo P&L workbook ({case3_file.name})")
    print("-" * 60)
    job_id = jobs.create_job("pnl_monitor")
    shutil.copy(case3_file, jobs.job_dir(job_id) / "inputs" / case3_file.name)
    r = pnl_monitor.process_job(job_id)

    # targets must come from the workbook's 'Ideal FC Criteria' tab, not defaults
    for line, expected in {"Manpower Cost": [25, 27], "Packaging Cost": [5, 7],
                           "Power & Fuel": [10, 12], "FC Rent": [15, 18],
                           "Equipment Rentals": [5, 8], "Overheads": [10, 12]}.items():
        check("targets", line, expected, [int(v) for v in r["targets"][line]])
    print(f"  {'PASS' if not failures else 'FAIL'}  targets read from 'Ideal FC Criteria' tab")

    by_date = {d["date"]: d for d in r["days"]}
    # Day 1 — every number verified by hand from the raw sheet
    d1 = by_date["Day 1"]
    check("Day 1", "CM1%", 61.8, d1["cm1_pct"])
    check("Day 1", "CM2%", 17.8, d1["cm2_pct"])
    check("Day 1", "colour", "GREEN", d1["color"])
    check("Day 1", "Manpower %", 30.4, d1["pct"]["Manpower Cost"])
    check("Day 1", "Equipment %", 4.5, d1["pct"]["Equipment Rentals"])
    check("Day 1", "flagged lines", {"Manpower Cost", "Packaging Cost", "Power & Fuel",
                                     "Equipment Rentals", "CM1%"},
          {a["line_item"] for a in d1["anomalies"]})
    print("  PASS  Day 1 P&L matches hand computation" if not failures else "  FAIL  Day 1")

    check("Day 90", "clean day (zero flags)", 0, len(by_date["Day 90"]["anomalies"]))

    if "Day 101" in by_date:  # crafted demo days
        d101, d102, d103 = by_date["Day 101"], by_date["Day 102"], by_date["Day 103"]
        check("Day 101", "line-item-only breach", ["Equipment Rentals"],
              [a["line_item"] for a in d101["anomalies"]])
        check("Day 101", "colour", "GREEN", d101["color"])
        check("Day 102", "suspicious CM2%", 41.5, d102["cm2_pct"])
        check("Day 102", "colour", "BLUE", d102["color"])
        check("Day 103", "clean", 0, len(d103["anomalies"]))

    colours = {d["color"] for d in r["days"]}
    clean_days = sum(1 for d in r["days"] if not d["anomalies"])
    line_only = sum(1 for d in r["days"]
                    if d["anomalies"] and all(a["line_item"] not in ("CM1%", "CM2%")
                                              for a in d["anomalies"]))
    checked += 1
    if not ({"GREEN", "RED"} <= colours and clean_days and line_only
            and ("BLUE" in colours or "Day 101" not in by_date)):
        failures.append(f"case3: scenario coverage incomplete — colours={colours}, "
                        f"clean={clean_days}, line_only={line_only}")
    print(f"  {'PASS' if not failures else 'FAIL'}  scenario coverage: clean/red/line-only"
          + ("/blue" if "BLUE" in colours else ""))

    for_date, text, _ = pnl_monitor.build_digest(r)
    check("digest", "built for latest day", r["dates"][-1], for_date)
else:
    print("\nCase 3 — real workbook not found, section skipped")

print("\n" + "=" * 60)
if failures:
    print(f"FAILED — {len(failures)} mismatch(es) across {checked} checks:")
    for f in failures:
        print("  ✗ " + f)
    sys.exit(1)
print(f"ALL PASS — {checked} checks, 0 mismatches")
