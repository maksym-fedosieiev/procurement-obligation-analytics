BEGIN;

WITH RECURSIVE calendar(action_date) AS (
    SELECT start FROM study_period
    UNION ALL
    SELECT DATE(action_date, '+1 day') FROM calendar, study_period WHERE action_date < end
),
parts AS (
    SELECT action_date, CAST(STRFTIME('%Y', action_date) AS INTEGER) AS year,
           CAST(STRFTIME('%m', action_date) AS INTEGER) AS month
    FROM calendar
)
INSERT INTO dim_date
SELECT action_date, SUBSTR(action_date, 1, 7), year + (month >= 10),
       (month + 2) % 12 + 1
FROM parts;

INSERT INTO dim_award (award_id, award_key)
SELECT ROW_NUMBER() OVER (ORDER BY award_key), award_key
FROM (SELECT DISTINCT award_key FROM stage_action);

-- A legal recipient is the measured identity. No transaction joins to parent observations.
WITH parents AS (
    SELECT recipient_uei,
           COUNT(DISTINCT NULLIF(parent_uei, '')) AS options,
           SUM(parent_uei = '') AS unresolved_actions,
           MIN(NULLIF(parent_uei, '')) AS example_parent
    FROM stage_action
    WHERE recipient_uei <> ''
    GROUP BY recipient_uei
)
INSERT INTO dim_recipient
SELECT ROW_NUMBER() OVER (ORDER BY recipient_uei), recipient_uei,
       CASE WHEN options = 1 AND unresolved_actions = 0 THEN example_parent ELSE '' END,
       options, unresolved_actions
FROM parents
UNION ALL
SELECT 0, '', '', 0, 0;

WITH labels AS (
    SELECT psc, psc_description, COUNT(*) AS frequency
    FROM stage_action
    GROUP BY psc, psc_description
),
ranked AS (
    SELECT psc, psc_description,
           COUNT(NULLIF(psc_description, '')) OVER (PARTITION BY psc) AS variants,
           ROW_NUMBER() OVER (
               PARTITION BY psc ORDER BY psc_description = '', frequency DESC, psc_description
           ) AS choice
    FROM labels
)
INSERT INTO dim_psc
SELECT psc,
       COALESCE(NULLIF(psc_description, ''), CASE WHEN psc = '' THEN 'Unclassified' ELSE psc END),
       variants
FROM ranked
WHERE choice = 1;

INSERT INTO dim_agency (agency, subagency)
SELECT DISTINCT agency, subagency FROM stage_action ORDER BY agency, subagency;

INSERT INTO fact_transaction
SELECT s.transaction_key, w.award_id, d.action_date, r.recipient_id, s.psc,
       a.agency_id, s.obligation_cents, s.recipient_quality, s.parent_quality
FROM stage_action AS s
JOIN dim_award AS w ON w.award_key = s.award_key
JOIN dim_date AS d ON d.action_date = s.action_date
JOIN dim_recipient AS r ON r.recipient_uei = s.recipient_uei
JOIN dim_psc AS p ON p.psc = s.psc
JOIN dim_agency AS a ON a.agency = s.agency AND a.subagency = s.subagency;

CREATE INDEX fact_month_path ON fact_transaction(action_date, psc, recipient_id);
CREATE INDEX fact_award_path ON fact_transaction(award_id);

CREATE VIEW ledger AS
SELECT f.transaction_key, f.award_id, f.action_date, d.action_month, d.fiscal_year,
       f.recipient_id, f.psc, f.obligation_cents, f.agency_id, f.recipient_quality,
       f.parent_quality
FROM fact_transaction AS f
JOIN dim_date AS d ON d.action_date = f.action_date
JOIN dim_award AS w ON w.award_id = f.award_id
JOIN dim_recipient AS r ON r.recipient_id = f.recipient_id
JOIN dim_psc AS p ON p.psc = f.psc
JOIN dim_agency AS a ON a.agency_id = f.agency_id;

COMMIT;
