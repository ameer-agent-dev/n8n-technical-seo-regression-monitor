-- =============================================================================
-- Project 09: Multi-Client Technical SEO Regression & Raw-vs-Rendered Sentinel
-- Isolated PostgreSQL Schema: proj09_seo (Idempotent DDL)
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS proj09_seo;

-- -----------------------------------------------------------------------------
-- 1. client_domains: Multi-client portfolio targets & per-host crawl settings
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proj09_seo.client_domains (
    id                      BIGSERIAL PRIMARY KEY,
    domain_key              VARCHAR(120) NOT NULL UNIQUE,
    client_name             VARCHAR(200) NOT NULL,
    base_url                TEXT NOT NULL,
    host_header             VARCHAR(255) NOT NULL,
    monitored_paths         JSONB NOT NULL DEFAULT '["/"]'::jsonb,
    dev_alert_email         VARCHAR(255) NOT NULL DEFAULT 'seo-devs@local.test',
    crawl_delay_seconds     INTEGER NOT NULL DEFAULT 2,
    max_requests_per_window INTEGER NOT NULL DEFAULT 20,
    active                  BOOLEAN NOT NULL DEFAULT TRUE,
    wayback_last_checked_at TIMESTAMPTZ,
    wayback_metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_proj09_client_domains_active
    ON proj09_seo.client_domains (active, domain_key);

-- -----------------------------------------------------------------------------
-- 2. url_baselines: Golden SHA-256 directive baselines per monitored URL
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proj09_seo.url_baselines (
    id                      BIGSERIAL PRIMARY KEY,
    domain_id               BIGINT NOT NULL REFERENCES proj09_seo.client_domains(id) ON DELETE CASCADE,
    url                     TEXT NOT NULL UNIQUE,
    path                    TEXT NOT NULL,
    directive_hash          VARCHAR(64) NOT NULL,
    raw_http_status         INTEGER NOT NULL DEFAULT 200,
    raw_x_robots_tag        TEXT NOT NULL DEFAULT '',
    raw_meta_robots         TEXT NOT NULL DEFAULT '',
    raw_canonical           TEXT NOT NULL DEFAULT '',
    rendered_http_status    INTEGER NOT NULL DEFAULT 200,
    rendered_meta_robots    TEXT NOT NULL DEFAULT '',
    rendered_canonical      TEXT NOT NULL DEFAULT '',
    robots_txt_status       INTEGER NOT NULL DEFAULT 200,
    robots_disallowed       BOOLEAN NOT NULL DEFAULT FALSE,
    sitemap_valid           BOOLEAN NOT NULL DEFAULT TRUE,
    canonical_target_status INTEGER,
    baseline_status         VARCHAR(40) NOT NULL DEFAULT 'active',
    wayback_snapshot_count  INTEGER NOT NULL DEFAULT 0,
    wayback_first_seen      VARCHAR(32) NOT NULL DEFAULT '',
    wayback_last_seen       VARCHAR(32) NOT NULL DEFAULT '',
    wayback_metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_scanned_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_proj09_url_baselines_domain
    ON proj09_seo.url_baselines (domain_id, path);

-- -----------------------------------------------------------------------------
-- 3. seo_incidents: Regression incidents, PDF evidence keys & HITL triage log
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proj09_seo.seo_incidents (
    id                      BIGSERIAL PRIMARY KEY,
    incident_code           VARCHAR(160) NOT NULL UNIQUE,
    domain_id               BIGINT REFERENCES proj09_seo.client_domains(id) ON DELETE SET NULL,
    url                     TEXT NOT NULL,
    incident_type           VARCHAR(64) NOT NULL,
    severity                VARCHAR(20) NOT NULL DEFAULT 'high',
    status                  VARCHAR(40) NOT NULL DEFAULT 'open',
    baseline_hash           VARCHAR(64) NOT NULL DEFAULT '',
    observed_hash           VARCHAR(64) NOT NULL DEFAULT '',
    diff_summary            TEXT NOT NULL DEFAULT '',
    raw_snapshot            JSONB NOT NULL DEFAULT '{}'::jsonb,
    rendered_snapshot       JSONB NOT NULL DEFAULT '{}'::jsonb,
    observed_snapshot       JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_pdf_minio_key  TEXT NOT NULL DEFAULT '',
    evidence_pdf_size_bytes INTEGER NOT NULL DEFAULT 0,
    dev_email_sent          BOOLEAN NOT NULL DEFAULT FALSE,
    triage_decision         VARCHAR(40) NOT NULL DEFAULT '',
    triaged_by              VARCHAR(120) NOT NULL DEFAULT '',
    triage_notes            TEXT NOT NULL DEFAULT '',
    triaged_at              TIMESTAMPTZ,
    execution_id            VARCHAR(64) NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_proj09_seo_incidents_domain_status
    ON proj09_seo.seo_incidents (domain_id, status, incident_type);

CREATE INDEX IF NOT EXISTS idx_proj09_seo_incidents_created
    ON proj09_seo.seo_incidents (created_at DESC);
