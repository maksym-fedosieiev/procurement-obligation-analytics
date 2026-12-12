WITH negative_totals AS (
    SELECT award_id, SUM(MAX(-obligation_cents, 0)) AS negative_cents
    FROM ledger
    GROUP BY award_id
    HAVING negative_cents > 0
    ORDER BY negative_cents DESC, award_id
    LIMIT :award_shortlist_size
)
SELECT l.action_month, l.recipient_id, l.psc, l.award_id,
       SUM(l.obligation_cents > 0) AS positive_actions,
       SUM(l.obligation_cents < 0) AS negative_actions,
       SUM(l.obligation_cents = 0) AS zero_actions,
       SUM(MAX(l.obligation_cents, 0)) AS gross_cents,
       SUM(MAX(-l.obligation_cents, 0)) AS negative_cents,
       MAX(MAX(-l.obligation_cents, 0)) AS largest_negative_cents
FROM ledger AS l
JOIN negative_totals AS n ON n.award_id = l.award_id
GROUP BY l.action_month, l.recipient_id, l.psc, l.award_id
ORDER BY l.action_month, l.recipient_id, l.psc, l.award_id;
