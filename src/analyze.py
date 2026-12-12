"""Publish deterministic financial and BI aggregates after all reconciliation gates pass."""

import argparse
from collections import Counter
import csv
import json
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .acquire import ROOT, config, digest, write_json
from .controls import compare_finance, publisher_reconciliation, raw_control
from .exposure import alias, category_reviews, parent_sensitivity, percent, verify_ranking
from .ledger import model, verify_snapshot


def sql(filename: str) -> str:
    return (ROOT / "sql" / filename).read_text(encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def public_source(manifest: dict) -> dict:
    return {
        "publisher": manifest["publisher"],
        "download_completed_utc": manifest["download_completed_utc"],
        "publisher_last_updated_observed": manifest["publisher_vintage_end"],
        "scope": manifest["scope"],
        "columns": manifest["columns"],
        "raw_included_in_public_package": False,
        "assets": [
            {key: row[key] for key in ("file", "bytes", "sha256", "source_url", "method", "request_json", "completed_utc")
             if not (row["file"] == "contract-actions.zip" and key == "source_url")}
            for row in manifest["records"] if row["file"] == "contract-actions.zip" or row["file"].startswith("publisher-")
        ],
        "transaction_export_request": "https://api.usaspending.gov/api/v2/download/transactions/",
    }


def dashboard_aggregates(connection, study: dict, reconciliation: list, source: dict) -> dict:
    cells = []
    for row in connection.execute(sql("dashboard.sql")):
        row = list(row)
        # SQLite set order is not a portable export contract. Numeric order is.
        row[8:] = [sorted(map(int, item.split(","))) if item else [] for item in row[8:]]
        cells.append(row)
    return {
        "version": 1,
        "scope": study["comparison"],
        "checkpoint": study["checkpoint"],
        "vintage": source["download_completed_utc"][:10],
        "months": [list(row) for row in connection.execute(
            "SELECT DISTINCT action_month, fiscal_year FROM dim_date ORDER BY action_month"
        )],
        "recipient_count": connection.execute("SELECT COUNT(*) - 1 FROM dim_recipient").fetchone()[0],
        "categories": [list(row) for row in connection.execute("SELECT psc, label FROM dim_psc ORDER BY psc")],
        "columns": [
            "month", "recipient", "psc", "positive_actions", "negative_actions", "zero_actions", "gross_cents",
            "negative_cents", "positive_awards", "negative_awards", "zero_awards",
        ],
        "cells": cells,
        "award_columns": [
            "month", "recipient", "psc", "award", "positive_actions", "negative_actions",
            "zero_actions", "gross_cents", "negative_cents", "largest_negative_cents",
        ],
        "award_cells": [
            list(row) for row in connection.execute(sql("dashboard_awards.sql"), study["review"])
        ],
        "reconciliation": reconciliation,
    }


def run(snapshot: Path, out: Path, private_out: Path | None = None) -> dict:
    study = config()
    if out.exists():
        raise ValueError("Output directory already exists. Use a new path so validated results remain intact.")
    if private_out is not None and (private_out.exists() or private_out.resolve().is_relative_to(out.resolve())):
        raise ValueError("Private output must be a new directory outside the public export")
    manifest = verify_snapshot(snapshot, study)
    archive = snapshot / "contract-actions.zip"
    with model(":memory:", archive, study) as (connection, issue_counts):
        finance = {
            (row["grain"], row["slice"]): dict(row)
            for row in connection.execute(sql("finance.sql"), study["checkpoint"])
        }
        awards = dict(connection.execute("SELECT award_id, award_key FROM dim_award"))
        recipients = dict(connection.execute("SELECT recipient_id, recipient_uei FROM dim_recipient"))
        checked, positive, parent_values = raw_control(archive, study)
        coverage = compare_finance(finance.values(), checked, awards, recipients)
        publisher = publisher_reconciliation(snapshot, study, manifest, finance)
        exposure, top_recipients = verify_ranking(connection, sql("concentration.sql"), positive, recipients)
        labels = dict(connection.execute("SELECT psc, label FROM dim_psc"))
        categories = category_reviews(finance, exposure, labels, study["review"])
        parent = parent_sensitivity(connection, sql("parent_sensitivity.sql"), positive, parent_values)
        top_awards = []
        for row in connection.execute(sql("adjustments.sql"), study["review"]):
            data = dict(row)
            award_id = data.pop("award_id")
            control = finance[("award", str(award_id))]
            if any(data[key] != control[key] for key in ("actions", "gross_cents", "negative_cents", "net_cents")):
                raise ValueError("Adjustment shortlist does not tie to the award ledger")
            top_awards.append({"award": alias(award_id, "A"), **data})
        quality = {
            "source_identifier_status_counts": issue_counts,
            "psc_count_including_unclassified": len(labels),
            "psc_with_multiple_nonempty_labels": connection.execute(
                "SELECT COUNT(*) FROM dim_psc WHERE label_variants > 1"
            ).fetchone()[0],
            "awards_with_multiple_actions": sum(row["actions"] > 1 for (grain, _), row in finance.items()
                                                if grain == "award"),
            "awards_with_multiple_recipients": sum(row["recipients"] > 1 for (grain, _), row in finance.items()
                                                   if grain == "award"),
            "distinct_action_keys_verified": finance[("total", "all")]["actions"],
            "decimal_slices_by_grain": coverage,
            "publisher_comparisons": len(publisher),
            "publisher_nonzero_residuals": sum(row["residual"] != 0 for row in publisher),
            "parent_sensitivity": parent,
        }
        source = public_source(manifest)
        cube = dashboard_aggregates(connection, study, publisher, source)
        checkpoint_psc_count = connection.execute(
            "SELECT COUNT(DISTINCT psc) FROM ledger WHERE action_date BETWEEN :start AND :end",
            study["checkpoint"],
        ).fetchone()[0]

    annual = [row for (grain, _), row in finance.items() if grain == "fiscal_year"]
    first, second = annual
    total = finance[("total", "all")]
    checkpoint = finance[("checkpoint_total", "all")]
    review_counts = Counter(row["base_review"] for row in categories)
    review = {
        "revision": "fy2023-fy2024-v1",
        "input_sha256": digest(archive),
        "total": total,
        "fiscal_net_change_cents": second["net_cents"] - first["net_cents"],
        "fiscal_net_change_pct": percent(second["net_cents"] - first["net_cents"], first["net_cents"]),
        "concentration": [
            {"grain": grain, "slice": key, **metrics}
            for (grain, key), metrics in exposure.items() if grain in ("total", "fiscal_year")
        ],
        "checkpoint": {**checkpoint, "psc_count": checkpoint_psc_count},
        "review_counts": dict(sorted(review_counts.items())),
        "strict_sourcing_review_count": sum(row["strict_review"] == "sourcing_review" for row in categories),
        "adjustment_review_count": sum(row["adjustment_review"] for row in categories),
        "evidence": {
            "signed_bridge_and_periods": "finance.csv",
            "supplier_ranks": "recipient_ranks.csv",
            "category_priority_and_sensitivity": "category_review.csv",
            "award_screening": "adjustment_awards.csv",
            "publisher_comparison": "reconciliation.csv",
            "data_quality_and_parent_proxy": "assurance.json",
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="procurement-build-", dir=out.parent) as stage:
        export = Path(stage) / "export"
        (export / "results").mkdir(parents=True)
        (export / "data").mkdir()
        public_finance = [row for (grain, _), row in finance.items() if grain not in ("award", "recipient", "psc")]
        write_csv(export / "results/finance.csv", public_finance)
        write_csv(export / "results/recipient_ranks.csv", top_recipients)
        write_csv(export / "results/category_review.csv", categories)
        write_csv(export / "results/adjustment_awards.csv", top_awards)
        write_csv(export / "results/reconciliation.csv", publisher)
        write_json(export / "results/assurance.json", quality)
        write_json(export / "results/case.json", review)
        # Compact cell arrays keep the offline browser download small without bundling source rows.
        (export / "results/dashboard.json").write_text(
            json.dumps(cube, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
        )
        write_json(export / "data/manifest.json", source)
        export.rename(out)
    if private_out is not None:
        private_out.mkdir(parents=True, exist_ok=False)
        write_csv(private_out / "recipient_lookup.csv", [
            {"recipient": alias(key, "R"), "recipient_uei": value} for key, value in recipients.items() if key
        ])
        write_csv(private_out / "award_lookup.csv", [
            {"award": alias(key, "A"), "contract_award_unique_key": value} for key, value in awards.items()
        ])
    return review


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--private-out", type=Path, help="Optional identity lookup output kept with the private handoff")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        result = run(args.snapshot, args.out, args.private_out)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Release held: {error}")
    print(f"Verified {result['total']['actions']:,} actions. Net cents {result['total']['net_cents']}.")


if __name__ == "__main__":
    main()
