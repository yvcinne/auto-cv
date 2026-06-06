"""Cleaning, accent-aware matching helpers, email validation, dedup."""

from __future__ import annotations

import re
import unicodedata

from .models import Contact


EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
# Reasonable RFC-lite validity check (we keep accents out of the local part).
VALID_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")


def strip_accents(text: str) -> str:
    """Lowercased, accent-free form — for header/keyword matching only.

    Never store this back onto a Contact; French names keep their accents.
    """
    if text is None:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    no_marks = "".join(c for c in nfkd if not unicodedata.combining(c))
    return no_marks.lower().strip()


def find_emails(text: str) -> list[str]:
    return EMAIL_RE.findall(text or "")


def clean_email(email: str | None) -> str | None:
    if not email:
        return None
    e = str(email).strip().lower()
    e = e.replace("mailto:", "").strip(" <>;,")
    return e or None


def is_valid_email(email: str | None) -> bool:
    return bool(email) and bool(VALID_EMAIL_RE.match(email))


def clean_name(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"\s+", " ", str(value)).strip(" ,;:.\t")
    return v or None


def normalize_civility(value: str | None) -> str | None:
    """Map free text to 'M.' / 'Mme', else None (neutral greeting)."""
    if not value:
        return None
    v = strip_accents(value)
    if v in ("m", "m.", "mr", "monsieur", "mister", "homme", "h"):
        return "M."
    if v in ("mme", "mme.", "madame", "mrs", "ms", "miss", "mlle", "femme", "f"):
        return "Mme"
    return None


def dedupe(contacts: list[Contact]) -> list[Contact]:
    """Keep first occurrence per email; merge in any missing fields."""
    seen: dict[str, Contact] = {}
    for c in contacts:
        if not c.email:
            continue
        if c.email not in seen:
            seen[c.email] = c
            continue
        existing = seen[c.email]
        for fld in ("first_name", "last_name", "civility", "company", "role"):
            if not getattr(existing, fld) and getattr(c, fld):
                setattr(existing, fld, getattr(c, fld))
    return list(seen.values())
