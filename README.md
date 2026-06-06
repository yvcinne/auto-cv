# auto-cv

Extract HR contacts from **CSV / Excel / text PDF** files (French or English,
any layout) and send each one a personalized **French** application email with
your CV attached.

Designed around a **two-phase, review-gated** workflow so a bad extraction
never reaches a real recruiter.

## How it works

```
data/*.csv|xlsx|pdf
      │  readers.py      one reader per format -> uniform records
      ▼
   extractor.py          records -> Contact objects
      │                    - tabular: fuzzy-match headers (FR+EN synonyms)
      │                    - free text / unknown headers: regex-scan emails
      ▼
  normalizer.py          clean, validate, accent-aware dedupe
      ▼
output/contacts.csv  ◄── YOU REVIEW & EDIT THIS FILE
      │
      ▼  templater.py + sender.py
   emails (French, UTF-8, CV attached, rate-limited, resumable)
```

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env          # put your Gmail App Password in SMTP_PASSWORD
```

Then edit `config.yaml`:
- `sender`: your name, email, phone, default role/subject
- `smtp.user`: your Gmail address
- `paths.attachments`: path to your CV (put the PDF in `attachments/`)

> Gmail needs an **App Password** (Account → Security → 2-Step Verification →
> App passwords), not your normal password.

## Usage

```bash
# 1. Drop contact files into data/
# 2. Extract:
python main.py extract

# 3. Open output/contacts.csv, fix/delete any bad rows.
#    (Especially names from PDFs — extraction there is best-effort.)

# 4. Preview the rendered French emails WITHOUT sending:
python main.py send --dry-run     # writes output/preview/*.txt

# 5. Send for real:
python main.py send
```

### Terminal UI

Output is rendered with [`rich`](https://github.com/Textualize/rich):
- `extract` shows a banner, per-file `✓/✗` status, and a table of the
  extracted contacts (email / civility / name / company / role / source).
- `send` shows a summary panel, a **live progress bar** (count, elapsed, ETA)
  with green `✓` / red `✗` per recipient, and a final result panel.

`send` is **resumable**: successful sends are logged to `output/send_log.csv`
and skipped on re-run, so a crash mid-batch never double-emails anyone.
Rate limiting (`sending.delay_seconds`) and a `daily_limit` keep you under
Gmail's ~500/day cap.

## Handling "any content"

- **Headers are detected, not assumed** — `Adresse e-mail`, `courriel`,
  `mail`, `email` all map to the email field via accent-stripped fuzzy
  matching (`src/extractor.py: HEADER_SYNONYMS`). Add synonyms there.
- **No usable headers?** Every cell/line is regex-scanned for emails; names
  are pulled from context (lossy — that's what the review step is for).
- **PDFs**: structured tables first (`pdfplumber.extract_tables`), then raw
  text. Scanned/image PDFs are **not** supported yet (would need OCR).
- **French**: accents preserved in names; emails sent UTF-8; greeting is
  `M./Mme {Nom}` when civility is known, else the neutral `Madame, Monsieur`
  (gender is never guessed).

## Customizing the email

Edit `templates/email_fr.txt`. The first `Objet :` line becomes the subject.
Placeholders: `$greeting $first_name $last_name $full_name $company $role
$sender_name $sender_email $sender_phone`.

## Not included (yet)

- OCR for scanned PDFs (`pytesseract` + `tesseract-ocr-fra`)
- MX/deliverability checks
- HTML email bodies
```
