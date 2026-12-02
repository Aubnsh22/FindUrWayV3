-- Apply to isolated V3 PostgreSQL after pg_dump. Additive, row-preserving migration.
BEGIN;
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS first_seen_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS last_seen_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS last_verified_at timestamptz;
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS listing_status varchar(30) NOT NULL DEFAULT 'unknown';
ALTER TABLE job_listings ADD COLUMN IF NOT EXISTS missing_polls integer NOT NULL DEFAULT 0;
UPDATE job_listings SET first_seen_at = fetched_at, last_seen_at = fetched_at
WHERE listing_status = 'unknown' AND fetched_at IS NOT NULL AND last_verified_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_job_source_freshness ON job_listings (source, listing_status, last_seen_at);
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_job_listing_status') THEN
    ALTER TABLE job_listings ADD CONSTRAINT ck_job_listing_status
      CHECK (listing_status IN ('unknown', 'active', 'stale', 'expired', 'demo'));
  END IF;
END $$;
COMMIT;
