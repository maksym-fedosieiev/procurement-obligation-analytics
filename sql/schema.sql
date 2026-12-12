CREATE TABLE study_period (
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    CHECK (start <= end)
) STRICT;

CREATE TABLE stage_action (
    transaction_key TEXT PRIMARY KEY,
    award_key TEXT NOT NULL,
    action_date TEXT NOT NULL,
    obligation_cents INTEGER NOT NULL,
    recipient_uei TEXT NOT NULL,
    recipient_quality TEXT NOT NULL,
    parent_uei TEXT NOT NULL,
    parent_quality TEXT NOT NULL,
    psc TEXT NOT NULL,
    psc_description TEXT NOT NULL,
    agency TEXT NOT NULL,
    subagency TEXT NOT NULL
) STRICT;

CREATE TABLE dim_date (
    action_date TEXT PRIMARY KEY,
    action_month TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL,
    fiscal_month INTEGER NOT NULL CHECK (fiscal_month BETWEEN 1 AND 12)
) STRICT;

CREATE TABLE dim_award (
    award_id INTEGER PRIMARY KEY,
    award_key TEXT UNIQUE NOT NULL
) STRICT;

CREATE TABLE dim_recipient (
    recipient_id INTEGER PRIMARY KEY,
    recipient_uei TEXT UNIQUE NOT NULL,
    observed_parent TEXT NOT NULL,
    parent_options INTEGER NOT NULL,
    parent_unresolved_actions INTEGER NOT NULL
) STRICT;

CREATE TABLE dim_psc (
    psc TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    label_variants INTEGER NOT NULL
) STRICT;

CREATE TABLE dim_agency (
    agency_id INTEGER PRIMARY KEY,
    agency TEXT NOT NULL,
    subagency TEXT NOT NULL,
    UNIQUE (agency, subagency)
) STRICT;

CREATE TABLE fact_transaction (
    transaction_key TEXT PRIMARY KEY,
    award_id INTEGER NOT NULL REFERENCES dim_award,
    action_date TEXT NOT NULL REFERENCES dim_date,
    recipient_id INTEGER NOT NULL REFERENCES dim_recipient,
    psc TEXT NOT NULL REFERENCES dim_psc,
    agency_id INTEGER NOT NULL REFERENCES dim_agency,
    obligation_cents INTEGER NOT NULL,
    recipient_quality TEXT NOT NULL,
    parent_quality TEXT NOT NULL
) STRICT;
