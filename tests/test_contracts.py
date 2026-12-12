"""Exercise key failures, cent accuracy, fiscal boundaries and dimensional grain."""

from copy import deepcopy
import csv
from datetime import date
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from src.acquire import FIELDS, config, official_url
from src.analyze import sql
from src.controls import compare_finance, money_controls, publisher_period, raw_control
from src.exposure import disposition, measures, parent_sensitivity, verify_ranking
from src.ledger import exact_cents, fiscal_year, model, prepare, verify_snapshot
from src.verify import cube_totals

UEI1, UEI2, PARENT1, PARENT2 = "AAAABBBB0001", "AAAABBBB0002", "AAAA00000001", "AAAA00000002"


def action(number, *, award="AWARD-1", day="2023-09-30", value="0.00", recipient=UEI1, parent=PARENT1):
    fields = [
        f"TX-{number}", award, day, str(fiscal_year(date.fromisoformat(day))), value,
        "Department of Agriculture", "Forest Service", "F003", "Fire suppression", recipient, parent, "D",
    ]
    return dict(zip(FIELDS, fields))


def archive(path, actions, columns=FIELDS):
    content = StringIO()
    writer = csv.DictWriter(content, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(actions)
    with ZipFile(path, "w") as package:
        package.writestr("Contracts_PrimeTransactions_fixture.csv", content.getvalue())
        package.writestr("Contracts_Subawards_fixture.csv", "")
    return path


class SourceContracts(unittest.TestCase):
    def test_official_https_only(self):
        self.assertEqual(official_url("https://files.usaspending.gov/a.zip"), "https://files.usaspending.gov/a.zip")
        for uri in ("http://files.usaspending.gov/a.zip", "https://usaspending.gov.example/a.zip",
                    "https://user@files.usaspending.gov/a.zip"):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                official_url(uri)

    def test_key_scope_and_date_validation(self):
        for changed in (
            {"contract_transaction_unique_key": ""},
            {"contract_award_unique_key": ""},
            {"action_date": "2023-09-31"},
            {"action_date": "2024-10-01"},
            {"action_date_fiscal_year": "2024"},
            {"awarding_sub_agency_name": "Different subagency"},
            {"award_type_code": "IDV_A"},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                prepare({**action(1), **changed}, config())

    def test_fiscal_october_rollover_and_source_month_index(self):
        self.assertEqual(fiscal_year(date(2023, 9, 30)), 2023)
        self.assertEqual(fiscal_year(date(2023, 10, 1)), 2024)
        self.assertEqual(publisher_period({"fiscal_year": "2024", "month": "1"}, "month"), "2023-10")
        self.assertEqual(publisher_period({"fiscal_year": "2024", "month": "12"}, "month"), "2024-09")
        self.assertEqual(publisher_period({"fiscal_year": "2024", "month": "4"}, "month"), "2024-01")

    def test_exact_cents_and_unsupported_scale(self):
        for text, cents in (("0.10", 10), ("-0.01", -1), ("-0.00", 0), ("0.1500", 15), ("10000000.01", 1000000001)):
            with self.subTest(text=text):
                self.assertEqual(exact_cents(text), cents)
        for text in ("", "NaN", "1,200.00", "0.005", "1e-2", "90071992547410"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                exact_cents(text)

    def test_manifest_holds_missing_controls(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)
            study = config()
            from src.acquire import scope_filters
            (source / "manifest.json").write_text(json.dumps({
                "scope": scope_filters(study, study["comparison"]), "columns": list(FIELDS), "records": [],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing"):
                verify_snapshot(source, study)

    def test_publisher_control_requires_matching_basis(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)
            (source / "control.json").write_text(
                json.dumps({"group": "month", "spending_level": "awards", "results": []}), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "grouping or spending level"):
                money_controls(source, "control.json", "month")


class ExactModel(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "actions.zip"
        self.study = config()
        self.actions = [
            action(1, value="12.34"),
            action(2, day="2023-10-01", value="-2.01", parent=PARENT2),
            action(3, day="2023-10-02", value="0.00"),
            action(4, day="2023-10-02", award="AWARD-2", value="10.00", recipient=""),
            action(5, day="2023-10-02", award="AWARD-3", value="-0.08", recipient="INVALID"),
            action(6, day="2023-10-03", award="AWARD-4", value="3.00", recipient=UEI2),
        ]

    def test_repeat_awards_fanout_and_decimal_reconciliation(self):
        source = archive(self.base, self.actions)
        with model(":memory:", source, self.study) as (conn, issues):
            rows = list(conn.execute(sql("finance.sql"), self.study["checkpoint"]))
            awards = dict(conn.execute("SELECT award_id, award_key FROM dim_award"))
            recipients = dict(conn.execute("SELECT recipient_id, recipient_uei FROM dim_recipient"))
            checked, positive, parents = raw_control(source, self.study)
            compared = compare_finance(rows, checked, awards, recipients)
            whole = next(row for row in rows if row["grain"] == "total")
            self.assertEqual((whole["actions"], whole["awards"], whole["recipients"]), (6, 4, 2))
            self.assertEqual((whole["positive_actions"], whole["negative_actions"], whole["zero_actions"]), (3, 2, 1))
            self.assertEqual((whole["gross_cents"], whole["negative_cents"], whole["net_cents"]), (2534, 209, 2325))
            self.assertEqual(compared["award"], 4)
            self.assertEqual((issues["recipient_missing"], issues["recipient_invalid"]), (1, 1))
            self.assertEqual([tuple(r) for r in conn.execute(
                "SELECT fiscal_year, COUNT(*) FROM ledger GROUP BY fiscal_year ORDER BY fiscal_year"
            )], [(2023, 1), (2024, 5)])
            checked_conc, _ = verify_ranking(conn, sql("concentration.sql"), positive, recipients)
            concentration = checked_conc[("total", "all")]
            self.assertEqual(concentration["unidentified_gross_cents"], 1000)
            self.assertEqual(concentration["top1_cents"], 1234)
            self.assertLess(float(concentration["top1_share_floor_pct"]), float(concentration["top1_share_ceiling_pct"]))
            proxy = parent_sensitivity(conn, sql("parent_sensitivity.sql"), positive, parents)
            self.assertEqual(proxy["conflicting_parent_recipients"], 1)
            self.assertEqual(proxy["unresolved_parent_positive_cents"], 1234)
            self.assertEqual(proxy["proxy"]["gross_cents"], 2534)

    def test_duplicate_action_holds_model(self):
        source = archive(self.base, [self.actions[0], self.actions[0]])
        with self.assertRaisesRegex(ValueError, "Duplicate transaction"), model(":memory:", source, self.study):
            pass

    def test_invalid_source_header_holds_model(self):
        source = archive(self.base, self.actions, FIELDS[:-1])
        with self.assertRaisesRegex(ValueError, "Unexpected prime contract CSV header"), model(":memory:", source, self.study):
            pass

    def test_empty_positive_base_and_exact_threshold(self):
        self.assertIsNone(measures([], 0)["top10_share_pct"])
        self.assertIsNone(measures([], 200)["hhi_identified"])
        self.assertEqual(disposition(100, 40, 40, 100, 40), "sourcing_review")
        self.assertEqual(disposition(100, 38, 44, 100, 40), "resolve_identity")
        self.assertEqual(disposition(100, 39, 39, 100, 40), "monitor")


class DashboardNumbers(unittest.TestCase):
    def test_distinct_awards_survive_multi_month_and_direction(self):
        data = {
            "months": [["2023-09", 2023], ["2023-10", 2024]], "categories": [["F003", "Fire"]],
            "recipient_count": 1, "cells": [
                ["2023-09", 1, "F003", 1, 0, 0, 1000, 0, [1], [], []],
                ["2023-10", 1, "F003", 0, 1, 1, 0, 200, [], [1], [1]],
            ],
        }
        rows, _ = cube_totals(data)
        self.assertEqual(rows[("total", "all")]["awards"], 1)
        self.assertEqual(rows[("total", "all")]["actions"], 3)
        self.assertEqual(rows[("total", "all")]["net_cents"], 800)
        bad = deepcopy(data)
        bad["cells"][0][8] = [1, 2]
        with self.assertRaisesRegex(ValueError, "award membership"):
            cube_totals(bad)


if __name__ == "__main__":
    unittest.main()
