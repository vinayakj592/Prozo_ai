"""
Runs all three pipelines on sample_data/ through the real job machinery and
copies the produced files into outputs/. Run from the repo root:

    python scripts/run_samples.py            # free path: local OCR for parcels
    python scripts/run_samples.py --gemini   # parcels via Gemini (needs GEMINI_API_KEY)

The default run ignores any configured GEMINI_API_KEY so the committed outputs
are always reproducible without a key (that is how evaluators run it).
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server.settings")

import django

django.setup()

if "--gemini" not in sys.argv:
    os.environ.pop("GEMINI_API_KEY", None)

from core import ecr_verification, jobs, parcel_scanner, pnl_monitor  # noqa: E402

SAMPLE = ROOT / "sample_data"
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)


def run(kind, copy_inputs, process, artifacts):
    job_id = jobs.create_job(kind)
    dest = jobs.job_dir(job_id) / "inputs"
    for src, name in copy_inputs:
        shutil.copy(src, dest / name)
    print(f"[{kind}] job {job_id} ...")
    result = process(job_id)
    for artifact in artifacts:
        shutil.copy(jobs.job_dir(job_id) / artifact, OUT / artifact)
    (OUT / f"{kind}_summary.json").write_text(json.dumps(result, indent=2, default=str),
                                              encoding="utf-8")
    return result


# Case 1 — parcel scanner (Prozo's real photos + our generated edge cases)
images = [(p, p.name)
          for folder in ("prozo_samples", "generated_tests")
          for p in sorted((SAMPLE / "case1_images" / folder).glob("*"))
          if p.suffix.lower() in parcel_scanner.IMAGE_EXTS]
r1 = run("parcel_scan", images, parcel_scanner.process_batch, ["parcel_scan_results.csv"])
print(json.dumps(r1["counts"], indent=2))
for row in r1["rows"]:
    print(f"  {row['image']:<28} {row['status']:<18} {row['awb']:<15} {row['weight']:<8} {row['dimensions']}")

# Case 2 — ECR compliance verification (real Prozo sample preferred over generated)
c2 = SAMPLE / "case2"
def _pick(*paths):
    return next(p for p in (c2 / rel for rel in paths) if p.exists())

r2 = run("ecr_check", [
    (_pick("prozo_samples/Sample_Wagesheet_Aug25.xlsx", "generated_tests/wagesheet.xlsx"), "wagesheet.xlsx"),
    (_pick("prozo_samples/PF ECR AUG-25 SAMPLE.pdf", "generated_tests/pf_ecr.pdf"), "pf_ecr.pdf"),
    (_pick("prozo_samples/ESIC ECR AUG-25 SAMPLE.pdf", "generated_tests/esic_ecr.pdf"), "esic_ecr.pdf"),
], ecr_verification.process_job, ["compliance_verification.xlsx"])
print(json.dumps(r2["summary"], indent=2))
for row in r2["rows"]:
    if row["pf"]["status"] != "MATCHED" or row["esic"]["status"] != "MATCHED":
        print(f"  {row['name']:<22} PF={row['pf']['status']:<16} ESIC={row['esic']['status']}")

# Case 3 — FC P&L monitor (real Prozo workbook + demo days preferred; see
# scripts/extend_case3_demo.py for the provenance of days 101-103)
c3 = SAMPLE / "case3"
data3 = next(p for p in [c3 / "generated_tests" / "Case Study 3 extended demo.xlsx",
                         c3 / "prozo_samples" / "Case Study 3.xlsx",
                         c3 / "generated_tests" / "case_study_3.xlsx"] if p.exists())
r3 = run("pnl_monitor", [(data3, data3.name)],
         pnl_monitor.process_job, ["fc_pnl_report.xlsx"])
colors = {}
for d in r3["days"]:
    colors[d["color"]] = colors.get(d["color"], 0) + 1
print(f"day colours: {colors}, anomalies: {len(r3['anomalies'])}")
for d in r3["days"]:
    if d["insight"]:
        print(f"  [{d['color']}] {d['insight'][:150]}")

print(f"\nAll outputs in {OUT}")
