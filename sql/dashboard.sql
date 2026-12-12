-- Counts and amounts are additive. Distinct awards need sign-specific set membership.
SELECT action_month, recipient_id, psc,
       SUM(obligation_cents > 0) AS positive_actions,
       SUM(obligation_cents < 0) AS negative_actions,
       SUM(obligation_cents = 0) AS zero_actions,
       SUM(MAX(obligation_cents, 0)) AS gross_cents,
       SUM(MAX(-obligation_cents, 0)) AS negative_cents,
       GROUP_CONCAT(DISTINCT award_id) FILTER (WHERE obligation_cents > 0) AS positive_awards,
       GROUP_CONCAT(DISTINCT award_id) FILTER (WHERE obligation_cents < 0) AS negative_awards,
       GROUP_CONCAT(DISTINCT award_id) FILTER (WHERE obligation_cents = 0) AS zero_awards
FROM ledger
GROUP BY action_month, recipient_id, psc
ORDER BY action_month, recipient_id, psc;
