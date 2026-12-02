-- Apply after a V3 backup. Adds only user-isolated, expiring preference state.
BEGIN;
CREATE TABLE IF NOT EXISTS search_conversations (
  id varchar(36) PRIMARY KEY,
  user_id integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  intent_state json NOT NULL DEFAULT '{}'::json,
  last_job_ids json NOT NULL DEFAULT '[]'::json,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_search_conversations_user_id ON search_conversations(user_id);
CREATE INDEX IF NOT EXISTS ix_search_conversations_expires_at ON search_conversations(expires_at);
COMMIT;
