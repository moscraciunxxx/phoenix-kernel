-- Phoenix kernel schema (CockroachDB 26.x / PostgreSQL-compatible).
-- Workers are cattle. The work is a row. Death is a timestamp.

-- C-SPANN vector indexes (v25.2+). CockroachDB Cloud Basic may reject
-- SET CLUSTER SETTING from SQL; enable feature.vector_index.enabled in the
-- Cloud console if this statement is not permitted.
SET CLUSTER SETTING feature.vector_index.enabled = true;

-- C-SPANN prefix columns are equality / IN only (never ranges).
-- Do NOT vector-index open leases (works.owner_id / works.lease_expires_at).
-- Playbooks and episodes are two separate access paths.

-- Roles (create in console if the SQL user lacks CREATEROLE):
--   worker  — SELECT/INSERT/UPDATE on works, steps, acts, playbooks, episodes, outbox
--   reaper  — SELECT/UPDATE on works (steal expired leases); SELECT on steps, acts
--   auditor — SELECT only on tenants, works, steps, acts, playbooks, episodes, outbox
-- GRANT SELECT, INSERT, UPDATE ON TABLE works, steps, acts, playbooks, episodes, outbox TO worker;
-- GRANT SELECT, UPDATE ON TABLE works TO reaper;
-- GRANT SELECT ON TABLE steps, acts TO reaper;
-- GRANT SELECT ON TABLE tenants, works, steps, acts, playbooks, episodes, outbox TO auditor;

CREATE TABLE IF NOT EXISTS tenants (
    id STRING PRIMARY KEY,
    name STRING NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Work.state: open | running | done | failed | compensating
-- Resurrection reconstructs via AS OF SYSTEM TIME last_commit_ts, then claims at now.
CREATE TABLE IF NOT EXISTS works (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id STRING NOT NULL REFERENCES tenants (id),
    kind STRING NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::JSONB,
    state STRING NOT NULL DEFAULT 'open',
    owner_id STRING NULL,
    epoch INT NOT NULL DEFAULT 0,
    lease_expires_at TIMESTAMPTZ NULL,
    last_commit_ts TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT works_state_chk CHECK (
        state IN ('open', 'running', 'done', 'failed', 'compensating')
    ),
    INDEX (tenant_id, state, lease_expires_at)
);

-- At most one live owner per work item.
-- Concurrent claim unique race loser: SQLSTATE 23505 (unique_violation), never 40001.
-- UNIQUE (works.id) WHERE owner_id IS NOT NULL cannot fire on UPDATE of the same PK.
-- Real unique INSERT race lives in live_owners (work_id PRIMARY KEY).
CREATE UNIQUE INDEX IF NOT EXISTS works_one_live_owner
    ON works (id) WHERE owner_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS live_owners (
    work_id UUID PRIMARY KEY REFERENCES works (id) ON DELETE CASCADE,
    worker_id STRING NOT NULL,
    epoch INT NOT NULL DEFAULT 0,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Steps are idempotent: UNIQUE (work_id, step_no).
-- Successor reads this table AS OF SYSTEM TIME works.last_commit_ts.
CREATE TABLE IF NOT EXISTS steps (
    work_id UUID NOT NULL REFERENCES works (id) ON DELETE CASCADE,
    step_no INT NOT NULL,
    kind STRING NOT NULL,
    input JSONB NOT NULL DEFAULT '{}'::JSONB,
    output JSONB,
    status STRING NOT NULL DEFAULT 'pending',
    CONSTRAINT steps_status_chk CHECK (
        status IN ('pending', 'done', 'skipped')
    ),
    UNIQUE (work_id, step_no)
);

CREATE TABLE IF NOT EXISTS acts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    work_id UUID NOT NULL REFERENCES works (id) ON DELETE CASCADE,
    epoch INT NOT NULL,
    step_no INT NOT NULL,
    worker_id STRING NOT NULL,
    prev_hash STRING NOT NULL,
    hash STRING NOT NULL,
    body JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Playbook retrieval path. Prefix (tenant_id, kind) = equality / IN only.
CREATE TABLE IF NOT EXISTS playbooks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id STRING NOT NULL REFERENCES tenants (id),
    kind STRING NOT NULL,
    title STRING NOT NULL,
    body STRING NOT NULL,
    embedding VECTOR(384) NOT NULL,
    VECTOR INDEX (tenant_id, kind, embedding vector_cosine_ops)
);

-- Episode / death-memory retrieval path. Separate table, separate VECTOR INDEX.
CREATE TABLE IF NOT EXISTS episodes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id STRING NOT NULL REFERENCES tenants (id),
    kind STRING NOT NULL,
    work_id UUID REFERENCES works (id),
    embedding VECTOR(384) NOT NULL,
    died_at TIMESTAMPTZ,
    VECTOR INDEX (tenant_id, kind, embedding vector_cosine_ops)
);

-- Outbox.status: pending | sent | failed
-- UNIQUE (work_id, step_no, epoch) is the idempotency key across steals.
CREATE TABLE IF NOT EXISTS outbox (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    work_id UUID NOT NULL REFERENCES works (id) ON DELETE CASCADE,
    step_no INT NOT NULL,
    epoch INT NOT NULL,
    dest STRING NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::JSONB,
    status STRING NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT outbox_status_chk CHECK (
        status IN ('pending', 'sent', 'failed')
    ),
    UNIQUE (work_id, step_no, epoch)
);
