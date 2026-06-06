"""Internal data model shared by every reader and downstream stage."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class Contact:
    """A single HR contact, normalized regardless of source file format."""

    email: str
    first_name: str | None = None
    last_name: str | None = None
    civility: str | None = None       # "M." / "Mme" — drives French greeting
    company: str | None = None
    role: str | None = None           # role/poste we're applying to
    source_file: str = ""
    raw: str = ""                     # original row/snippet, for manual review

    def as_row(self) -> dict:
        return asdict(self)

    @property
    def full_name(self) -> str:
        parts = [p for p in (self.first_name, self.last_name) if p]
        return " ".join(parts).strip()


# Column order used in the reviewable contacts.csv
CONTACT_FIELDS = [
    "email",
    "civility",
    "first_name",
    "last_name",
    "company",
    "role",
    "source_file",
    "raw",
]
