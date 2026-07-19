# Case Study 2 — Wagesheet vs ECR Compliance Check

## What it does

Every month a manpower vendor submits a wagesheet (what was deducted from each
employee's salary) and two government filing proofs — a PF ECR and an ESIC ECR
— as PDFs. The compliance team must confirm, person by person, that what was
deducted was actually deposited: right person, right ID number, right amount.

This tool does that matching. For every employee in the wagesheet it gives two
independent verdicts (one against the PF filing, one against the ESIC filing):

- **Matched** — ID found, name matches, amount matches.
- **Name mismatch** — the ID exists in the filing but belongs to a
  different-looking name. Both names are shown.
- **Amount mismatch** — right person, wrong amount. Both amounts and the
  difference are shown.
- **Missing** — the employee's ID doesn't appear in the filing at all.

The result downloads as an Excel report with separate PF and ESIC sheets
(colour-coded) plus a summary count sheet.

## How to try it

1. Start the app (see the main README) and open **/case2/**.
2. Upload the three files from `sample_data/case2/prozo_samples/` — the
   wagesheet, the PF ECR, and the ESIC ECR.
3. Review the verdicts on screen and download the Excel report.

## How the matching works (and the judgment calls)

**Reading the PDFs.** The tool reads the filings line by line rather than
expecting a fixed layout, so it works on real filings that run to hundreds of
pages, not just this sample. It knows the quirks of the real formats: rows
carry serial numbers and day counts that must never be mistaken for money, and
the PF filing prints each name twice (the tool shows it once).

**Finding the deposited amount.** Instead of trusting column positions, the
tool finds the amount that equals the legal rate (12% of wages for PF, 0.75%
for ESIC) applied to another number on the same row. When no number fits the
rate — which is exactly what a genuine wrong-amount case looks like — it falls
back to the filing's standard column order, so the real deposited amount is
still reported correctly.

**Comparing names.** Real names vary in spelling and word order, and the brief
asks for judgment: catch genuine mismatches without raising false alarms on
trivial differences. The rules, in plain terms:

- Word order doesn't matter: "Kumar Rajesh" matches "Rajesh Kumar".
- Small spelling differences pass: "Varma" matches "Verma".
- Initials pass: "D Yadav" matches "Deepak Yadav".
- Common short forms pass: "MD" matches "Mohammed".
- Genuinely different names fail: "Renu Sharma" is **not** accepted for
  "Rekha Sharma", and "Dinesh Prasad" is **not** accepted for
  "Devendra Prasad" — both are flagged for a human.
- Amounts within ₹2 are treated as rounding, not a mismatch.

## How we know the answers are right

Prozo's sample set contains 12 employees with planted traps, and a human
worked out the correct verdict for every one before running the tool. All
**24 verdicts (12 employees × PF and ESIC) come out correct**, including the
tricky ones — the employee whose PF name is wrong but ESIC name is right, the
₹300 and ₹20 amount differences, and the people missing from one filing but
not the other. Zero false alarms on the clean rows. These are locked into the
automatic check:

```bash
python scripts/test_accuracy.py
```

## Known limitations

- The filing PDFs must contain selectable text. A scanned photo of a filing
  would need a photo-reading step first (the same technology as Case 1) —
  not built yet.
- The name rules are a deliberate balance. A very short name plus a common
  surname (say "S Kumar") would match any "S… Kumar", which is the price of
  accepting initials. Borderline cases err toward flagging.
- If a filing used a completely unfamiliar table layout and the rate check
  also found nothing, the amount could be misread — the rate check makes this
  unlikely, but not impossible.

## What I'd improve with more time

- A photo-reading step so scanned filings work too.
- A review screen where a person can approve or reject the borderline name
  matches, and the tool remembers those decisions for next month.
- Reading the filing's column headers when present, as a third safety net for
  finding the right amount column.
