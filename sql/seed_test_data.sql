-- =============================================================================
-- Project 09: Idempotent Test Seed Data (proj09_seo)
-- Resets test baselines/incidents and seeds the local mock SEO target domain.
-- =============================================================================

TRUNCATE proj09_seo.seo_incidents, proj09_seo.url_baselines RESTART IDENTITY;

INSERT INTO proj09_seo.client_domains (
    domain_key,
    client_name,
    base_url,
    host_header,
    monitored_paths,
    dev_alert_email,
    crawl_delay_seconds,
    max_requests_per_window,
    active,
    wayback_last_checked_at,
    wayback_metadata
)
VALUES (
    'mock-client-alpha',
    'Acme SaaS Portfolio (Local Mock SEO Target)',
    'http://proj09-mock-seo:8109',
    'proj09-mock-seo:8109',
    '["/", "/pricing", "/private-promo"]'::jsonb,
    'seo-devs@local.test',
    1,
    30,
    TRUE,
    NULL,
    '{}'::jsonb
)
ON CONFLICT (domain_key) DO UPDATE SET
    client_name             = EXCLUDED.client_name,
    base_url                = EXCLUDED.base_url,
    host_header             = EXCLUDED.host_header,
    monitored_paths         = EXCLUDED.monitored_paths,
    dev_alert_email         = EXCLUDED.dev_alert_email,
    crawl_delay_seconds     = EXCLUDED.crawl_delay_seconds,
    max_requests_per_window = EXCLUDED.max_requests_per_window,
    active                  = TRUE,
    wayback_last_checked_at = NULL,
    wayback_metadata        = '{}'::jsonb,
    updated_at              = NOW();
