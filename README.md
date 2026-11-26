<div align="center">

# Multi-Client Technical SEO Regression & Raw-vs-Rendered Sentinel

**100% Deterministic, $0/Month Nested n8n + Self-Hosted Playwright Technical SEO Drift & Outage Sentinel**

![n8n](https://img.shields.io/badge/n8n_CE-2.49.6-EA4B71?style=for-the-badge&logo=n8n&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16.8-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7.4.2-DC382D?style=for-the-badge&logo=redis&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-1.58.0-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)
![MinIO](https://img.shields.io/badge/MinIO-S3_Reports-C72E49?style=for-the-badge&logo=minio&logoColor=white)
![Gotenberg](https://img.shields.io/badge/Gotenberg-8.17.3_PDF-0F172A?style=for-the-badge&logo=adobeacrobatreader&logoColor=white)
![Mailpit](https://img.shields.io/badge/Mailpit-SMTP_Alerts-0EA5E9?style=for-the-badge&logo=maildotru&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Pinned_Tags-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Cost](https://img.shields.io/badge/Monthly_Cost-$0%2Fmonth-16A34A?style=for-the-badge)

</div>

---

## 1. Real-World Problem & 2025–2026 Evidence

Silent frontend deploys, CDN misconfigurations, and SPA hydration regressions routinely wipe out organic search traffic before teams notice in Google Search Console. Technical SEOs on **r/TechSEO** documented catastrophic real-world de-indexing events:

- **85,000 indexed pages collapsing to 71** from silent technical regressions — [r/TechSEO: Solo dev 100k-page VTuber database went from 85k indexed pages to 71](https://www.reddit.com/r/TechSEO/comments/1xmn3mv/solo_dev_100kpage_vtuber_database_went_from_85k/)
- **24 real-world technical SEO & site bugs** including `Disallow` + `noindex` collisions, canonicals pointing to 301 redirects, and raw HTML disagreeing with JS-rendered DOM — [r/TechSEO: 24 Technical SEO and site bugs as an advent](https://www.reddit.com/r/TechSEO/comments/1xvb9sx/24_technical_seo_and_site_bugs_as_an_advent/)
- **`robots.txt` 5xx / fetch failures** blocking Googlebot from crawling otherwise accessible sites — [r/TechSEO: Google Search Console can't fetch accessible robots.txt](https://www.reddit.com/r/TechSEO/comments/1p68ioj/google_search_console_cant_fetch_accessible/)

### Novelty Gap vs. Existing `n8n.io/workflows` Templates

| Existing Template | Limitation | How This Sentinel Solves It |
| :--- | :--- | :--- |
| **`n8n.io/workflows/#19075`** | Checks a single hardcoded site using raw HTTP only | Multi-client PostgreSQL portfolio (`proj09_seo.client_domains`) with per-host Redis crawl rate limits |
| **`n8n.io/workflows/#20481`** | Tied to WordPress / RankMath + paid Slack alerts | Stack-agnostic dual inspection: **raw HTTP (no auto-redirect)** vs **self-hosted Playwright post-JS hydration** |
| **`n8n.io/workflows/#21695`** | No historical baseline, no JS DOM diff, no HITL approval | Pure-JS **SHA-256 directive hashing**, free **Wayback CDX API** onboarding metadata, **Gotenberg PDF** evidence in **MinIO**, and **HITL Triage** (`/webhook/p09/triage` & n8n Form) |

---

## 2. System Architecture

### 2.1 Four-Workflow Nested Pipeline (`flowchart TD`)

```mermaid
flowchart TD
    SCHED["Schedule Trigger (Every 6h)"] --> CTX["Normalize & Combine Scan Context"]
    WH["POST /webhook/p09/scan"] --> CTX
    CTX --> PG_DOM["Postgres: Fetch Active proj09_seo.client_domains"]
    PG_DOM --> REDIS_RL["Redis: INCR p09:ratelimit:domain (60s TTL)"]
    REDIS_RL -->|"Over Limit"| R429["Respond HTTP 429 + Retry-After: 60"]
    REDIS_RL -->|"Allowed"| SUB1["Sub-WF 1: Crawl & Render Inspector"]

    subgraph S1["Sub-WF 1: Dual Raw vs. Playwright Inspector"]
        ROBOTS["GET /robots.txt & /sitemap.xml (followRedirects: false)"]
        RAW["GET Target URL (Raw HTTP, No Redirect, X-Robots-Tag)"]
        PW["POST playwright:3005/render (Post-JS Hydration DOM)"]
        CANON["Probe Non-Self Canonical Target (Catch 3xx Loops)"]
        ROBOTS --> RAW --> PW --> CANON
    end

    SUB1 --> S1 --> SUB2["Sub-WF 2: Stateful Diff & HITL Triage"]

    subgraph S2["Sub-WF 2: SHA-256 Diff, Wayback CDX & HITL"]
        LOAD_B["Load proj09_seo.url_baselines"]
        WB["First-Time Onboarding: Wayback CDX API (5s Fallback)"]
        HASH["Pure-JS SHA-256 Directive Hash & Anomaly Classifier"]
        PERSIST["Atomic Postgres CTE: Upsert Baselines & Insert Incidents"]
        LOAD_B --> WB --> HASH --> PERSIST
    end

    SUB2 --> S2
    PERSIST -->|"Clean (0 Incidents)"| R200["Respond HTTP 200 Portfolio Report"]
    PERSIST -->|"Incident Opened"| SUB3["Sub-WF 3: Evidence PDF & Error Router"]

    subgraph S3["Sub-WF 3: Gotenberg PDF, MinIO, Mailpit & Error Trigger"]
        CLASS["Separate Transient Timeouts vs. Persistent Outages"]
        BACKOFF["Redis INCR p09:backoff:domain (TTL 300s)"]
        GOT["Gotenberg Chromium: Render SEO Diff PDF"]
        MINIO["MinIO S3: Archive to seo-reports/incidents/..."]
        MERGE["Merge Binary + Email Devs via Mailpit SMTP"]
        SINK["Notify HITL Alert Sink (/webhook/p09)"]
        ERR["Workflow Error Trigger -> Redis + Postgres + Sink"]
        CLASS -->|"Transient"| BACKOFF --> SINK
        CLASS -->|"Persistent"| GOT --> MINIO --> MERGE --> SINK
    end

    SUB3 --> S3 --> R200
    TRIAGE_WH["POST /webhook/p09/triage & Form p09/triage-form"] --> HITL_PG["Update Incident & Rotate Baseline (intentional_change)"]
```

### 2.2 Baseline & Incident Lifecycle (`stateDiagram-v2`)

```mermaid
stateDiagram-v2
    [*] --> Onboarding : First Scan (0 Baselines)
    Onboarding --> BaselineActive : Raw == Rendered & robots.txt 200\n(Wayback CDX + SHA-256 Stored)
    BaselineActive --> BaselineActive : Re-Scan Matches SHA-256 Hash
    BaselineActive --> IncidentOpen : Drift / 5xx / Disallow+Noindex / 301 Loop
    IncidentOpen --> BackoffScheduled : Transient Timeout (Redis Backoff)
    IncidentOpen --> EvidenceDispatched : Gotenberg PDF -> MinIO -> Mailpit SMTP
    EvidenceDispatched --> RollbackTriggered : HITL acknowledge_rollback\n(Golden Baseline Preserved)
    EvidenceDispatched --> BaselineAccepted : HITL intentional_change\n(Rotate SHA-256 Baseline Hash)
    BaselineAccepted --> BaselineAccepted : Re-Scan Matches Accepted Hash (0 Incidents)
    BaselineAccepted --> IncidentOpen : Subsequent Unapproved Directive Change
```

---

## 3. $0/Month Open-Source Bill of Materials

| Component | Pinned Image / API | Role | Monthly Cost |
| :--- | :--- | :--- | :---: |
| **n8n Community Edition** | `docker.n8n.io/n8nio/n8n:2.49.6` | Parent + 3 nested sub-workflows + native Form HITL | `$0` |
| **PostgreSQL** | `postgres:16.8-alpine` | Isolated `proj09_seo` schema (`client_domains`, `url_baselines`, `seo_incidents`) | `$0` |
| **Redis** | `redis:7.4.2-alpine` | Per-host crawl rate limiting (`p09:ratelimit:*`) & transient timeout backoff (`p09:backoff:*`) | `$0` |
| **Playwright Renderer** | `mcr.microsoft.com/playwright:v1.58.0-noble` | Headless Chromium JS-hydration DOM inspection (`POST /render`) | `$0` |
| **Wayback Machine CDX API** | `https://web.archive.org/cdx/search/cdx` | Free public historical snapshot metadata on first-time domain onboarding | `$0` |
| **Gotenberg** | `gotenberg/gotenberg:8.17.3` | Deterministic HTML-to-PDF diff evidence reports | `$0` |
| **MinIO S3** | `coollabsio/minio:RELEASE.2025-10-15T17-29-55Z` | Archival storage of PDF incident reports (`seo-reports` bucket) | `$0` |
| **Mailpit SMTP** | `axllent/mailpit:v1.33.1` | Zero-cost dev alert SMTP delivery + Web UI (`:8025`) with PDF attachment verification | `$0` |
| **Mock SEO Target Sidecar** | `python:3.12.9-slim-bookworm` (`proj09-mock-seo:8109`) | Safe localhost toggleable regression target (zero third-party aggressive crawling) | `$0` |
| **LLM** | *Strictly Omitted* | 100% deterministic SHA-256 & rule-based technical SEO engine | `$0` |

---

## 4. 5-Minute Localhost Quickstart

1. **Ensure the Stage 0 shared infrastructure network (`n8n_shared_infra`) is running** (`shared-n8n`, `shared-postgres`, `shared-redis`, `shared-playwright`, `shared-gotenberg`, `shared-minio`, `shared-mailpit`, `shared-mock-sink`).
2. **Copy `.env.example` to `.env`** and configure any local overrides (never commit `.env`).
3. **Start the isolated Project 09 mock SEO target sidecar (`localhost:8109`):**
   ```bash
   docker compose up -d --build
   curl -s http://localhost:8109/health
   ```
4. **Apply idempotent PostgreSQL schema & seed data (`proj09_seo`):**
   ```bash
   docker exec -i shared-postgres psql -U n8n_admin -d n8n_portfolio < sql/schema.sql
   docker exec -i shared-postgres psql -U n8n_admin -d n8n_portfolio < sql/seed_test_data.sql
   ```
5. **Import & activate all 4 workflows in `workflows/`** in dependency order:
   1. `workflows/03_sub_evidence_and_error_router.json` *(owns Error Trigger)*
   2. `workflows/01_sub_crawl_and_render_inspector.json`
   3. `workflows/02_sub_stateful_diff_hitl_triage.json`
   4. `workflows/00_parent_seo_portfolio_dispatcher.json`
6. **Run the automated end-to-end test suite** (100% Python stdlib, generates `tests/TEST_REPORT.md`):
   ```bash
   python tests/run_tests.py
   ```

---

## 5. Verified End-to-End Test Matrix

Full live verification evidence—including real n8n execution IDs, HTTP status codes, SHA-256 baseline hashes, MinIO `seo-reports` PDF keys, Mailpit attachment byte sizes, and Postgres state transitions—is recorded in **[`tests/TEST_REPORT.md`](tests/TEST_REPORT.md)**.

| Scenario | Mock Site Mode / Action | Expected Outcome |
| :--- | :--- | :--- |
| **`S1`** | `healthy` onboarding scan | Establishes 3 SHA-256 baselines in `proj09_seo.url_baselines` (`raw == rendered`), verifies `robots.txt` 200, valid `sitemap.xml`, Redis rate-limit key with TTL, and Wayback CDX onboarding metadata |
| **`S2`** | `js_hydration_drift` | Playwright executes inline `<script>` mutation (`noindex, nofollow` + `/staging-broken-canonical`) -> flagged `RAW_VS_RENDERED_DRIFT` in `seo_incidents` + HITL alert sent to `mock-sink/p09` |
| **`S3`** | `robots_503` | `robots.txt` HTTP 503 triggers critical `ROBOTS_TXT_5XX` outage alert + Gotenberg PDF archived in MinIO `seo-reports` + emailed to `seo-devs@local.test` via Mailpit with verified PDF attachment |
| **`S4`** | `disallow_noindex_collision` + HITL `acknowledge_rollback` | Flags `DISALLOW_NOINDEX_COLLISION` on `/private-promo`; HITL rollback sets `status=rollback_triggered` while preserving the golden baseline |
| **`S5`** | HITL `intentional_change` + immediate re-scan | Rotates `url_baselines.directive_hash` to accepted SHA-256 hash (`accepted_intentional`), closes incident (`resolved_intentional`), and immediate re-scan passes cleanly (`0` new incidents) |
| **`S6`** | `canonical_301_loop` + malformed triage payload | Detects `/pricing` canonical -> `/old-pricing` (HTTP 301 -> `/pricing`) as `CANONICAL_REDIRECT_LOOP`; rejects malformed `/webhook/p09/triage` with HTTP `400 validation_error` |

---

## 6. Future-Proofing & Security Checklist

- [x] **100% Parameterized SQL (`$1, $2, ...`):** Zero string interpolation in PostgreSQL queries across all 4 workflows; atomic CTEs with `ON CONFLICT DO NOTHING` / `ON CONFLICT (url) DO UPDATE`.
- [x] **Zero Hardcoded Secrets:** All database, Redis, MinIO S3, and SMTP connections bind to encrypted n8n credentials; `.gitignore` excludes `.env`, `.shared.env`, and key files.
- [x] **Pinned Docker Tags Only:** Zero `:latest` tags anywhere in `docker-compose.yml` or `mock-seo/Dockerfile` (`python:3.12.9-slim-bookworm`).
- [x] **Respectful Per-Host Rate Limiting:** Redis sliding-window TTL counter (`p09:ratelimit:<domain_key>`) returns HTTP `429` with `Retry-After: 60` before overloading client origins.
- [x] **Transient vs. Persistent Failure Isolation:** Dedicated workflow-level **Error Trigger** (`Sub-WF 3`) separates transient timeouts (Redis backoff `p09:backoff:*`) from persistent critical regressions requiring Gotenberg PDF evidence and developer email escalation.
- [x] **Zero Third-Party Aggressive Crawling:** All destructive and mutation test modes execute strictly against the local containerized `proj09-mock-seo:8109` sidecar.
