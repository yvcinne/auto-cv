#!/usr/bin/env python3
"""auto-cv: extract HR contacts from CSV/Excel/PDF and send French emails.

Two-phase, review-gated workflow:

    python main.py extract        # files in data/  -> output/contacts.csv
    # ... open contacts.csv, fix/delete rows ...
    python main.py send --dry-run # render previews to output/preview/
    python main.py send           # actually send (uses reviewed contacts.csv)

Run `python main.py <command> -h` for options.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.progress import (BarColumn, MofNCompleteColumn, Progress, SpinnerColumn,
                           TextColumn, TimeElapsedColumn, TimeRemainingColumn)
from rich.table import Table

from src import readers, extractor
from src.models import Contact, CONTACT_FIELDS
from src import normalizer as N
from src.templater import render
from src.sender import Mailer, load_sent, append_log

console = Console()


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# --- extract -------------------------------------------------------------

def cmd_extract(cfg: dict, args) -> int:
    input_dir = Path(cfg["paths"]["input_dir"])
    out_path = Path(cfg["paths"]["contacts_csv"])
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files = readers.discover(input_dir)
    if not files:
        console.print(Panel(f"No supported files in [bold]{input_dir}/[/] "
                            "(.csv .xlsx .pdf)", title="auto-cv · extract",
                            border_style="red"))
        return 1

    console.print(Panel(f"Reading [bold]{len(files)}[/] file(s) from "
                        f"[cyan]{input_dir}/[/]", title="auto-cv · extract",
                        border_style="cyan"))

    all_contacts: list[Contact] = []
    for fp in files:
        try:
            records = readers.read_file(fp)
            found = extractor.extract(records, source_file=fp.name)
            all_contacts.extend(found)
            console.print(f"  [green]✓[/] {fp.name} "
                          f"[dim]→ {len(found)} contact(s)[/]", highlight=False)
        except Exception as e:                       # keep going on bad files
            console.print(f"  [red]✗[/] {fp.name} [red]ERROR {e}[/]")

    contacts = N.dedupe(all_contacts)
    contacts = [c for c in contacts if N.is_valid_email(c.email)]

    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CONTACT_FIELDS)
        w.writeheader()
        for c in contacts:
            w.writerow({k: c.as_row().get(k, "") for k in CONTACT_FIELDS})

    _print_contacts_table(contacts)
    dropped = len(all_contacts) - len(contacts)
    console.print(Panel(
        f"[bold green]{len(contacts)}[/] unique contact(s) → [cyan]{out_path}[/]"
        f"   [dim](deduped/dropped: {dropped})[/]\n"
        "Review/clean that file, then: [bold]python main.py send --dry-run[/]",
        border_style="green"))
    return 0


def _print_contacts_table(contacts: list[Contact]) -> None:
    if not contacts:
        return
    table = Table(title="Extracted contacts", show_lines=False,
                  header_style="bold magenta")
    table.add_column("Email", style="cyan", no_wrap=True)
    table.add_column("Civ.", justify="center")
    table.add_column("Name")
    table.add_column("Company")
    table.add_column("Role")
    table.add_column("Source", style="dim")
    preview = contacts[:25]
    for c in preview:
        name = c.full_name or "[red]—[/]"
        table.add_row(c.email, c.civility or "", name, c.company or "",
                      c.role or "", c.source_file)
    if len(contacts) > len(preview):
        table.add_row(f"[dim]… +{len(contacts) - len(preview)} more[/]",
                      "", "", "", "", "")
    console.print(table)


# --- send ----------------------------------------------------------------

def _read_reviewed(path: Path) -> list[Contact]:
    contacts = []
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            email = N.clean_email(row.get("email"))
            if not N.is_valid_email(email):
                continue
            contacts.append(Contact(
                email=email,
                civility=(row.get("civility") or None),
                first_name=(row.get("first_name") or None),
                last_name=(row.get("last_name") or None),
                company=(row.get("company") or None),
                role=(row.get("role") or None),
                source_file=row.get("source_file", ""),
            ))
    return contacts


def cmd_send(cfg: dict, args) -> int:
    contacts_csv = Path(cfg["paths"]["contacts_csv"])
    if not contacts_csv.exists():
        console.print(f"[red]{contacts_csv} not found. Run "
                      "[bold]extract[/] first.[/]")
        return 1

    contacts = _read_reviewed(contacts_csv)
    if not contacts:
        console.print("[yellow]No valid contacts to send to.[/]")
        return 1

    sender = cfg["sender"]
    template = cfg["paths"]["template"]
    attachments = cfg["paths"].get("attachments", [])
    sending = cfg.get("sending", {})

    sent_already = load_sent(cfg["paths"]["send_log"])
    queue = [c for c in contacts if c.email not in sent_already]
    skipped = len(contacts) - len(queue)
    limit = int(sending.get("daily_limit", 400))
    capped = ""
    if len(queue) > limit:
        capped = f"   [yellow]capped to daily_limit={limit}[/]"
        queue = queue[:limit]

    mode = "DRY RUN (preview only)" if args.dry_run else "SENDING"
    console.print(Panel(
        f"[bold]{mode}[/]\n"
        f"Contacts: [bold]{len(contacts)}[/]   "
        f"Already sent (skipped): [yellow]{skipped}[/]   "
        f"To process: [bold green]{len(queue)}[/]{capped}",
        title="auto-cv · send",
        border_style="yellow" if args.dry_run else "green"))

    if args.dry_run:
        preview_dir = Path(cfg["paths"]["preview_dir"])
        preview_dir.mkdir(parents=True, exist_ok=True)
        for c in queue:
            subject, body = render(c, template, sender)
            fname = preview_dir / f"{c.email.replace('@', '_at_')}.txt"
            fname.write_text(
                f"To: {c.email}\nSubject: {subject}\n"
                f"Attachments: {', '.join(attachments)}\n\n{body}",
                encoding="utf-8",
            )
        console.print(f"[green]✓[/] {len(queue)} preview(s) → "
                      f"[cyan]{preview_dir}/[/]\n"
                      "Inspect them, then run [bold]without --dry-run[/] to send.",
                      highlight=False)
        return 0

    # Real send
    load_dotenv()
    smtp = dict(cfg["smtp"])
    smtp["password"] = os.environ.get("SMTP_PASSWORD", "")
    if not smtp["password"]:
        console.print("[red]SMTP_PASSWORD not set (see .env.example).[/]")
        return 1

    mailer = Mailer(smtp)
    delay = float(sending.get("delay_seconds", 15))
    retries = int(sending.get("retries", 2))
    log = cfg["paths"]["send_log"]
    Path(log).parent.mkdir(parents=True, exist_ok=True)

    ok = fail = 0
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]Sending"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("• elapsed"),
        TimeElapsedColumn(),
        TextColumn("• eta"),
        TimeRemainingColumn(),
        console=console,
    )
    with progress:
        task = progress.add_task("send", total=len(queue))
        for i, c in enumerate(queue, 1):
            subject, body = render(c, template, sender)
            try:
                msg = mailer.build(c.email, subject, body,
                                   sender.get("name", ""), sender["email"],
                                   attachments)
                mailer.send(msg, retries=retries)
                append_log(log, c.email, "sent", subject)
                ok += 1
                progress.console.print(f"  [green]✓[/] {c.email}",
                                       highlight=False)
            except Exception as e:
                append_log(log, c.email, "failed", str(e))
                fail += 1
                progress.console.print(f"  [red]✗[/] {c.email} [red]({e})[/]",
                                       highlight=False)
            progress.advance(task)
            if i < len(queue):
                time.sleep(delay)

    color = "green" if fail == 0 else "red"
    console.print(Panel(
        f"[bold green]sent={ok}[/]   [bold red]failed={fail}[/]   "
        f"[yellow]skipped={skipped}[/]\nLog: [cyan]{log}[/]",
        title="Done", border_style=color))
    return 0 if fail == 0 else 2


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-c", "--config", default="config.yaml")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("extract", help="parse data/ files into contacts.csv")
    sp = sub.add_parser("send", help="send (or preview) emails")
    sp.add_argument("--dry-run", action="store_true",
                    help="render previews instead of sending")
    args = p.parse_args()

    cfg = load_config(args.config)
    if args.command == "extract":
        return cmd_extract(cfg, args)
    if args.command == "send":
        return cmd_send(cfg, args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
