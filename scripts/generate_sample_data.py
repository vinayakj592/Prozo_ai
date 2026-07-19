"""
Generates realistic test data for all three case studies into sample_data/.

Run from the repo root:  python scripts/generate_sample_data.py
Deterministic (fixed seed) so regeneration gives identical files.
"""
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from fpdf import FPDF
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data"
random.seed(42)


# ---------------------------------------------------------------- Case 1

COURIERS = ["DELHIVERY", "BLUE DART", "ECOM EXPRESS", "XPRESSBEES", "DTDC", "EKART"]


def _font(size):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def draw_label(draw, x, y, w, h, awb, weight, dims, courier):
    draw.rectangle([x, y, x + w, y + h], fill="white", outline="black", width=3)
    draw.text((x + 20, y + 15), courier, font=_font(34), fill="black")
    draw.line([x + 10, y + 60, x + w - 10, y + 60], fill="black", width=2)
    draw.text((x + 20, y + 75), f"AWB: {awb}", font=_font(30), fill="black")
    draw.text((x + 20, y + 120), f"Weight: {weight} kg", font=_font(26), fill="black")
    draw.text((x + 20, y + 158), f"Dims: {dims} cm", font=_font(26), fill="black")
    draw.text((x + 20, y + 200), "To: Prozo Fulfilment Centre, Bhiwandi", font=_font(20), fill="black")
    draw.text((x + 20, y + 228), "From: Seller Hub, Gurugram 122001", font=_font(20), fill="black")
    # barcode
    bx = x + 20
    for _ in range(60):
        bw = random.choice([2, 3, 5])
        draw.rectangle([bx, y + h - 70, bx + bw, y + h - 20], fill="black")
        bx += bw + random.choice([2, 3, 4])
        if bx > x + w - 30:
            break


def parcel_bg(size=(900, 700)):
    img = Image.new("RGB", size, (146, 111, 76))  # cardboard
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, size[0], 90], fill=(72, 74, 80))       # conveyor edge
    d.rectangle([0, size[1] - 60, size[0], size[1]], fill=(72, 74, 80))
    return img, d


def gen_case1():
    out = SAMPLE / "case1_images" / "generated_tests"
    out.mkdir(parents=True, exist_ok=True)
    expected = []

    def awb():
        return random.choice(["1490", "7797", "3345", "5901"]) + "".join(random.choices("0123456789", k=9))

    # 6 clean parcels
    for i in range(1, 7):
        img, d = parcel_bg()
        a = awb()
        weight = round(random.uniform(0.2, 9.5), 2)
        dims = f"{random.randint(15, 60)}x{random.randint(10, 45)}x{random.randint(5, 35)}"
        draw_label(d, 120, 140, 660, 430, a, weight, dims, random.choice(COURIERS))
        img.save(out / f"parcel_clean_{i:02d}.png")
        expected.append((f"parcel_clean_{i:02d}.png", "EXTRACTED", a))

    # empty frame — no parcel
    img, d = parcel_bg()
    img.save(out / "frame_empty.png")
    expected.append(("frame_empty.png", "NO_PARCEL", ""))

    # two parcels in one frame
    img = Image.new("RGB", (1400, 700), (146, 111, 76))
    d = ImageDraw.Draw(img)
    a1, a2 = awb(), awb()
    draw_label(d, 40, 120, 620, 430, a1, 1.2, "30x20x15", COURIERS[0])
    draw_label(d, 730, 140, 620, 430, a2, 4.5, "45x35x25", COURIERS[1])
    img.save(out / "frame_two_parcels.png")
    expected.append(("frame_two_parcels.png", "MULTIPLE_PARCELS", f"{a1}/{a2}"))

    # heavily blurred label — unreadable
    img, d = parcel_bg()
    a_blur = awb()
    draw_label(d, 120, 140, 660, 430, a_blur, 2.0, "25x20x10", COURIERS[2])
    img.filter(ImageFilter.GaussianBlur(7)).save(out / "frame_blurred.png")
    expected.append(("frame_blurred.png", "LABEL_UNREADABLE/NEEDS_REVIEW", f"true_awb={a_blur}"))

    # partially visible parcel — label runs off the right edge, AWB cut mid-number
    img, d = parcel_bg()
    a_part = awb()
    draw_label(d, 650, 140, 660, 430, a_part, 3.3, "40x30x20", COURIERS[3])
    img.save(out / "frame_partial.png")
    expected.append(("frame_partial.png", "PARTIAL/UNREADABLE", f"true_awb={a_part}"))

    # corrupt file
    (out / "corrupt_not_an_image.jpg").write_bytes(b"this is not a real jpeg")
    expected.append(("corrupt_not_an_image.jpg", "INVALID_IMAGE", ""))

    (out / "EXPECTED.txt").write_text(
        "\n".join(f"{n}\t{s}\t{a}" for n, s, a in expected), encoding="utf-8")
    print(f"case1: {len(list(out.glob('*.png')))} png + 1 corrupt jpg -> {out}")


# ---------------------------------------------------------------- Case 2

FIRST = ["Rajesh", "Priya", "Amit", "Sunita", "Deepak", "Kavita", "Suresh", "Anita",
         "Vikas", "Pooja", "Manoj", "Neha", "Ravi", "Geeta", "Sanjay", "Rekha",
         "Mohammed", "Farhan", "Arjun", "Lakshmi", "Ramesh", "Divya", "Nitin", "Seema", "Ajay"]
LAST = ["Kumar", "Sharma", "Verma", "Singh", "Yadav", "Gupta", "Patel", "Reddy",
        "Mishra", "Chauhan", "Joshi", "Nair", "Das", "Pandey", "Rao", "Tiwari",
        "Irfan", "Khan", "Mehta", "Iyer", "Prasad", "Menon", "Agarwal", "Devi", "Rathi"]
AGENCIES = ["StaffPro HR", "TeamLease", "Quess Corp"]
STATES = ["Maharashtra", "Haryana", "Karnataka"]


def gen_case2():
    out = SAMPLE / "case2" / "generated_tests"
    out.mkdir(parents=True, exist_ok=True)

    employees = []
    for i in range(25):
        name = f"{FIRST[i]} {LAST[i]}"
        gross = random.choice([13000, 14500, 15000, 16800, 18000, 21000])
        epf_wage = min(gross, 15000)
        employees.append({
            "name": name,
            "uan": "10" + "".join(random.choices("0123456789", k=10)),
            "ip": "31" + "".join(random.choices("0123456789", k=8)),
            "agency": random.choice(AGENCIES),
            "state": random.choice(STATES),
            "gross": gross,
            "epf_wage": epf_wage,
            "pf": round(0.12 * epf_wage),
            "esic": math.ceil(0.0075 * gross),
        })

    # scripted discrepancies (indices into the list)
    ecr_name = {e["uan"]: e["name"].upper() for e in employees}
    # name variants that SHOULD still match
    ecr_name[employees[0]["uan"]] = "KUMAR RAJESH"                # word order
    ecr_name[employees[2]["uan"]] = "AMIT VARMA"                  # spelling
    ecr_name[employees[16]["uan"]] = "MD IRFAN"                   # Mohammed Irfan -> MD
    ecr_name[employees[4]["uan"]] = "D YADAV"                     # initials
    # genuine name mismatches
    ecr_name[employees[7]["uan"]] = "SUNIL CHAUHAN"               # Anita Reddy's UAN
    ecr_name[employees[12]["uan"]] = "PRAKASH JHA"                # Ravi Das's UAN
    pf_amount_off = {employees[9]["uan"]: 150, employees[18]["uan"]: -240}   # amount mismatches
    pf_missing = {employees[5]["uan"], employees[20]["uan"]}                 # not in PF ECR

    esic_name = {e["ip"]: e["name"].upper() for e in employees}
    esic_name[employees[1]["ip"]] = "SHARMA PRIYA"
    esic_name[employees[10]["ip"]] = "RAKESH SAINI"               # genuine mismatch
    esic_amount_off = {employees[14]["ip"]: 18}
    esic_missing = {employees[6]["ip"], employees[22]["ip"]}

    # wagesheet: one employee with blank UAN to exercise the MISSING path
    blank_uan_idx = 24

    wb = Workbook()
    ws = wb.active
    ws.title = "Wagesheet"
    ws.append(["Vendor Wagesheet — June 2026"])
    ws.append([])
    ws.append(["Name", "UAN", "IP Number", "Agency", "State", "ESIC @ 0.75%", "PF @ 12%"])
    for i, e in enumerate(employees):
        ws.append([e["name"], "" if i == blank_uan_idx else e["uan"], e["ip"],
                   e["agency"], e["state"], e["esic"], e["pf"]])
    wb.save(out / "wagesheet.xlsx")

    # PF ECR PDF
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "EPFO - ELECTRONIC CHALLAN CUM RETURN (ECR)", ln=1)
    pdf.set_font("helvetica", "", 9)
    pdf.cell(0, 6, "Establishment: PROZO STAFFING PARTNERS | Wage Month: JUN-2026 | TRRN: 2262600451234", ln=1)
    pdf.ln(2)
    pdf.set_font("courier", "B", 8)
    pdf.cell(0, 6, "UAN          MEMBER NAME              GROSS   EPF    EPS    EDLI   EE     EPS-C  ER", ln=1)
    pdf.set_font("courier", "", 8)
    for e in employees:
        if e["uan"] in pf_missing:
            continue
        ee = e["pf"] + pf_amount_off.get(e["uan"], 0)
        eps_c = round(0.0833 * e["epf_wage"])
        er = ee - eps_c
        name = ecr_name[e["uan"]][:24].ljust(24)
        pdf.cell(0, 5, f"{e['uan']} {name} {e['gross']:<7} {e['epf_wage']:<6} {e['epf_wage']:<6} "
                       f"{e['epf_wage']:<6} {ee:<6} {eps_c:<6} {er}", ln=1)
    pdf.output(str(out / "pf_ecr.pdf"))

    # ESIC ECR PDF
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "ESIC - MONTHLY CONTRIBUTION HISTORY", ln=1)
    pdf.set_font("helvetica", "", 9)
    pdf.cell(0, 6, "Employer: PROZO STAFFING PARTNERS | Contribution Period: JUN-2026", ln=1)
    pdf.ln(2)
    pdf.set_font("courier", "B", 8)
    pdf.cell(0, 6, "IP NUMBER   IP NAME                  DAYS  TOTAL WAGES  IP CONTRIBUTION", ln=1)
    pdf.set_font("courier", "", 8)
    for e in employees:
        if e["ip"] in esic_missing:
            continue
        contrib = e["esic"] + esic_amount_off.get(e["ip"], 0)
        name = esic_name[e["ip"]][:24].ljust(24)
        pdf.cell(0, 5, f"{e['ip']}  {name} {random.randint(24, 26):<5} {e['gross']:<12} {contrib}", ln=1)
    pdf.output(str(out / "esic_ecr.pdf"))
    print(f"case2: wagesheet.xlsx + pf_ecr.pdf + esic_ecr.pdf -> {out}")


# ---------------------------------------------------------------- Case 3

# baseline %-of-revenue per line (mid-target) — see backend TARGETS
BASELINE = {"Manpower Cost": 25, "Packaging Cost": 7, "Power & Fuel": 6,
            "FC Rent": 25, "Equipment Rentals": 4.5, "Overheads": 9}
FCS = ["FC-Bhiwandi", "FC-Gurugram", "FC-Bangalore"]


def gen_case3():
    out = SAMPLE / "case3" / "generated_tests"
    out.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Daily Data"
    ws.append(["Day", "FC", "Revenue", "Manpower Cost", "Packaging Cost",
               "Power & Fuel", "FC Rent", "Equipment Rentals", "Overheads"])

    start = date(2026, 7, 1)
    for day_offset in range(10):
        d = start + timedelta(days=day_offset)
        for fc in FCS:
            revenue = random.randint(220, 480) * 1000
            pct = {k: v + random.uniform(-0.8, 0.8) for k, v in BASELINE.items()}

            if fc == "FC-Gurugram" and day_offset == 4:      # RED: CM2 crash
                pct["Manpower Cost"] = 33.0
                pct["Power & Fuel"] = 10.5
            if fc == "FC-Bhiwandi" and day_offset == 6:      # line-item-only breach
                pct["Packaging Cost"] = 10.4                  # above 9% max
                pct["Overheads"] = 7.4                        # compensate: CM2 stays green
            if fc == "FC-Bangalore" and day_offset == 8:     # BLUE: suspiciously high CM2
                pct["FC Rent"] = 9.0
                pct["Overheads"] = 3.2
            if fc == "FC-Gurugram" and day_offset == 7:      # YELLOW: CM2 slightly low
                pct["Manpower Cost"] = 30.0
                pct["FC Rent"] = 29.5
                pct["Overheads"] = 9.0

            ws.append([d.isoformat(), fc, revenue] +
                      [round(revenue * pct[k] / 100) for k in
                       ["Manpower Cost", "Packaging Cost", "Power & Fuel",
                        "FC Rent", "Equipment Rentals", "Overheads"]])

    ts = wb.create_sheet("Targets")
    ts.append(["Line Item", "Min %", "Max %"])
    for line, (lo, hi) in [("Manpower Cost", (22, 28)), ("Packaging Cost", (5, 9)),
                           ("Power & Fuel", (4, 8)), ("FC Rent", (22, 28)),
                           ("Equipment Rentals", (3, 6)), ("Overheads", (7, 11))]:
        ts.append([line, lo, hi])

    wb.save(out / "case_study_3.xlsx")
    print(f"case3: case_study_3.xlsx (30 FC-days incl. red/yellow/blue/line-breach) -> {out}")


if __name__ == "__main__":
    gen_case1()
    gen_case2()
    gen_case3()
    print("done")
