"""Render the French email (subject + body) for a Contact."""

from __future__ import annotations

from pathlib import Path
from string import Template

from .models import Contact


def french_greeting(contact: Contact) -> str:
    """Formal French greeting. Never guess gender — default to neutral."""
    if contact.civility and contact.last_name:
        return f"{contact.civility} {contact.last_name}"
    if contact.civility:
        return "Monsieur" if contact.civility == "M." else "Madame"
    return "Madame, Monsieur"


def _fields(contact: Contact, sender: dict) -> dict:
    role = contact.role or sender.get("default_role", "")
    return {
        "greeting": french_greeting(contact),
        "first_name": contact.first_name or "",
        "last_name": contact.last_name or "",
        "full_name": contact.full_name,
        "company": contact.company or "",
        "role": role,
        "sender_name": sender.get("name", ""),
        "sender_email": sender.get("email", ""),
        "sender_phone": sender.get("phone", ""),
    }


def render(contact: Contact, template_path: str | Path, sender: dict) -> tuple[str, str]:
    """Return (subject, body). First non-empty line starting with 'Objet :'
    is used as the subject; the rest is the body."""
    raw = Path(template_path).read_text(encoding="utf-8")
    filled = Template(raw).safe_substitute(_fields(contact, sender))

    lines = filled.splitlines()
    subject = ""
    body_start = 0
    for i, line in enumerate(lines):
        if line.strip().lower().startswith("objet :"):
            subject = line.split(":", 1)[1].strip()
            body_start = i + 1
            break
    body = "\n".join(lines[body_start:]).lstrip("\n")
    if not subject:
        subject = sender.get("default_subject", "Candidature")
    return subject, body
