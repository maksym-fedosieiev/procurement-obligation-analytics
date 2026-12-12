WITH source_check AS (
    SELECT COUNT(*) AS actions, SUM(MAX(0, obligation_cents)) AS gross, SUM(obligation_cents) AS net
    FROM stage_action
),
join_check AS (
    SELECT COUNT(*) AS actions, SUM(MAX(0, obligation_cents)) AS gross, SUM(obligation_cents) AS net
    FROM ledger
)
SELECT s.actions, s.gross, s.net, (SELECT COUNT(*) FROM fact_transaction),
       j.actions, j.gross, j.net
FROM source_check AS s CROSS JOIN join_check AS j;
