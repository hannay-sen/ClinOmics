CREATE TABLE parsed AS
SELECT
    * EXCLUDE (start_raw, completion_raw, updated_raw),
    try_cast(CASE WHEN length(start_raw) = 7 THEN start_raw || '-01' ELSE start_raw END AS DATE) AS start_date,
    CASE WHEN length(completion_raw) = 7
         THEN last_day(try_cast(completion_raw || '-01' AS DATE))
         ELSE try_cast(completion_raw AS DATE) END AS completion_date,
    try_cast(updated_raw AS DATE) AS last_updated
FROM raw_trials;

CREATE TABLE valid_statuses (status VARCHAR PRIMARY KEY);
INSERT INTO valid_statuses VALUES
    ('RECRUITING'), ('NOT_YET_RECRUITING'), ('ENROLLING_BY_INVITATION'),
    ('ACTIVE_NOT_RECRUITING'), ('COMPLETED'), ('SUSPENDED'), ('TERMINATED'),
    ('WITHDRAWN'), ('UNKNOWN'), ('AVAILABLE'), ('NO_LONGER_AVAILABLE'),
    ('TEMPORARILY_NOT_AVAILABLE'), ('APPROVED_FOR_MARKETING'), ('WITHHELD');

-- One row per trial, even if it came back under two conditions.
CREATE TABLE unique_trials AS
SELECT * EXCLUDE (condition)
FROM parsed
WHERE nct_id IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY nct_id ORDER BY last_updated DESC NULLS LAST) = 1;

-- The clean table that reports use: a trial with an invalid status is left out.
CREATE TABLE trials AS
SELECT t.* FROM unique_trials t JOIN valid_statuses USING (status);

-- A trial can study more than one condition, so the link is its own table.
CREATE TABLE trial_conditions AS
SELECT DISTINCT p.nct_id, p.condition FROM parsed p JOIN trials USING (nct_id);
