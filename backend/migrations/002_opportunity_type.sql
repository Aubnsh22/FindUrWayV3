-- Back up the isolated V3 database before applying. This migration preserves rows.
BEGIN;
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS opportunity_type varchar(30) NOT NULL DEFAULT 'job';
UPDATE job_listings SET opportunity_type = 'internship'
WHERE lower(title) ~ '(intern(ship)?|trainee|praktik|stage|stagiaire|werkstudent)'
  AND opportunity_type = 'job';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_job_opportunity_type') THEN
    ALTER TABLE job_listings ADD CONSTRAINT ck_job_opportunity_type CHECK (opportunity_type IN ('job', 'internship'));
  END IF;
END $$;
COMMIT;
