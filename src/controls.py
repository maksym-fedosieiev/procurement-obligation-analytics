"""Recalculate the raw ledger using Decimal and compare matched Treasury controls."""

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

from .acquire import scope_filters

AMOUNT_FIELDS = ("gross_cents", "negative_cents", "net_cents")
LEDGER_FIELDS = (
    "actions", "awards", "recipients", "positive_actions", "negative_actions", "zero_actions",
    *AMOUNT_FIELDS,
)


def control_cents(value: Decimal) -> int:
    if not value.is_finite() or value * 100 != (value * 100).to_integral_value():
        raise ValueError("Control amount has unsupported precision")
    return int(value * 100)


@dataclass
class Bridge:
    """Decimal control totals and distinct source keys for one eligible slice."""

    counts: Counter = field(default_factory=Counter)
    awards: set[str] = field(default_factory=set)
    recipients: set[str] = field(default_factory=set)
    gross: Decimal = Decimal(0)
    deobligations: Decimal = Decimal(0)
    net: Decimal = Decimal(0)

    def add(self, amount: Decimal, award: str, recipient: str) -> None:
        self.awards.add(award)
        if recipient:
            self.recipients.add(recipient)
        if amount > 0:
            self.gross += amount
            self.counts["positive"] += 1
        elif amount < 0:
            self.deobligations -= amount
            self.counts["negative"] += 1
        else:
            self.counts["zero"] += 1
        self.net += amount

    def measures(self) -> tuple[int, ...]:
        return (
            sum(self.counts.values()), len(self.awards), len(self.recipients),
            self.counts["positive"], self.counts["negative"], self.counts["zero"],
            control_cents(self.gross), control_cents(self.deobligations), control_cents(self.net),
        )


def raw_control(archive: Path, study: dict) -> tuple[dict, dict, dict]:
    """Open the frozen ZIP afresh. Reconstruct scope, signs and keys without the staging parser."""
    by_slice = defaultdict(Bridge)
    positive = defaultdict(Counter)
    parent_values = defaultdict(set)
    seen = set()
    checkpoint = study["checkpoint"]
    begin = date.fromisoformat(study["comparison"]["start"])
    end = date.fromisoformat(study["comparison"]["end"])
    with ZipFile(archive) as package:
        for item in package.infolist():
            if not Path(item.filename).name.startswith("Contracts_PrimeTransactions_") or not item.filename.endswith(".csv"):
                continue
            with package.open(item) as member, io.TextIOWrapper(member, encoding="utf-8-sig", newline="") as stream:
                for action in csv.DictReader(stream):
                    transaction = action["contract_transaction_unique_key"]
                    award = action["contract_award_unique_key"]
                    day = date.fromisoformat(action["action_date"])
                    fy = day.year if day.month < 10 else day.year + 1
                    if (
                        transaction in seen or not transaction or not award or not begin <= day <= end
                        or int(action["action_date_fiscal_year"]) != fy
                        or action["awarding_agency_name"] != study["awarding_agency"]
                        or action["awarding_sub_agency_name"] != study["awarding_subagency"]
                        or action["award_type_code"] not in study["award_type_codes"]
                    ):
                        raise ValueError("Raw control found a duplicate or out-of-contract action")
                    seen.add(transaction)
                    value = Decimal(action["federal_action_obligation"])
                    control_cents(value)
                    recipient = action["recipient_uei"]
                    if re.fullmatch(r"[A-Z0-9]{12}", recipient) is None:
                        recipient = ""
                    code = action["product_or_service_code"]
                    if re.fullmatch(r"[A-Z0-9]{4}", code) is None:
                        code = ""
                    parent = action["recipient_parent_uei"]
                    if recipient:
                        parent_values[recipient].add(parent if re.fullmatch(r"[A-Z0-9]{12}", parent) else "")
                    slices = [
                        ("total", "all"), ("fiscal_year", str(fy)), ("month", day.strftime("%Y-%m")),
                        ("award", award), ("recipient", recipient), ("psc", code),
                    ]
                    if checkpoint["start"] <= day.isoformat() <= checkpoint["end"]:
                        slices.extend([
                            ("checkpoint_date", day.isoformat()), ("checkpoint_year", str(fy)),
                            ("checkpoint_total", "all"),
                        ])
                    for key in slices:
                        by_slice[key].add(value, award, recipient)
                        if key[0] in ("total", "fiscal_year", "psc") and value > 0:
                            positive[key][recipient] += value
    return dict(by_slice), dict(positive), dict(parent_values)


def compare_finance(rows, checked: dict, awards: dict, recipients: dict) -> dict:
    seen = set()
    coverage = Counter()
    for row in rows:
        grain = row["grain"]
        key = row["slice"]
        if grain == "recipient":
            key = recipients[int(key)]
        if grain == "award":
            key = awards[int(key)]
        group = (grain, key)
        if group in seen or group not in checked:
            raise ValueError(f"SQL and Decimal slice inventory differs at grain {grain}")
        actual = tuple(row[field] for field in LEDGER_FIELDS)
        if actual != checked[group].measures() or actual[-1] != actual[-3] - actual[-2]:
            raise ValueError(f"SQL and Decimal ledger differs at grain {grain}")
        seen.add(group)
        coverage[grain] += 1
    if seen != checked.keys():
        raise ValueError("SQL and Decimal slice inventories differ")
    return dict(sorted(coverage.items()))


def publisher_period(time: dict, group: str) -> str:
    year = int(time["fiscal_year"])
    if group == "fiscal_year":
        return str(year)
    position = int(time["month"])
    if not 1 <= position <= 12:
        raise ValueError("Publisher control returned an invalid fiscal month index")
    calendar_month = (position + 8) % 12 + 1
    return f"{year - (calendar_month >= 10):04d}-{calendar_month:02d}"


def money_controls(folder: Path, filename: str, group: str) -> dict[str, int]:
    response = json.loads((folder / filename).read_bytes(), parse_float=Decimal)
    if response["spending_level"] != "transactions" or response["group"] != group:
        raise ValueError(f"{filename}: publisher response uses a different grouping or spending level")
    amounts = {}
    for result in response["results"]:
        key = publisher_period(result["time_period"], group)
        if key in amounts or result["Contract_Obligations"] != result["aggregated_amount"]:
            raise ValueError(f"{filename}: duplicated or non-contract control group")
        amounts[key] = control_cents(Decimal(result["aggregated_amount"]))
    return amounts


def publisher_counts(folder: Path, filename: str) -> int:
    counts = json.loads((folder / filename).read_bytes())["results"]
    contracts = counts.pop("contracts")
    if type(contracts) is not int or contracts <= 0 or any(amount != 0 for amount in counts.values()):
        raise ValueError(f"{filename}: invalid or non-contract publisher count")
    return contracts


def publisher_reconciliation(folder: Path, study: dict, manifest: dict, finance: dict) -> list[dict]:
    full = scope_filters(study, study["comparison"])
    checkpoint = scope_filters(study, study["checkpoint"])
    payloads = {row["file"]: row["request_json"] for row in manifest["records"]}
    outcomes = []
    for grain, period_filter in (("total", full), ("checkpoint_total", checkpoint)):
        is_checkpoint = grain == "checkpoint_total"
        name = "publisher-checkpoint-counts.json" if is_checkpoint else "publisher-counts.json"
        if payloads[name] != {"filters": period_filter}:
            raise ValueError(f"Control filter differs for {grain} counts")
        official = publisher_counts(folder, name)
        local = finance[(grain, "all")]["actions"]
        if official != local:
            raise ValueError(f"Publisher count differs for {grain}: {official} vs {local}")
        outcomes.append({"grain": grain, "slice": "all", "measure": "actions",
                         "sql": local, "publisher": official, "residual": local - official, "source": name})
    for file, time_group, grain, filters in (
        ("publisher-fiscal_year.json", "fiscal_year", "fiscal_year", full),
        ("publisher-month.json", "month", "month", full),
        ("publisher-checkpoint.json", "fiscal_year", "checkpoint_year", checkpoint),
    ):
        if payloads[file] != {"filters": filters, "group": time_group, "spending_level": "transactions"}:
            raise ValueError(f"Publisher request filters differ for {grain}")
        expected = money_controls(folder, file, time_group)
        actual = {key: row["net_cents"] for (level, key), row in finance.items() if level == grain}
        if expected != actual:
            delta = {key: actual[key] - expected[key] for key in actual.keys() & expected.keys()
                     if actual[key] != expected[key]}
            missing = sorted(actual.keys() ^ expected.keys())
            raise ValueError(f"Publisher net differs at {grain}: missing groups {missing}, residual cents {delta}")
        for key, amount in sorted(actual.items()):
            outcomes.append({"grain": grain, "slice": key, "measure": "net_cents",
                             "sql": amount, "publisher": expected[key], "residual": 0, "source": file})
        if grain != "month":
            total = "total" if grain == "fiscal_year" else "checkpoint_total"
            local = finance[(total, "all")]["net_cents"]
            official = sum(expected.values())
            if local != official:
                raise ValueError(f"Aggregate control does not sum for {total}")
            outcomes.append({"grain": total, "slice": "all", "measure": "net_cents",
                             "sql": local, "publisher": official, "residual": local - official, "source": file})
    return outcomes
