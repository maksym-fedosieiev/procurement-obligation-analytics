-- Include unidentified positive obligations in the full-scope coverage denominator.
WITH positive_by_scope AS (
    SELECT 'total' AS grain, 'all' AS slice, recipient_id, obligation_cents
    FROM ledger WHERE obligation_cents > 0
    UNION ALL
    SELECT 'fiscal_year', CAST(fiscal_year AS TEXT), recipient_id, obligation_cents
    FROM ledger WHERE obligation_cents > 0
    UNION ALL
    SELECT 'psc', psc, recipient_id, obligation_cents FROM ledger WHERE obligation_cents > 0
),
buckets AS (
    SELECT grain, slice, recipient_id, SUM(obligation_cents) AS gross_cents
    FROM positive_by_scope
    GROUP BY grain, slice, recipient_id
),
totals AS (
    SELECT grain, slice, SUM(gross_cents) AS full_gross_cents,
           SUM(CASE WHEN recipient_id = 0 THEN gross_cents ELSE 0 END) AS unidentified_gross_cents
    FROM buckets
    GROUP BY grain, slice
),
ranked AS (
    SELECT grain, slice, recipient_id, gross_cents,
           ROW_NUMBER() OVER recipient_order AS recipient_rank,
           SUM(gross_cents) OVER recipient_order AS cumulative_cents
    FROM buckets
    WHERE recipient_id <> 0
    WINDOW recipient_order AS (
        PARTITION BY grain, slice ORDER BY gross_cents DESC, recipient_id
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    )
)
SELECT t.grain, t.slice, t.full_gross_cents, t.unidentified_gross_cents,
       r.recipient_id, r.gross_cents, r.recipient_rank, r.cumulative_cents
FROM totals AS t
LEFT JOIN ranked AS r ON r.grain = t.grain AND r.slice = t.slice
ORDER BY t.grain, t.slice, r.recipient_rank;
