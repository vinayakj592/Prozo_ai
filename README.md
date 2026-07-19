# Prozo Ops — EIR Case Study Submission

One small web application that solves all three case studies. You upload a
file (or a batch of photos), the work runs on the server while you watch the
progress bar, and you download the finished result. No technical knowledge is
needed to operate it.

| # | Tool | You give it | You get back |
|---|------|-------------|--------------|
| 1 | **Parcel Scanner** (`/case1/`) | A batch of parcel photos | One row per photo: tracking number (AWB), weight, dimensions — or an honest flag when the photo can't be read safely. Download as CSV. |
| 2 | **ECR Compliance** (`/case2/`) | The vendor wagesheet (Excel) + the PF and ESIC filing PDFs | A verdict for every employee — Matched, Name mismatch, Amount mismatch, or Missing — for PF and ESIC separately. Download as a colour-coded Excel report. |
| 3 | **P&L Monitor** (`/case3/`) | The daily cost & revenue sheet | CM1/CM2 for every day, a chart, flagged problem days with plain-English explanations, and a daily digest you can send to a manager by email or Slack. Download as Excel. |

Full write-ups (approach, how correctness was checked, honest limitations):
[Case 1](docs/case1-parcel-scanner.md) · [Case 2](docs/case2-ecr-compliance.md) · [Case 3](docs/case3-pnl-monitor.md)

## Run it locally (under 15 minutes)

You need Python 3.10 or newer. Then, from this folder:

```bash
pip install -r backend/requirements.txt      # one-time, takes 2–4 minutes
cd backend
python manage.py runserver
```

Open **http://127.0.0.1:8000** in your browser. That's everything — one
command runs the whole app (the pages and the processing are served together),
and it works fully offline with **no accounts, no API keys, and no payment**.

To try it immediately, use the files in `sample_data/` — for example, drag the
photos from `sample_data/case1_images/prozo_samples/` into the Parcel Scanner.

## The three promises every tool keeps

- **Nothing freezes.** Big uploads are processed in the background. You see a
  live progress bar, and you can close the tab — when you come back, your most
  recent results load automatically.
- **Bad input gets a clear message, never a crash.** A corrupt file, an empty
  upload, or a wrong file type gets a sentence explaining what to fix.
- **When the system isn't sure, it says so.** A wrong answer written
  confidently is worse than an honest "please check this one" — every tool
  flags uncertain results instead of guessing.

## Checking that the answers are right

One command re-checks the whole system against answers that were verified by
a human reading the actual files and photos:

```bash
python scripts/test_accuracy.py
```

It runs 143 checks across all three case studies (every value from Prozo's own
sample photos and documents, plus deliberately broken inputs) and prints
PASS/FAIL for each. It currently passes 143/143.

## What's in each folder

```
backend/          The server code (Django, Python)
  server/           Settings and startup — no database is used or needed
  core/             One file per case study, named after what it does:
                      parcel_scanner.py, ecr_verification.py, pnl_monitor.py
                      plus jobs.py (background work) and views.py (web pages/API)
frontend/         The web pages (plain HTML + Tailwind styling, no build step)
sample_data/      Test data for each case study, split by where it came from:
                    .../prozo_samples/     files provided by Prozo
                    .../generated_tests/   files we created to test edge cases
outputs/          The results our system produced from the sample data
scripts/          Small helper scripts:
                    generate_sample_data.py  recreates the generated test files
                    run_samples.py           runs all three tools on the samples
                    test_accuracy.py         the 143-check accuracy suite
                    extend_case3_demo.py     adds 3 demo days to the P&L data
docs/             One write-up per case study
```

## Optional extras (all free, none required)

Copy `.env.example` to `.env` and fill in only what you want:

- **A Google AI key** (free from Google AI Studio) makes the Parcel Scanner
  read messy real-world photos with a vision model instead of the built-in
  text reader. Every answer it gives is double-checked before being trusted.
  Without a key, everything still works.
- **A Slack webhook or an email login** lets the P&L Monitor actually deliver
  the daily digest. Without them, you still see a full preview on screen.

The `.env` file is ignored by Git, so no keys or passwords can end up in the
repository.

## Deploying to the internet

Config files for two free hosts are included: `render.yaml` (Render) and
`Procfile` (Railway and similar). Set `DJANGO_DEBUG=0` and a `DJANGO_SECRET_KEY`
on the host. Two notes:

- Results are stored on the server's own disk, so on free hosts they last as
  long as the server does — fine for a demo.
- Small free servers (512MB memory) can't hold the Parcel Scanner's local
  photo-reading models — the server gets killed mid-batch. For those hosts,
  set `LOW_MEMORY_MODE=1` **and** a `GEMINI_API_KEY` (both already wired into
  `render.yaml`): the Parcel Scanner then reads photos with the Google AI
  vision model instead of the local reader. Everything else is unaffected.
  On your own machine or a 2GB+ server, leave `LOW_MEMORY_MODE` unset and the
  fully offline reader works as normal.

## Known limitations (short version — details in each case's write-up)

- Parcel Scanner: without the optional AI key, it can only reason about text
  it can read — it can't tell "no parcel" apart from "label hidden by a hand".
- ECR Compliance: the filing PDFs must contain selectable text; a scanned
  image of a filing would need an extra reading step we haven't built.
- P&L Monitor: digests are sent when you click Send; there is no built-in
  scheduler that sends them every morning by itself.
