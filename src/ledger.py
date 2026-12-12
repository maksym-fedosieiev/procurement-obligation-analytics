"""Validate the CSV contract and load a one-action-per-row SQLite model."""

from collections import Counter
from contextlib import closing, contextmanager
import csv
from datetime import date
import io
import json
import logging
from pathlib import Path
import re
import sqlite3
from zipfile import ZipFile

from .acquire import FIELDS, MIB, ROOT, digest, scope_filters

UEI = re.compile(r"[A-Z0-9]{12}")
PSC = re.compile(r"[A-Z0-9]{4}")
MONEY = re.compile(r"([+-]?)([0-9]+)(?:\.([0-9]+))?")
SAFE_TOTAL_CENTS = 2**53 - 1  # The public BI client adds integer cents in JavaScript.


def verify_snapshot(folder: Path, study: dict) -> dict:
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if manifest["scope"] != scope_filters(study, study["comparison"]) or manifest["columns"] != list(FIELDS):
        raise ValueError("Snapshot scope or projected columns differ from the study contract")
    files = {row["file"]: row for row in manifest["records"]}
    required = {
        "contract-actions.zip", "publisher-counts.json", "publisher-checkpoint-counts.json",
        "publisher-fiscal_year.json", "publisher-month.json", "publisher-checkpoint.json",
    }
    if not required <= files.keys() or len(files) != len(manifest["records"]):
        raise ValueError("Snapshot is missing a required acquisition or control record")
    for name, info in files.items():
        if Path(name).name != name or not name:
            raise ValueError("Snapshot manifest must refer to local file names")
        path = folder / name
        if not path.is_file() or path.stat().st_size != info["bytes"] or digest(path) != info["sha256"]:
            raise ValueError(f"Snapshot file failed SHA-256 verification: {name}")
    if manifest["publisher_vintage_start"] != manifest["publisher_vintage_end"]:
        raise ValueError("Publisher vintage changed during acquisition; acquire a consistent snapshot")
    return manifest


def read_rows(archive: Path):
    """Yield only projected CSV records, streaming ZIP members without extraction."""
    with ZipFile(archive) as snapshot:
        # The download also carries a separate subaward companion. Its rows are outside the study.
        members = [item for item in snapshot.infolist()
                   if Path(item.filename).name.startswith("Contracts_PrimeTransactions_")
                   and item.filename.lower().endswith(".csv")]
        if not members or sum(item.file_size for item in members) > 400 * MIB:
            raise ValueError("The export has no eligible CSV members or exceeds the project limit")
        if len({item.filename for item in members}) != len(members):
            raise ValueError("Duplicate CSV member name in the export")
        for member in sorted(members, key=lambda item: item.filename):
            with snapshot.open(member) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as source:
                reader = csv.DictReader(source)
                headers = reader.fieldnames or []
                if len(headers) != len(set(headers)) or not set(FIELDS) <= set(headers):
                    raise ValueError("Unexpected prime contract CSV header")
                for line, row in enumerate(reader, 2):
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError(f"Invalid CSV shape at {member.filename} line {line}")
                    yield member.filename, line, row


def exact_cents(value: str) -> int:
    match = MONEY.fullmatch(value)
    if not match:
        raise ValueError("invalid obligation amount")
    sign, whole, fractional = match.groups()
    decimals = fractional or ""
    if decimals[2:].strip("0"):
        raise ValueError("fractional cent in obligation amount")
    amount = int(whole) * 100 + int(decimals[:2].ljust(2, "0"))
    if amount > SAFE_TOTAL_CENTS:
        raise ValueError("obligation amount exceeds the exact analytics bound")
    return -amount if sign == "-" else amount


def fiscal_year(day: date) -> int:
    return day.year + (day.month >= 10)


def identity(value: str) -> tuple[str, str]:
    if not value.strip():
        return "", "missing"
    if not UEI.fullmatch(value):
        return "", "invalid"
    return value, "identified"


def prepare(row: dict[str, str], study: dict) -> tuple:
    """Return a checked staging tuple; downgrade auxiliary identity, never money."""
    keys = (row[FIELDS[0]], row[FIELDS[1]])
    if any(not value or value != value.strip() for value in keys):
        raise ValueError("blank or malformed transaction/award key")
    action_text = row["action_date"]
    day = date.fromisoformat(action_text)
    period = study["comparison"]
    if action_text != day.isoformat() or not period["start"] <= action_text <= period["end"]:
        raise ValueError("action date outside the inclusive study dates")
    if row["action_date_fiscal_year"] != str(fiscal_year(day)):
        raise ValueError("publisher fiscal year does not match October rollover")
    agency = row["awarding_agency_name"]
    subagency = row["awarding_sub_agency_name"]
    if (agency, subagency) != (study["awarding_agency"], study["awarding_subagency"]):
        raise ValueError("transaction is outside the awarding organization")
    if row["award_type_code"] not in study["award_type_codes"]:
        raise ValueError("transaction has an out-of-scope prime contract type")
    recipient, recipient_quality = identity(row["recipient_uei"])
    parent, parent_quality = identity(row["recipient_parent_uei"])
    code = row["product_or_service_code"]
    valid_psc = code if PSC.fullmatch(code) else ""
    label = " ".join(row["product_or_service_code_description"].split()) if valid_psc else ""
    return (
        *keys, action_text, exact_cents(row["federal_action_obligation"]),
        recipient, recipient_quality, parent, parent_quality, valid_psc, label, agency, subagency,
    )


@contextmanager
def model(db: str, archive: Path, study: dict):
    """Build the staged ledger atomically and assert key and cent preservation."""
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
        connection.execute("INSERT INTO study_period VALUES (:start, :end)", study["comparison"])
        issues = Counter()
        count = 0
        absolute = 0

        def rows():
            nonlocal absolute, count
            for name, line, raw in read_rows(archive):
                try:
                    mapped = prepare(raw, study)
                except ValueError as error:
                    raise ValueError(f"{name}, line {line}: {error}") from error
                count += 1
                absolute += abs(mapped[3])
                if absolute > SAFE_TOTAL_CENTS:
                    raise ValueError("Absolute sum exceeds the exact integer bound")
                issues[f"recipient_{mapped[5]}"] += 1
                issues[f"parent_{mapped[7]}"] += 1
                if not mapped[8]:
                    issues["unclassified_psc"] += 1
                yield mapped

        try:
            connection.executemany(
                "INSERT INTO stage_action VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows()
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("Duplicate transaction key or invalid staging row") from error
        if not count:
            raise ValueError("Contract export contains no transactions")
        # SQLite scripts begin their own unit after committing the staging inserts.
        connection.executescript((ROOT / "sql/model.sql").read_text(encoding="utf-8"))
        stage, stage_gross, stage_net, fact, joined, joined_gross, joined_net = connection.execute(
            (ROOT / "sql/quality.sql").read_text(encoding="utf-8")
        ).fetchone()
        if (stage, stage, stage_gross, stage_net) != (fact, joined, joined_gross, joined_net):
            raise ValueError("Cardinality or exact-money preservation failed at the model join")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Fact contains an unresolved model key")
        logging.info("Modeled %s source actions and retained explicit identifier quality flags", count)
        yield connection, dict(sorted(issues.items()))
