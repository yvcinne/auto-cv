"""Turn raw records (from any reader) into normalized Contact objects.

Two paths:
  1. Tabular records with recognizable headers -> map columns by synonym.
  2. Anything else (free text, unrecognized columns) -> regex-scan for
     emails and grab nearby name-like tokens.
"""

from __future__ import annotations

from rapidfuzz import fuzz

from .models import Contact
from . import normalizer as N


# Accent-free keyword synonyms (matched against accent-stripped headers).
HEADER_SYNONYMS: dict[str, list[str]] = {
    "email": ["email", "e-mail", "mail", "courriel", "adresse mail",
              "adresse e-mail", "adresse", "contact mail"],
    "first_name": ["prenom", "first name", "firstname", "given name"],
    "last_name": ["nom", "last name", "lastname", "surname", "nom de famille",
                  "famille"],
    "name": ["nom complet", "name", "full name", "contact", "responsable",
             "interlocuteur", "destinataire"],
    "civility": ["civilite", "titre", "title", "salutation", "genre",
                 "m/mme", "m./mme"],
    "company": ["entreprise", "societe", "company", "organisation",
                "organization", "employeur", "structure", "raison sociale"],
    "role": ["poste", "fonction", "role", "position", "intitule", "metier"],
}

_FUZZ_THRESHOLD = 86


def extract(records: list[dict], source_file: str) -> list[Contact]:
    contacts: list[Contact] = []
    for rec in records:
        if "_text" in rec:
            contacts.extend(_from_text(rec["_text"], source_file))
        else:
            c = _from_row(rec, source_file)
            if c:
                contacts.append(c)
            else:
                # Headers unrecognized — fall back to scanning cell values.
                blob = " ".join(str(v) for v in rec.values() if v)
                contacts.extend(_from_text(blob, source_file))
    return contacts


# --- structured rows -----------------------------------------------------

def _match_header(header: str) -> str | None:
    """Return the canonical field for a column header, or None."""
    h = N.strip_accents(header)
    if not h:
        return None
    best_field, best_score = None, 0
    for field, synonyms in HEADER_SYNONYMS.items():
        for syn in synonyms:
            score = fuzz.ratio(h, syn)
            if h == syn or syn in h or h in syn:
                score = max(score, 95)
            if score > best_score:
                best_field, best_score = field, score
    return best_field if best_score >= _FUZZ_THRESHOLD else None


def _from_row(rec: dict, source_file: str) -> Contact | None:
    mapping: dict[str, str] = {}            # canonical field -> column key
    for col in rec:
        field = _match_header(col)
        if field and field not in mapping:
            mapping[field] = col

    email = N.clean_email(rec.get(mapping["email"])) if "email" in mapping else None
    # If no email column matched, scan the row's values for one.
    if not email:
        for v in rec.values():
            found = N.find_emails(str(v)) if v else []
            if found:
                email = N.clean_email(found[0])
                break
    if not N.is_valid_email(email):
        return None

    first = N.clean_name(rec.get(mapping["first_name"])) if "first_name" in mapping else None
    last = N.clean_name(rec.get(mapping["last_name"])) if "last_name" in mapping else None
    if not (first or last) and "name" in mapping:
        first, last = _split_name(rec.get(mapping["name"]))

    return Contact(
        email=email,
        first_name=first,
        last_name=last,
        civility=N.normalize_civility(rec.get(mapping["civility"])) if "civility" in mapping else None,
        company=N.clean_name(rec.get(mapping["company"])) if "company" in mapping else None,
        role=N.clean_name(rec.get(mapping["role"])) if "role" in mapping else None,
        source_file=source_file,
        raw=" | ".join(f"{k}={v}" for k, v in rec.items() if v),
    )


# --- free text -----------------------------------------------------------

def _from_text(text: str, source_file: str) -> list[Contact]:
    """Anchor on each email; pull a plausible name from the same line."""
    contacts: list[Contact] = []
    for line in (text or "").splitlines():
        for email in N.find_emails(line):
            email = N.clean_email(email)
            if not N.is_valid_email(email):
                continue
            first, last = _name_from_context(line, email)
            contacts.append(Contact(
                email=email,
                first_name=first,
                last_name=last,
                source_file=source_file,
                raw=line.strip(),
            ))
    return contacts


def _name_from_context(line: str, email: str) -> tuple[str | None, str | None]:
    """Heuristic: capitalized words on the line, minus the email itself."""
    without_email = line.replace(email, " ")
    tokens = [t for t in N.clean_name(without_email).split()
              if t[:1].isupper() and "@" not in t and t.isalpha()] if without_email else []
    if len(tokens) >= 2:
        return tokens[0], tokens[1]
    if len(tokens) == 1:
        return None, tokens[0]
    return None, None


def _split_name(value: str | None) -> tuple[str | None, str | None]:
    cleaned = N.clean_name(value)
    if not cleaned:
        return None, None
    parts = cleaned.split()
    if len(parts) == 1:
        return None, parts[0]
    return parts[0], " ".join(parts[1:])
