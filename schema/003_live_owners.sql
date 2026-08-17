-- Real SQLSTATE 23505 on concurrent claims: INSERT into live_owners, not UPDATE works.
-- Two claimers racing: one INSERT wins; loser unique_violation (never 40001).
-- Kill / complete deletes the row so a successor can INSERT again.

CREATE TABLE IF NOT EXISTS live_owners (
    work_id UUID PRIMARY KEY REFERENCES works (id) ON DELETE CASCADE,
    worker_id STRING NOT NULL,
    epoch INT NOT NULL DEFAULT 0,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
