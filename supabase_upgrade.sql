-- CivicFix Supabase Postgres Upgrade Script
-- Safe to run multiple times (idempotent).
-- Paste into Supabase Dashboard -> SQL Editor -> Run.

CREATE TABLE IF NOT EXISTS citizen (
    id SERIAL PRIMARY KEY,
    phone VARCHAR(15) NOT NULL UNIQUE,
    name VARCHAR(120),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP,
    avg_rating DOUBLE PRECISION,
    rating_count INTEGER NOT NULL DEFAULT 0,
    reports_count INTEGER NOT NULL DEFAULT 0,
    false_reports_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_citizen_phone ON citizen (phone);

CREATE TABLE IF NOT EXISTS otp_code (
    id SERIAL PRIMARY KEY,
    phone VARCHAR(15) NOT NULL,
    code_hash VARCHAR(255) NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    used BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_otp_code_phone ON otp_code (phone);

CREATE TABLE IF NOT EXISTS credibility_event (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incident (id),
    actor_type VARCHAR(20) NOT NULL,
    actor_id INTEGER NOT NULL,
    score DOUBLE PRECISION NOT NULL,
    max_score DOUBLE PRECISION NOT NULL DEFAULT 10.0,
    breakdown_json TEXT,
    summary VARCHAR(255),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_credibility_event_incident_id ON credibility_event (incident_id);
CREATE INDEX IF NOT EXISTS ix_credibility_event_actor_type ON credibility_event (actor_type);
CREATE INDEX IF NOT EXISTS ix_credibility_event_actor_id ON credibility_event (actor_id);

-- New columns on existing tables
ALTER TABLE "user" ADD COLUMN IF NOT EXISTS avg_rating DOUBLE PRECISION;
ALTER TABLE "user" ADD COLUMN IF NOT EXISTS rating_count INTEGER NOT NULL DEFAULT 0;

ALTER TABLE resource ADD COLUMN IF NOT EXISTS avg_rating DOUBLE PRECISION;
ALTER TABLE resource ADD COLUMN IF NOT EXISTS rating_count INTEGER NOT NULL DEFAULT 0;

ALTER TABLE assignment ADD COLUMN IF NOT EXISTS arrived_at TIMESTAMP;
ALTER TABLE assignment ADD COLUMN IF NOT EXISTS team_score DOUBLE PRECISION;

ALTER TABLE incident ADD COLUMN IF NOT EXISTS citizen_id INTEGER REFERENCES citizen (id);
ALTER TABLE incident ADD COLUMN IF NOT EXISTS inspection_dispatched_at TIMESTAMP;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS inspection_team_name VARCHAR(120);
ALTER TABLE incident ADD COLUMN IF NOT EXISTS assigned_at TIMESTAMP;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS arrived_at TIMESTAMP;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS original_estimated_completion TIMESTAMP;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS extension_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS extension_reason TEXT;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS work_updates_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS rejection_type VARCHAR(20);
ALTER TABLE incident ADD COLUMN IF NOT EXISTS handled_by_id INTEGER REFERENCES "user" (id);
ALTER TABLE incident ADD COLUMN IF NOT EXISTS admin_score DOUBLE PRECISION;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS team_score DOUBLE PRECISION;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS citizen_score DOUBLE PRECISION;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS scored_at TIMESTAMP;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS needs_super_admin_review BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE incident ADD COLUMN IF NOT EXISTS priority_escalated_by_support BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS work_rating (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER NOT NULL UNIQUE REFERENCES incident (id),
    citizen_id INTEGER NOT NULL REFERENCES citizen (id),
    was_fixed BOOLEAN NOT NULL,
    stars INTEGER NOT NULL CHECK (stars >= 1 AND stars <= 5),
    comment TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_work_rating_incident_id ON work_rating (incident_id);
CREATE INDEX IF NOT EXISTS ix_work_rating_citizen_id ON work_rating (citizen_id);

CREATE TABLE IF NOT EXISTS ticket_support (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incident (id),
    citizen_id INTEGER NOT NULL REFERENCES citizen (id),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_ticket_support_incident_citizen UNIQUE (incident_id, citizen_id)
);
CREATE INDEX IF NOT EXISTS ix_ticket_support_incident_id ON ticket_support (incident_id);
CREATE INDEX IF NOT EXISTS ix_ticket_support_citizen_id ON ticket_support (citizen_id);
