"""
The real 'Case Study 3.xlsx' (100 days) demonstrates clean days, CM2 breaches
(red) and yellow days — but no suspiciously-high CM2 (blue) and no pure
line-item-only breach. The brief asks to extend the data so one run shows all
four scenarios, so this appends three crafted demo days (revenue 100,000 for
easy mental math) and saves a copy:

    Day 101 — line-item-only breach: Equipment Rentals 9.5% (max 8), CM1/CM2 fine
    Day 102 — suspiciously high CM2 = 41.5% (blue): several cost lines below min
    Day 103 — fully clean: every line inside its target range

Run from repo root: python scripts/extend_case3_demo.py
"""
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sample_data" / "case3" / "prozo_samples" / "Case Study 3.xlsx"
OUT = ROOT / "sample_data" / "case3" / "generated_tests" / "Case Study 3 extended demo.xlsx"

DEMO_DAYS = [
    (101, 100000, 26000, 6000, 11000, 16500, 9500, 11000),  # equipment-only breach
    (102, 100000, 25500, 5500, 6000, 10000, 5500, 6000),    # blue: CM2 41.5%
    (103, 100000, 26000, 6000, 11000, 16000, 6000, 11000),  # clean
]

wb = load_workbook(SRC)
ws = wb["Day Wise PnL"]
next_row = ws.max_row + 1
for values in DEMO_DAYS:
    for offset, value in enumerate(values):
        ws.cell(row=next_row, column=2 + offset, value=value)  # data starts in column B
    next_row += 1
wb.save(OUT)
print(f"wrote {OUT.name}: 100 real days + {len(DEMO_DAYS)} demo days")
