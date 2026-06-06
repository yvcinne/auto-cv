"""SMTP sending with attachment, UTF-8, rate limiting, retries, resume."""

from __future__ import annotations

import csv
import smtplib
import ssl
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path


class Mailer:
    def __init__(self, smtp: dict):
        self.host = smtp["host"]
        self.port = int(smtp["port"])
        self.user = smtp["user"]
        self.password = smtp["password"]
        self.use_ssl = bool(smtp.get("use_ssl", self.port == 465))

    def _connect(self) -> smtplib.SMTP:
        if self.use_ssl:
            server = smtplib.SMTP_SSL(self.host, self.port,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(self.host, self.port)
            server.starttls(context=ssl.create_default_context())
        server.login(self.user, self.password)
        return server

    def build(self, to_email: str, subject: str, body: str,
              sender_name: str, sender_email: str,
              attachments: list[str] | None = None) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = f"{sender_name} <{sender_email}>" if sender_name else sender_email
        msg["To"] = to_email
        msg["Subject"] = subject                  # EmailMessage handles UTF-8 headers
        msg.set_content(body, charset="utf-8")
        for path in attachments or []:
            p = Path(path)
            if not p.exists():
                raise FileNotFoundError(f"Attachment not found: {p}")
            data = p.read_bytes()
            msg.add_attachment(data, maintype="application", subtype="octet-stream",
                               filename=p.name)
        return msg

    def send(self, msg: EmailMessage, retries: int = 2) -> None:
        last_err = None
        for attempt in range(retries + 1):
            try:
                with self._connect() as server:
                    server.send_message(msg)
                return
            except (smtplib.SMTPException, OSError) as e:
                last_err = e
                if attempt < retries:
                    time.sleep(2 ** attempt * 3)
        raise last_err


# --- send log (idempotency) ---------------------------------------------

def load_sent(log_path: str | Path) -> set[str]:
    path = Path(log_path)
    if not path.exists():
        return set()
    sent = set()
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("status") == "sent" and row.get("email"):
                sent.add(row["email"].lower())
    return sent


def append_log(log_path: str | Path, email: str, status: str, detail: str = "") -> None:
    path = Path(log_path)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "email", "status", "detail"])
        w.writerow([datetime.now(timezone.utc).isoformat(), email, status, detail])
