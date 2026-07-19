# Case Study 3 — Daily FC P&L Monitor & Alert Digest

## What it does

Every fulfilment centre produces daily cost and revenue numbers. Leadership
needs to know the same day when margins slip — and which cost line caused it.
This tool watches the numbers so nobody has to eyeball spreadsheets:

- It computes the two margin figures for every day: **CM1** (revenue minus
  manpower and packaging) and **CM2** (CM1 minus all remaining costs), each
  shown as a percentage of revenue.
- It flags any day where a cost line is outside its allowed range, or where
  CM1/CM2 drift more than 3 points outside their bands (CM1: 65–70%,
  CM2: 15–30%).
- Every day gets a colour: **Red** (CM2 below 12%), **Yellow** (12–14.9% or
  30–32.9%), **Green** (15–30%), **Blue** (above 33% — suspiciously high,
  usually a sign costs were under-reported).
- Every flagged day gets a plain-English explanation: how big the miss was,
  which cost lines broke their limits sorted by impact, and a recommended
  action.
- A daily digest per centre can be sent to its manager by email or Slack, and
  the dashboard shows every day at a glance: a colour-coded chart, a
  searchable day inspector, the full anomaly log, and the Excel download.

## How to try it

1. Start the app (see the main README) and open **/case3/**.
2. Upload `sample_data/case3/generated_tests/Case Study 3 extended demo.xlsx`
   (Prozo's real 100-day workbook plus three demo days — see below).
3. Explore: click chart bars, search a day, read the insights, preview the
   digest, download the report.

## Design choice: rules, not guesswork

The margin math and the flag rules are exact arithmetic, so this tool computes
them exactly rather than asking an AI model to estimate them — the same input
always gives the same, checkable answer. The workflow is still the "watch →
detect → explain → notify" shape the brief asks for; each step is a separate,
swappable piece.

## It accepts the files people actually have

Verified against Prozo's real workbook, which differs from a tidy example:

- The allowed ranges live on the first tab ("Ideal FC Criteria") written as
  text like "25 - 27%" — the tool reads them from there. A file with no
  ranges falls back to sensible documented defaults.
- The data sits on the second tab, with an empty padding column and the
  headings a few rows down — the tool finds the table wherever it is.
- Days are numbered 1–100 rather than dated — both day numbers and real
  calendar dates work everywhere.
- Column names are matched carefully: "Manpower" and "Manpower Cost" are the
  same column, and "FC Rent" is never confused with "Equipment Rentals".
- There's no centre column in the sample (one centre); a file with a
  FC/Centre column gets a per-centre dashboard automatically.

## How we know the answers are right

Day 1 of Prozo's workbook was computed by hand with a calculator and compared
with the tool's output — every percentage, both margins (CM1 61.8%, CM2
17.8%), and the exact set of flags match. The workbook's six target ranges,
the file's one fully clean day (Day 90), and the demo days are all locked into
the automatic check:

```bash
python scripts/test_accuracy.py
```

## Sample data and the four required scenarios

The real workbook already shows clean days, red days, and yellow days — but
never a suspiciously-high blue day. The brief invites extending the data, so
`scripts/extend_case3_demo.py` adds three clearly-marked demo days to a copy:

- **Day 101** — one cost line over its limit while both margins stay healthy
- **Day 102** — CM2 at 41.5%, the suspicious "blue" case
- **Day 103** — a fully clean day

One run of the extended file therefore demonstrates all four required
scenarios. The original Prozo file is kept untouched in
`sample_data/case3/prozo_samples/`.

## How this system could get smarter over time

- **Memory of past days.** Store each day's results, then alert on trends —
  "manpower cost has risen four days in a row" — not just single bad days.
- **Manual overrides.** Let a manager acknowledge a flag with a reason
  ("festival-week staffing"); the same cause next week wouldn't re-alert, and
  every override stays on record.
- **Targets that learn.** Set each centre's allowed ranges from its own last
  90 days instead of one fixed table — a small-town centre's normal rent
  share isn't a metro centre's.
- **Automatic delivery.** A morning schedule that sends each manager their
  digest without anyone clicking, and escalates if a red day sits
  unacknowledged by end of day.

## Known limitations

- Digests are sent when you click Send; there's no built-in scheduler yet
  (the "automatic delivery" item above).
- Days with zero or missing revenue are skipped rather than analysed.
- Email/Slack delivery needs a free account detail in `.env` (explained in
  the main README); without one, the digest shows as an on-screen preview.
