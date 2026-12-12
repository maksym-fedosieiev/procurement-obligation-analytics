-- Treat a single consistently observed parent as a scenario, not dated ownership.
WITH mapped AS (
    SELECT l.obligation_cents,
           CASE
               WHEN l.recipient_id = 0 THEN NULL
               WHEN r.observed_parent <> '' THEN 'P:' || r.observed_parent
               ELSE 'R:' || r.recipient_uei
           END AS parent_scenario,
           r.parent_options > 1 AS conflicting_parent,
           l.recipient_id <> 0 AND r.observed_parent = '' AS unresolved_parent,
           l.recipient_id > 0 AND r.observed_parent <> '' AS mapped_parent
    FROM ledger AS l
    JOIN dim_recipient AS r ON r.recipient_id = l.recipient_id
    WHERE l.obligation_cents > 0
)
SELECT parent_scenario, SUM(obligation_cents) AS gross_cents,
       SUM(CASE WHEN conflicting_parent THEN obligation_cents ELSE 0 END) AS conflict_cents,
       SUM(CASE WHEN unresolved_parent THEN obligation_cents ELSE 0 END) AS unresolved_cents,
       SUM(CASE WHEN mapped_parent THEN obligation_cents ELSE 0 END) AS mapped_cents
FROM mapped
GROUP BY parent_scenario
ORDER BY gross_cents DESC, parent_scenario;
