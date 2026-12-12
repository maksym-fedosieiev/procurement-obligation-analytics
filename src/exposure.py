"""Summarize the SQL-ranked positive-obligation base and challenge identity assumptions."""

from collections import Counter, defaultdict
from decimal import Decimal

from .controls import control_cents


def percent(numerator: int, denominator: int) -> str | None:
    """Round the dimensionless display ratio only; preserve the underlying cents."""
    if not denominator:
        return None
    return str((Decimal(numerator) * 100 / denominator).quantize(Decimal("0.000001")))


def alias(number: int, prefix: str) -> str:
    return f"{prefix}-{number:05d}" if number else "Unidentified"


def measures(known: list[int], unknown: int) -> dict:
    known_total = sum(known)
    gross = known_total + unknown
    top = known[0] if known else 0
    return {
        "gross_cents": gross,
        "identified_gross_cents": known_total,
        "unidentified_gross_cents": unknown,
        "positive_recipients_identified": len(known),
        "top1_cents": top,
        "top1_share_floor_pct": percent(top, gross),
        "top1_share_ceiling_pct": percent(top + unknown, gross),
        "top5_cents": sum(known[:5]),
        "top5_share_pct": percent(sum(known[:5]), gross),
        "top10_cents": sum(known[:10]),
        "top10_share_pct": percent(sum(known[:10]), gross),
        "hhi_identified": str((Decimal(sum(value**2 for value in known)) * 10_000 / known_total**2)
                              .quantize(Decimal("0.000001"))) if known_total else None,
    }


def verify_ranking(connection, statement: str, python_positive: dict, recipient_map: dict) -> tuple[dict, list]:
    by_group = defaultdict(list)
    for row in connection.execute(statement):
        by_group[(row["grain"], row["slice"])].append(row)
    if by_group.keys() != python_positive.keys():
        raise ValueError("Positive-obligation scope differs between SQL and raw control")
    summaries = {}
    public_ranks = []
    reverse = {key: number for number, key in recipient_map.items()}
    for (grain, key), rows in by_group.items():
        expectation = python_positive[(grain, key)]
        known = sorted(((reverse[uei], control_cents(amount)) for uei, amount in expectation.items() if uei),
                       key=lambda item: (-item[1], item[0]))
        unknown = control_cents(expectation.get("", Decimal(0)))
        full_gross = sum(amount for _, amount in known) + unknown
        run = 0
        seen = []
        for row in rows:
            if row["full_gross_cents"] != full_gross or row["unidentified_gross_cents"] != unknown:
                raise ValueError("Concentration denominator differs from Decimal control")
            if row["recipient_id"] is None:
                continue
            run += row["gross_cents"]
            seen.append((row["recipient_id"], row["gross_cents"]))
            if row["recipient_rank"] != len(seen) or row["cumulative_cents"] != run:
                raise ValueError("SQL recipient ranks or cumulative amounts differ from exact totals")
            if grain in ("total", "fiscal_year") and len(seen) <= 10:
                public_ranks.append({
                    "grain": grain, "slice": key, "rank": row["recipient_rank"],
                    "recipient": alias(row["recipient_id"], "R"),
                    "positive_cents": row["gross_cents"], "gross_scope_cents": full_gross,
                    "share_pct": percent(row["gross_cents"], full_gross),
                    "cumulative_cents": run, "cumulative_share_pct": percent(run, full_gross),
                })
        if seen != known:
            raise ValueError("SQL recipient ranking differs from the Decimal control")
        summaries[(grain, key)] = measures([amount for _, amount in known], unknown)
    return summaries, public_ranks


def disposition(gross: int, lower: int, upper: int, amount_min: int, share_min: int) -> str:
    if not gross or gross < amount_min:
        return "monitor"
    if lower * 100 >= share_min * gross:
        return "sourcing_review"
    if upper * 100 >= share_min * gross:
        return "resolve_identity"
    return "monitor"


def category_reviews(finance: dict, exposure: dict, labels: dict, policy: dict) -> list[dict]:
    rows = []
    for (grain, code), financial in finance.items():
        if grain != "psc":
            continue
        concentration = exposure.get((grain, code), measures([], 0))
        gross = financial["gross_cents"]
        negative = financial["negative_cents"]
        if gross != concentration["gross_cents"]:
            raise ValueError("PSC concentration base differs from the financial bridge")
        lower = concentration["top1_cents"]
        upper = lower + concentration["unidentified_gross_cents"]
        disposition_at = (gross, lower, upper)
        material_negative = negative >= policy["adjustment_min_cents"]
        large_relative = gross == 0 or negative * 100 >= gross * policy["adjustment_to_positive_min_pct"]
        rows.append({
            "psc": code or "Unclassified", "label": labels[code],
            **{name: financial[name] for name in (
                "actions", "awards", "recipients", "positive_actions", "negative_actions", "zero_actions",
                "gross_cents", "negative_cents", "net_cents",
            )},
            "deobligation_to_gross_pct": percent(negative, gross),
            "negative_action_pct": percent(financial["negative_actions"], financial["actions"]),
            **{name: concentration[name] for name in (
                "identified_gross_cents", "unidentified_gross_cents", "top1_cents",
                "top1_share_floor_pct", "top1_share_ceiling_pct", "top5_share_pct", "top10_share_pct",
                "hhi_identified",
            )},
            "base_review": disposition(*disposition_at, policy["positive_min_cents"], policy["top_recipient_min_pct"]),
            "strict_review": disposition(
                *disposition_at, policy["strict_positive_min_cents"], policy["strict_top_recipient_min_pct"]
            ),
            "adjustment_review": material_negative and large_relative,
        })
    return sorted(rows, key=lambda row: (-row["gross_cents"], row["psc"]))


def parent_sensitivity(connection, query: str, positive: dict, parent_values: dict) -> dict:
    """Check a snapshot-wide grouping scenario with its unresolved legal-recipient exposure."""
    expected = Counter()
    conflict = 0
    unresolved = 0
    mapped = 0
    for uei, decimal_amount in positive[("total", "all")].items():
        amount = control_cents(decimal_amount)
        if not uei:
            expected[None] += amount
            continue
        options = parent_values[uei]
        resolved = len(options) == 1 and "" not in options
        if resolved:
            expected[f"P:{next(iter(options))}"] += amount
            mapped += amount
        else:
            expected[f"R:{uei}"] += amount
            unresolved += amount
        if len(options - {""}) > 1:
            conflict += amount
    rows = list(connection.execute(query))
    if (
        {row["parent_scenario"]: row["gross_cents"] for row in rows} != expected
        or sum(row["conflict_cents"] for row in rows) != conflict
        or sum(row["unresolved_cents"] for row in rows) != unresolved
        or sum(row["mapped_cents"] for row in rows) != mapped
    ):
        raise ValueError("Parent-scenario totals differ from the separate raw control")
    known = [row["gross_cents"] for row in rows if row["parent_scenario"] is not None]
    return {
        "proxy": measures(known, expected[None]),
        "conflicting_parent_recipients": sum(len(options - {""}) > 1 for options in parent_values.values()),
        "conflicting_parent_positive_cents": conflict,
        "unresolved_parent_positive_cents": unresolved,
        "proxy_mapped_positive_cents": mapped,
    }
