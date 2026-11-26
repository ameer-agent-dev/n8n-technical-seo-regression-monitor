# Project 09 End-to-End Verification Report

- **Project:** `n8n-09-tech-seo-raw-vs-rendered-sentinel`
- **PostgreSQL Schema:** `proj09_seo`
- **Run Timestamp (UTC):** `2026-11-26T16:33:55.909553+00:00`
- **Overall Result:** **PASS (6/6 scenarios passed)**
- **Stack Cost:** `$0/month` (n8n CE `2.49.6`, PostgreSQL `16.8`, Redis `7.4.2`, Playwright `1.58.0`, Wayback CDX API, Gotenberg `8.17.3`, MinIO `seo-reports`, Mailpit SMTP)

---

## 1. Scenario Results Matrix

| ID | Scenario | Status | HTTP / Transport | Real n8n Execution IDs | Verification Evidence |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `S1` | Healthy Site Baseline (Raw == Rendered + Redis Rate Limit + Wayback CDX) | **PASS** | `SCAN=200` | `parent:1699`, `inspector:1700`, `diff:1701` | 3 URLs baselined (pricing SHA-256=cda91f8186279623...), raw==rendered verified, robots.txt=200, sitemap=valid, Redis p09:ratelimit:mock-client-alpha=1 (TTL=54s), Wayback source=wayback_cdx_live (snapshots=3) |
| `S2` | JS-Hydration Drift Caught via Playwright (RAW_VS_RENDERED_DRIFT) | **PASS** | `SCAN=200, SINK=200` | `parent:1702`, `inspector:1703`, `diff:1704`, `router:1705` | incident=INC-RAW_VS_RENDERED_DRIFT-mock-client-alpha-_pricing-1704 on /pricing; raw=[follow, index, http://proj09-mock-seo:8109/pricing] vs rendered=[nofollow, noindex, http://proj09-mock-seo:8109/staging-broken-canonical]; HITL alert verified on mock-sink/p09; PDF=incidents/mock-client-alpha/seo_evidence_INC-RAW_VS_RENDERED_DRIFT-mock-client-alpha-_pricing-1704.pdf (118526B) |
| `S3` | robots.txt 503 Outage -> Critical Alert + Gotenberg PDF (MinIO & Mailpit) | **PASS** | `SCAN=200, ROBOTS=503, MAILPIT=200` | `parent:1706`, `inspector:1707`, `diff:1708`, `router:1709` | incident=INC-ROBOTS_TXT_5XX-mock-client-alpha-_-1708 (severity=critical); MinIO=seo-reports/incidents/mock-client-alpha/seo_evidence_INC-ROBOTS_TXT_5XX-mock-client-alpha-_-1708.pdf (verified, 117199B); Mailpit ID=0pvqDpxRRgbkd4wIABz3WJ, PDF attachment=seo_evidence_INC-ROBOTS_TXT_5XX-mock-client-alpha-_-1708.pdf (117199B) |
| `S4` | Disallow + noindex Collision Flagged + HITL Rollback Triage | **PASS** | `SCAN=200, TRIAGE=200` | `parent:1710`, `diff:1712`, `router:1713`, `triage:1714` | incident=INC-DISALLOW_NOINDEX_COLLISION-mock-client-alpha-_private-promo-1712 on /private-promo flagged DISALLOW_NOINDEX_COLLISION; HITL acknowledge_rollback -> status=rollback_triggered (golden baseline preserved unchanged) |
| `S5` | HITL Intentional Change Updates Baseline -> Immediate Re-Scan Clean | **PASS** | `TRIAGE=200, RESCAN=200` | `triage:1715`, `rescan_parent:1716`, `rescan_diff:1718` | incident=INC-RAW_VS_RENDERED_DRIFT-mock-client-alpha-_pricing-1704 -> resolved_intentional; /pricing baseline hash rotated cda91f818627.. -> 095979a877c2.. (baseline_status=accepted_intentional); immediate re-scan in js_hydration_drift returned status=clean (0 incidents) |
| `S6` | Canonical-to-301 Redirect Loop Caught + Triage HTTP 400 Validation | **PASS** | `SCAN=200, BAD_TRIAGE=400` | `parent:1719`, `inspector:1720`, `diff:1721`, `router:1722` | incident=INC-CANONICAL_REDIRECT_LOOP-mock-client-alpha-_pricing-1721 caught /pricing canonical -> /old-pricing (HTTP 301 -> /pricing); malformed /webhook/p09/triage rejected with HTTP 400 validation_error |

---

## 2. Live PostgreSQL `proj09_seo.url_baselines` Snapshot

| Path | SHA-256 Prefix | Raw Meta Robots | Rendered Meta Robots | Rendered Canonical | robots.txt | Baseline Status |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `/` | `9e0017c24d029dcc...` | `follow, index` | `follow, index` | `http://proj09-mock-seo:8109/` | `200` | `active` |
| `/pricing` | `095979a877c2bba6...` | `follow, index` | `nofollow, noindex` | `http://proj09-mock-seo:8109/staging-broken-canonical` | `200` | `accepted_intentional` |
| `/private-promo` | `0b5e3cab3d5f6a1e...` | `follow, index` | `follow, index` | `http://proj09-mock-seo:8109/private-promo` | `200` | `active` |

---

## 3. Live PostgreSQL `proj09_seo.seo_incidents` Snapshot

| ID | Incident Code | Type | Severity | Status | Triage Decision | MinIO PDF Key | PDF Bytes | Email Sent |
| :---: | :--- | :--- | :---: | :--- | :--- | :--- | :---: | :---: |
| `1` | `INC-RAW_VS_RENDERED_DRIFT-mock-client-alpha-_pricing-1704` | `RAW_VS_RENDERED_DRIFT` | `critical` | `resolved_intentional` | `intentional_change` | `incidents/mock-client-alpha/seo_evidence_INC-RAW_VS_RENDERED_DRIFT-mock-client-alpha-_pricing-1704.pdf` | `118526` | `True` |
| `2` | `INC-ROBOTS_TXT_5XX-mock-client-alpha-_-1708` | `ROBOTS_TXT_5XX` | `critical` | `open` | `—` | `incidents/mock-client-alpha/seo_evidence_INC-ROBOTS_TXT_5XX-mock-client-alpha-_-1708.pdf` | `117199` | `True` |
| `3` | `INC-DISALLOW_NOINDEX_COLLISION-mock-client-alpha-_private-promo-1712` | `DISALLOW_NOINDEX_COLLISION` | `high` | `rollback_triggered` | `acknowledge_rollback` | `incidents/mock-client-alpha/seo_evidence_INC-DISALLOW_NOINDEX_COLLISION-mock-client-alpha-_private-promo-1712.pdf` | `117801` | `True` |
| `4` | `INC-CANONICAL_REDIRECT_LOOP-mock-client-alpha-_pricing-1721` | `CANONICAL_REDIRECT_LOOP` | `high` | `open` | `—` | `incidents/mock-client-alpha/seo_evidence_INC-CANONICAL_REDIRECT_LOOP-mock-client-alpha-_pricing-1721.pdf` | `117052` | `True` |

---

## 4. Captured Live n8n Executions (`n8n_app.execution_entity`)

| Execution ID | Workflow ID | Workflow Name | Status | Mode | Started At |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `1723` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `webhook` | `2026-11-26T16:34:21.647+00:00` |
| `1722` | `MzNfcsn6RCBo5DvD` | Route SEO Incidents and Evidence PDFs | `success` | `integrated` | `2026-11-26T16:34:20.585+00:00` |
| `1721` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:20.407+00:00` |
| `1720` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:34:19.238+00:00` |
| `1719` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:34:19.144+00:00` |
| `1718` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:18.99+00:00` |
| `1717` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:34:17.805+00:00` |
| `1716` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:34:17.628+00:00` |
| `1715` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `webhook` | `2026-11-26T16:34:16.794+00:00` |
| `1714` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `webhook` | `2026-11-26T16:34:16.455+00:00` |
| `1713` | `MzNfcsn6RCBo5DvD` | Route SEO Incidents and Evidence PDFs | `success` | `integrated` | `2026-11-26T16:34:15.686+00:00` |
| `1712` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:15.531+00:00` |
| `1711` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:34:14.337+00:00` |
| `1710` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:34:14.243+00:00` |
| `1709` | `MzNfcsn6RCBo5DvD` | Route SEO Incidents and Evidence PDFs | `success` | `integrated` | `2026-11-26T16:34:11.962+00:00` |
| `1708` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:11.654+00:00` |
| `1707` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:34:10.292+00:00` |
| `1706` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:34:10.167+00:00` |
| `1705` | `MzNfcsn6RCBo5DvD` | Route SEO Incidents and Evidence PDFs | `success` | `integrated` | `2026-11-26T16:34:08.52+00:00` |
| `1704` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:08.327+00:00` |
| `1703` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:34:07.031+00:00` |
| `1702` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:34:06.865+00:00` |
| `1701` | `itBiQ2Gq8ti78T25` | Diff SEO Baselines and Route HITL Triage | `success` | `integrated` | `2026-11-26T16:34:01.885+00:00` |
| `1700` | `r6bRJHfw0SaDueUL` | Inspect Raw HTTP and Playwright Rendered SEO DOM | `success` | `integrated` | `2026-11-26T16:33:59.242+00:00` |
| `1699` | `jmTmimIkR00LLBVq` | Dispatch Multi-Client Technical SEO Sentinel Scans | `success` | `webhook` | `2026-11-26T16:33:58.806+00:00` |
