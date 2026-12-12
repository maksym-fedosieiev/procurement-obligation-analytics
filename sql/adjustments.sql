WITH award_bridge AS (
    SELECT award_id,
           COUNT(*) AS actions,
           SUM(obligation_cents < 0) AS negative_actions,
           SUM(MAX(obligation_cents, 0)) AS gross_cents,
           SUM(MAX(-obligation_cents, 0)) AS negative_cents,
           SUM(obligation_cents) AS net_cents,
           MAX(MAX(-obligation_cents, 0)) AS largest_negative_cents,
           COUNT(DISTINCT psc) AS psc_count,
           COUNT(DISTINCT NULLIF(recipient_id, 0)) AS recipient_count
    FROM ledger
    GROUP BY award_id
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (ORDER BY negative_cents DESC, award_id) AS adjustment_rank
    FROM award_bridge
    WHERE negative_cents > 0
)
SELECT *
FROM ranked
WHERE adjustment_rank <= :award_shortlist_size
ORDER BY adjustment_rank;
