# Case Study 1 — Parcel Photos to Shipment Data

## What it does

Warehouse staff photograph parcels on the line. Today a person reads every
photo and types the details into a sheet. This tool does that step: you upload
a batch of photos (hundreds at once is fine), and it returns one row per photo
with the tracking number (AWB), weight, and dimensions — or an honest flag
when a clean read isn't possible. The whole batch downloads as a CSV file.

## How to try it

1. Start the app (see the main README) and open **/case1/**.
2. Drag in the photos from `sample_data/case1_images/prozo_samples/`
   (real photos from Prozo's scanning stations) and
   `sample_data/case1_images/generated_tests/` (tricky cases we made on
   purpose: an empty frame, two parcels in one shot, a blurred label, a
   cut-off label, a corrupt file).
3. Watch the progress bar, review the table, download the CSV.

## How it reads a photo

Two readers are available; the app picks automatically:

- **Built-in reader (always available, fully offline).** Software that finds
  and reads printed text in an image. The tool then looks for the patterns a
  shipping label uses: a tracking number near words like "AWB" or "Barcode",
  a weight like "11880 gm", dimensions like "60.3 × 39.9 × 40.3 cm".
- **AI vision reader (optional, free Google AI key).** Better at messy
  real-world photos, and can genuinely tell scenes apart — no parcel in
  frame, two parcels, a hand covering the label. **Its answers are not
  trusted blindly**: every tracking number it returns is double-checked
  against the built-in reader, and any disagreement is flagged for a human
  instead of picking one.

Real Prozo photos come in two styles, and both are handled: photos where the
scanning station has printed the details onto the image itself, and photos
where the details are on a paper label stuck to the parcel. The output marks
which kind each photo was.

## When it refuses to answer

The brief says a wrong extraction is worse than an honest flag, and the tool
is built around that rule:

| Flag | Meaning |
|------|---------|
| Extracted | One parcel, confident read |
| Needs review | Something was read but shouldn't be trusted — for example the number sits at the photo's edge and might be cut off, or the two readers disagree |
| No parcel | Nothing readable in the frame |
| Label unreadable | A label seems present but the text can't be read (blur, glare, obstruction) |
| Multiple parcels | More than one tracking number in one photo — values are left blank on purpose |
| Invalid image | The file isn't a readable image |

Real examples that shaped these rules: a label cut off at the photo's edge
produced a shorter number that *looked* valid — now it's flagged, not
reported. One station prints a combined code like `41306503_19109110324251`
(a bag code joined to the tracking number) — the tool reports only the
tracking number, never the two glued together.

## How we know the answers are right

All ten of Prozo's sample photos were read by a human first, and every value
(tracking number, weight, dimensions) was written into an automatic check:

```bash
python scripts/test_accuracy.py
```

The built-in reader currently gets **10 out of 10 photos fully correct**, and
the optional AI reader independently produces the exact same values. The
deliberately broken photos all produce the right flags. These checks run as
part of the 143-check suite, so any future change that hurts accuracy fails
loudly before it ships.

## Known limitations

- Without the optional AI key, the tool reasons only about text it can read.
  A photo with no readable text is reported as "no parcel" even if a parcel
  is there with its label hidden — the honest flag is right, but the *reason*
  is less precise than the AI reader gives.
- If a label prints two weights (volumetric and actual), the tool prefers the
  one labelled as actual weight; an unusual label layout could still pick the
  wrong one.

## What I'd improve with more time

- A small object detector to count parcels before reading, so "two parcels"
  and "no parcel" are caught by sight rather than inferred from text.
- Checksum rules per courier (many tracking-number formats are verifiable),
  which would upgrade some "needs review" flags to confident reads.
- Thumbnails in the results table so a person can clear flagged photos in
  one glance.
