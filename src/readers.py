"""Readers: turn any input file into a uniform intermediate form.

Each reader returns a list of "records". A record is just a dict of
column-name -> value (for tabular files) OR {"_text": "..."} for free
text extracted from a PDF page. The extractor consumes both shapes.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pdfplumber


SUPPORTED = {".csv", ".xlsx", ".xls", ".pdf"}


def read_file(path: str | Path) -> list[dict]:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".csv":
        return _read_csv(path)
    if ext in (".xlsx", ".xls"):
        return _read_excel(path)
    if ext == ".pdf":
        return _read_pdf(path)
    raise ValueError(f"Unsupported file type: {ext} ({path.name})")


def discover(folder: str | Path) -> list[Path]:
    """All supported files in a folder (non-recursive)."""
    folder = Path(folder)
    return sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED
    )


# --- tabular -------------------------------------------------------------

def _read_csv(path: Path) -> list[dict]:
    # Try a few encodings/separators since French exports vary wildly.
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            df = pd.read_csv(path, dtype=str, sep=None, engine="python", encoding=enc)
            return _df_to_records(df)
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    # Last resort: tolerant read
    df = pd.read_csv(path, dtype=str, encoding="latin-1", on_bad_lines="skip")
    return _df_to_records(df)


def _read_excel(path: Path) -> list[dict]:
    # Read every sheet; merge records.
    sheets = pd.read_excel(path, dtype=str, sheet_name=None, engine="openpyxl")
    records: list[dict] = []
    for df in sheets.values():
        records.extend(_df_to_records(df))
    return records


def _df_to_records(df: pd.DataFrame) -> list[dict]:
    df = df.where(pd.notna(df), None)
    df.columns = [str(c).strip() for c in df.columns]
    return df.to_dict(orient="records")


# --- pdf -----------------------------------------------------------------

def _read_pdf(path: Path) -> list[dict]:
    """Prefer structured tables; fall back to raw page text."""
    records: list[dict] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables() or []
            used_table = False
            for table in tables:
                rows = _table_to_records(table)
                if rows:
                    records.extend(rows)
                    used_table = True
            if not used_table:
                text = page.extract_text() or ""
                if text.strip():
                    records.append({"_text": text})
    return records


def _table_to_records(table: list[list]) -> list[dict]:
    if not table or len(table) < 2:
        return []
    header = [(c or "").strip() for c in table[0]]
    # If the header row looks like data (contains an @), treat all as text.
    if any(h and "@" in h for h in header):
        return [{"_text": "\n".join(" ".join(str(c or "") for c in r) for r in table)}]
    records = []
    for row in table[1:]:
        rec = {}
        for h, val in zip(header, row):
            key = h if h else f"col{len(rec)}"
            rec[key] = (val or "").strip() or None
        records.append(rec)
    return records
