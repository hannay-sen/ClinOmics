CREATE TABLE quality_issues (nct_id VARCHAR, check_name VARCHAR, detail VARCHAR);

INSERT INTO quality_issues
SELECT nct_id, 'Missing start date', 'No usable start date'
FROM unique_trials
WHERE start_date IS NULL AND study_type IS DISTINCT FROM 'EXPANDED_ACCESS'; -- these have no dates by design

INSERT INTO quality_issues
SELECT nct_id, 'Missing completion date', 'No usable completion date'
FROM unique_trials
WHERE completion_date IS NULL AND study_type IS DISTINCT FROM 'EXPANDED_ACCESS';

-- Same ID twice inside one condition. (Twice across conditions is fine.)
INSERT INTO quality_issues
SELECT nct_id, 'Duplicate ID', 'Returned ' || count(*) || ' times for ' || condition
FROM parsed
WHERE nct_id IS NOT NULL
GROUP BY nct_id, condition HAVING count(*) > 1;

-- Different IDs, same title and sponsor: worth a look, but not removed.
INSERT INTO quality_issues
SELECT nct_id, 'Possible duplicate', 'Same title and sponsor as another trial'
FROM unique_trials
WHERE title IS NOT NULL AND sponsor IS NOT NULL
QUALIFY count(*) OVER (PARTITION BY lower(trim(title)), lower(trim(sponsor))) > 1;

INSERT INTO quality_issues
SELECT nct_id, 'Invalid status', coalesce(status, '(blank)')
FROM unique_trials
WHERE status IS NULL OR status NOT IN (SELECT status FROM valid_statuses);

INSERT INTO quality_issues
SELECT nct_id, 'Completion before start', start_date || ' to ' || completion_date
FROM unique_trials
WHERE completion_date < start_date;

-- The status is a real one, but the dates say it is out of date.
INSERT INTO quality_issues
SELECT nct_id, 'Outdated status', status || ', but completion date was ' || completion_date
FROM unique_trials
WHERE status IN ('RECRUITING', 'NOT_YET_RECRUITING', 'ENROLLING_BY_INVITATION', 'ACTIVE_NOT_RECRUITING')
  AND completion_date < CAST($today AS DATE);
