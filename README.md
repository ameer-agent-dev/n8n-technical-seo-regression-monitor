<div align="center">

# n8n Technical SEO Regression Monitor

**Self-hosted n8n + Playwright monitor that compares raw HTML against JS-rendered DOM to catch `robots.txt` outages, accidental `noindex` tags, and canonical drift before rankings drop.**

[![n8n](https://img.shields.io/badge/n8n-2.49.6-EA4B71?style=for-the-badge&logo=n8n&logoColor=white)](https://n8n.io/)
[![Playwright](https://img.shields.io/badge/Playwright-1.58.0-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)](https://playwright.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16.8-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/Redis-7.4.2-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![Self-Hosted](https://img.shields.io/badge/$0%2Fmo-Self--Hosted-16A34A?style=for-the-badge)](docker-compose.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-0F172A?style=for-the-badge)](LICENSE)

</div>

## The Problem It Solves

A single stray `noindex` tag pushed from staging, a CDN returning HTTP 503 on `robots.txt`, or a React hydration script rewriting `<link rel="canonical">` can wipe out organic traffic days before Search Console reports it. Technical SEOs share real post-mortems of these silent regressions in [r/TechSEO: 100k-page site went from 85k indexed pages to 71](https://www.reddit.com/r/TechSEO/comments/1xmn3mv/solo_dev_100kpage_vtuber_database_went_from_85k/) and [r/TechSEO: Google Search Console can't fetch accessible robots.txt](https://www.reddit.com/r/TechSEO/comments/1p68ioj/google_search_console_cant_fetch_accessible/).

This monitor runs dual inspections across your client portfolio: it fetches raw HTTP responses (capturing `X-Robots-Tag`, raw meta robots, and redirect targets) and renders each page through headless Chromium via Playwright to detect client-side JS drift. It hashes SEO directives into PostgreSQL, catches `Disallow + noindex` collisions and canonical-to-301 loops, generates a Gotenberg PDF diff report for developers, and supports 1-click baseline updates for intentional changes.

## How It Works

```mermaid
flowchart TD
    A["6-Hour Schedule or CI Webhook /webhook/p09/scan"] --> B["Load Active Domains and Enforce Redis Crawl Rate Limit"]
    B --> C["Dual Inspect: Raw HTTP Headers/HTML + Playwright JS-Rendered DOM"]
    C --> D["Validate robots.txt, sitemap.xml, and Canonical Target Status"]
    D --> E["Hash Directives (SHA-256) and Diff Against Postgres Baselines"]
    E -->|"No Change"| F["Log Clean Scan"]
    E -->|"Drift, 5xx Outage, Collision, or Redirect Loop"| G["Open Incident and Render Gotenberg PDF Evidence"]
    G --> H["Archive PDF in MinIO and Alert Devs via Email + Webhook"]
    H --> I{"SEO Triage"}
    I -->|"Intentional Change"| J["Rotate Accepted Baseline Hash"]
    I -->|"Rollback Required"| K["Keep Incident Open Until Fix Verifies Clean"]
```

- **Raw vs. JS-rendered diffing:** Catches regressions that curl-only uptime checks miss, such as client-side JavaScript mutating `<meta name="robots">` to `noindex` or pointing canonicals at staging URLs after hydration.
- **High-impact SEO rule checks:** Detects `robots.txt` 5xx outages, `Disallow + noindex` crawl collisions, malformed XML sitemaps, and canonical links pointing to 301-redirecting URLs.
- **Developer-ready PDF evidence:** Generates a side-by-side raw vs. rendered diff report via Gotenberg, archives it in MinIO `seo-reports`, and emails it directly to the engineering owner while filtering transient crawl timeouts via Redis backoff.
- **Zero-noise baseline rotation:** Marking an incident as `intentional_change` via `/webhook/p09/triage` or n8n Form updates the stored SHA-256 baseline so the next scan passes cleanly.

## Zero-Cost Stack ($0/month)

| Component | Tool / Image | Role |
| :--- | :--- | :--- |
| Workflow Engine | `docker.n8n.io/n8nio/n8n:2.49.6` | Schedules scans, computes SHA-256 diffs, and manages triage |
| Headless Browser | `./playwright-service` (`mcr.microsoft.com/playwright:v1.58.0-noble`) | Renders JavaScript pages to capture post-hydration DOM directives |
| State & Rate Limits | `postgres:16.8-alpine` + `redis:7.4.2-alpine` | Stores baselines/incidents and enforces per-host crawl limits |
| Evidence Reports | `gotenberg/gotenberg:8.17.3`, `coollabsio/minio`, `axllent/mailpit` | Renders, archives, and emails PDF diff evidence packets |
| Local Test Sidecars | `./mock-seo` + `./mock-sink` | Simulates hydration drift, 503 outages, collisions, and redirect loops |

## Quickstart (5 Minutes on Localhost)

```bash
git clone https://github.com/ameer-agent-dev/n8n-technical-seo-regression-monitor.git
cd n8n-technical-seo-regression-monitor
cp .env.example .env
docker compose up -d --build
```

Open `http://localhost:5678`, create a Personal API Key (`Settings -> n8n API`), set `N8N_API_KEY` in `.env`, and import all four linked workflows:

```bash
python3 scripts/import_and_link.py
```

Bind your `Postgres`, `Redis`, `MinIO S3`, and `SMTP` credentials in n8n and trigger a scan via `POST http://localhost:5678/webhook/p09/scan`.

## Included Workflows & Client Deployment

| Workflow File | Display Name | Trigger | Purpose |
| :--- | :--- | :--- | :--- |
| [`00_parent_seo_portfolio_dispatcher.json`](workflows/00_parent_seo_portfolio_dispatcher.json) | `[Technical SEO Monitor] 1. Portfolio Scan Dispatcher` | Schedule / `POST /webhook/p09/scan` | Loads client domains, enforces Redis crawl limits, and dispatches scans |
| [`01_sub_crawl_and_render_inspector.json`](workflows/01_sub_crawl_and_render_inspector.json) | `[Technical SEO Monitor] 2. Raw HTTP & Playwright Inspector` | Sub-workflow | Dual-fetches raw HTTP and Playwright DOM plus `robots.txt` and sitemaps |
| [`02_sub_stateful_diff_hitl_triage.json`](workflows/02_sub_stateful_diff_hitl_triage.json) | `[Technical SEO Monitor] 3. Baseline Diff & Triage Gate` | Sub-workflow / Webhook / Form | Diffs SHA-256 hashes, checks Wayback metadata, and handles triage |
| [`03_sub_evidence_and_error_router.json`](workflows/03_sub_evidence_and_error_router.json) | `[Technical SEO Monitor] 4. Evidence PDF & Error Router` | Sub-workflow / Error Trigger | Separates transient timeouts, renders PDF diffs, and emails developers |

To deploy for an SEO agency or in-house growth team on a VPS, insert client domains and monitored paths into `proj09_seo.client_domains`, wire your GitHub Actions deploy hook to `POST /webhook/p09/scan`, and point SMTP/alerts to your engineering channel.

## Testing & License

End-to-end automated tests live in [`tests/run_tests.py`](tests/run_tests.py), with verified results in [`tests/TEST_REPORT.md`](tests/TEST_REPORT.md). Released under the [MIT License](LICENSE).
