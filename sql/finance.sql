-- A key can be counted in more than one subgroup. Count distinct keys afresh at each grain.
WITH keyed AS (
    SELECT 'total' AS grain, 'all' AS slice, award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'fiscal_year', CAST(fiscal_year AS TEXT), award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'month', action_month, award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'award', CAST(award_id AS TEXT), award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'recipient', CAST(recipient_id AS TEXT), award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'psc', psc, award_id, recipient_id, obligation_cents FROM ledger
    UNION ALL
    SELECT 'checkpoint_date', action_date, award_id, recipient_id, obligation_cents
    FROM ledger WHERE action_date BETWEEN :start AND :end
    UNION ALL
    SELECT 'checkpoint_year', CAST(fiscal_year AS TEXT), award_id, recipient_id, obligation_cents
    FROM ledger WHERE action_date BETWEEN :start AND :end
    UNION ALL
    SELECT 'checkpoint_total', 'all', award_id, recipient_id, obligation_cents
    FROM ledger WHERE action_date BETWEEN :start AND :end
)
SELECT grain, slice,
       COUNT(*) AS actions,
       COUNT(DISTINCT award_id) AS awards,
       COUNT(DISTINCT NULLIF(recipient_id, 0)) AS recipients,
       SUM(obligation_cents > 0) AS positive_actions,
       SUM(obligation_cents < 0) AS negative_actions,
       SUM(obligation_cents = 0) AS zero_actions,
       SUM(MAX(obligation_cents, 0)) AS gross_cents,
       SUM(MAX(-obligation_cents, 0)) AS negative_cents,
       SUM(obligation_cents) AS net_cents
FROM keyed
GROUP BY grain, slice
ORDER BY grain, slice;
