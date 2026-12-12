"""Verify the issued aggregate files offline, with optional exact analytical replay."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

from .acquire import ROOT, digest
from .exposure import alias, measures, percent

REPLAY_FILES = (
    "data/manifest.json",
    "results/adjustment_awards.csv", "results/assurance.json", "results/case.json",
    "results/category_review.csv", "results/dashboard.json", "results/finance.csv",
    "results/recipient_ranks.csv", "results/reconciliation.csv",
)
FIGURES = (
    "figures/financial-overview.png",
    "figures/supplier-concentration.png",
    "figures/adjustments-reconciliation.png",
)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def check_integrity(root: Path) -> None:
    expected = set(REPLAY_FILES + FIGURES)
    manifest = json.loads((root / "results/integrity.json").read_bytes())
    if sorted(row["path"] for row in manifest["files"]) != sorted(expected):
        raise ValueError("Published artifact inventory differs")
    for item in manifest["files"]:
        path = root / item["path"]
        if path.stat().st_size != item["bytes"] or digest(path) != item["sha256"]:
            raise ValueError(f"Issued SHA-256 mismatch for {item['path']}")


def empty_totals() -> dict:
    return {"positive_actions": 0, "negative_actions": 0, "zero_actions": 0,
            "gross_cents": 0, "negative_cents": 0, "awards": set(), "recipients": set()}


def cube_totals(data: dict) -> tuple[dict, dict]:
    """Roll up the published BI cells without summing precomputed distinct counts."""
    groups = defaultdict(empty_totals)
    positive = defaultdict(lambda: defaultdict(int))
    calendar = dict(data["months"])
    categories = dict(data["categories"])
    seen = set()
    for (month, recipient, code, n_pos, n_neg, n_zero, gross, neg, w_pos, w_neg, w_zero) in data["cells"]:
        amounts = (n_pos, n_neg, n_zero, gross, neg)
        if (
            any(type(value) is not int or value < 0 for value in amounts)
            or (month, recipient, code) in seen
            or month not in calendar or code not in categories
            or type(recipient) is not int or not 0 <= recipient <= data["recipient_count"]
            or not n_pos + n_neg + n_zero or bool(n_pos) != bool(gross) or bool(n_neg) != bool(neg)
        ):
            raise ValueError("Unusable or duplicated BI aggregate cell")
        award_set = set()
        for action_count, members in ((n_pos, w_pos), (n_neg, w_neg), (n_zero, w_zero)):
            if (
                len(members) != len(set(members)) or len(members) > action_count
                or bool(action_count) != bool(members) or any(type(key) is not int or key <= 0 for key in members)
            ):
                raise ValueError("BI cell has invalid award membership")
            award_set.update(members)
        seen.add((month, recipient, code))
        for grain, key in (("total", "all"), ("fiscal_year", str(calendar[month])), ("month", month), ("psc", code)):
            row = groups[(grain, key)]
            for name, value in zip(("positive_actions", "negative_actions", "zero_actions", "gross_cents", "negative_cents"), amounts):
                row[name] += value
            row["awards"].update(award_set)
            if recipient:
                row["recipients"].add(recipient)
            if gross:
                positive[(grain, key)][recipient] += gross
    for row in groups.values():
        row["awards"] = len(row["awards"])
        row["recipients"] = len(row["recipients"])
        row["actions"] = sum(row[name] for name in ("positive_actions", "negative_actions", "zero_actions"))
        row["net_cents"] = row["gross_cents"] - row["negative_cents"]
    return groups, positive


def verify_numbers(root: Path) -> dict:
    case = json.loads((root / "results/case.json").read_bytes())
    assurance = json.loads((root / "results/assurance.json").read_bytes())
    dashboard = json.loads((root / "results/dashboard.json").read_bytes())
    if dashboard["version"] != 1:
        raise ValueError("Unsupported dashboard schema")
    groups, positive = cube_totals(dashboard)
    finance = read_csv(root / "results/finance.csv")
    matched = set()
    for row in finance:
        key = (row["grain"], row["slice"])
        if not key[0].startswith("checkpoint"):
            if key not in groups or any(int(row[field]) != value for field, value in groups[key].items()):
                raise ValueError(f"Financial export and dashboard differ at {key}")
            matched.add(key)
        if int(row["gross_cents"]) - int(row["negative_cents"]) != int(row["net_cents"]):
            raise ValueError(f"Signed bridge differs at {key}")
    if matched != {key for key in groups if key[0] != "psc"}:
        raise ValueError("Dashboard and ledger period inventories differ")
    whole = groups[("total", "all")]
    if any(case["total"][field] != value for field, value in whole.items()):
        raise ValueError("Case headline does not match the financial bridge")
    categories = read_csv(root / "results/category_review.csv")
    for row in categories:
        code = "" if row["psc"] == "Unclassified" else row["psc"]
        key = ("psc", code)
        if any(int(row[field]) != value for field, value in groups[key].items()):
            raise ValueError(f"Category controls differ for PSC {code}")
    if len(categories) != len(dashboard["categories"]) or assurance["psc_count_including_unclassified"] != len(categories):
        raise ValueError("PSC inventory differs across aggregate exports")
    for row in case["concentration"]:
        recipient = positive[(row["grain"], row["slice"])]
        known = sorted((value for number, value in recipient.items() if number), reverse=True)
        expected = measures(known, recipient.get(0, 0))
        if any(row[field] != amount for field, amount in expected.items()):
            raise ValueError("Concentration summary does not match the positive aggregate base")
    cumulative = defaultdict(int)
    for row in read_csv(root / "results/recipient_ranks.csv"):
        key = (row["grain"], row["slice"])
        recipient = positive[key]
        gross = groups[key]["gross_cents"]
        ranked = sorted(((number, amount) for number, amount in recipient.items() if number),
                        key=lambda item: (-item[1], item[0]))
        position = int(row["rank"])
        number, amount = ranked[position - 1]
        cumulative[key] += amount
        if (
            row["recipient"] != alias(number, "R") or int(row["positive_cents"]) != amount
            or int(row["gross_scope_cents"]) != gross or row["share_pct"] != percent(amount, gross)
            or int(row["cumulative_cents"]) != cumulative[key]
            or row["cumulative_share_pct"] != percent(cumulative[key], gross)
        ):
            raise ValueError("Recipient rank export differs from the dashboard cells")
    controls = read_csv(root / "results/reconciliation.csv")
    if [{key: str(value) for key, value in row.items()} for row in dashboard["reconciliation"]] != controls:
        raise ValueError("Published dashboard and reconciliation controls differ")
    if assurance["publisher_comparisons"] != len(controls):
        raise ValueError("Control count in the assurance record differs")
    for row in controls:
        if int(row["residual"]) != 0 or int(row["sql"]) != int(row["publisher"]):
            raise ValueError("Issued publisher reconciliation contains a residual")
    return whole


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, help="Compare fresh analysis exports against this issued snapshot")
    args = parser.parse_args()
    try:
        check_integrity(ROOT)
        totals = verify_numbers(ROOT)
        if args.replay:
            for relative in REPLAY_FILES:
                if digest(args.replay / relative) != digest(ROOT / relative):
                    raise ValueError(f"Exact analytical replay differs for {relative}")
            print(f"Exact replay verified across {len(REPLAY_FILES)} analytical and source-manifest files.")
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Verification failed: {error}")
    print(f"Issued artifacts and dashboard totals verified for {totals['actions']:,} actions.")


if __name__ == "__main__":
    main()
