"""Preview a private PVPSIT roster. Applying requires a server-side database URL."""
import argparse
import csv
import os
import re
from collections import Counter
from pathlib import Path

from pypdf import PdfReader


def read_rows(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            fields = ("academic_year", "registration_number", "full_name", "email")
            if not set(fields).issubset(reader.fieldnames or []):
                raise ValueError("Missing required CSV columns.")
            return [tuple((row[f] or "").strip() for f in fields) for row in reader]
    if path.suffix.lower() != ".pdf":
        raise ValueError("Select a PDF or CSV roster.")
    rows = []
    for page in PdfReader(path).pages:
        for line in (page.extract_text() or "").splitlines():
            line = line.strip()
            if not line or line.lower().startswith("year first name"):
                continue
            match = re.fullmatch(r"([IVX]+\s+YEAR)\s+(\S+)\s+(.+?)\s+(\S+)", line, re.I)
            rows.append(match.groups() if match else ("", "", "", ""))
    return rows


def validate(path):
    rows = [(year.upper(), roll.upper(), " ".join(name.split()), email.lower())
            for year, roll, name, email in read_rows(path)]
    rolls = Counter(row[1] for row in rows)
    emails = Counter(row[3] for row in rows)
    valid = [row for row in rows if row[0] and row[2]
             and re.fullmatch(r"[A-Z0-9]{6,20}", row[1])
             and re.fullmatch(r"[a-z0-9._%+-]+@pvpsit\.ac\.in", row[3])
             and rolls[row[1]] == emails[row[3]] == 1]
    return valid, len(rows) - len(valid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    valid, flagged = validate(args.file)
    print(f"Valid rows: {len(valid)}. Rows requiring review: {flagged}.")
    if args.apply and valid:
        import psycopg
        with psycopg.connect(os.environ["ROSTER_DATABASE_URL"], sslmode="verify-full") as db:
            with db.cursor() as cursor:
                cursor.executemany(
                    "insert into libravoice_private.roster "
                    "(academic_year,registration_number,full_name,email) values (%s,%s,%s,%s) "
                    "on conflict (registration_number) do nothing", valid)
                print(f"Inserted {cursor.rowcount} roster records.")
