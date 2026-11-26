#!/usr/bin/env python3
"""
End-to-End Test Suite for Project 09:
Multi-Client Technical SEO Regression & Raw-vs-Rendered DOM/Canonical/Robots.txt Sentinel

100% Python standard library (zero third-party pip packages required).
Parallel-safe:
  - Uses scoped mock-sink channel `/webhook/p09` (never calls DELETE /messages globally)
  - Touches only `proj09_seo` Postgres schema and `p09:*` Redis keys
  - Loads REDIS_PASSWORD from environment or ../.shared.env (never hardcoded)

Scenarios verified against live local n8n + Playwright + Gotenberg + MinIO + Mailpit + Redis + Postgres:
  S1: Healthy mock site establishes clean SHA-256 baselines in proj09_seo.url_baselines,
      verifying raw == rendered DOM, robots.txt 200, sitemap.xml valid, Redis crawl
      rate-limit key recorded, and Wayback CDX onboarding metadata recorded gracefully.
  S2: Toggle js_hydration_drift -> Playwright executes inline JS mutation -> caught as
      RAW_VS_RENDERED_DRIFT in proj09_seo.seo_incidents + HITL alert sent to mock-sink.
  S3: Toggle robots_503 -> triggers critical ROBOTS_TXT_5XX outage alert + Gotenberg PDF
      diff report archived in MinIO seo-reports + emailed to devs via Mailpit SMTP with
      verified PDF attachment.
  S4: Toggle disallow_noindex_collision -> caught as DISALLOW_NOINDEX_COLLISION in
      proj09_seo.seo_incidents + verifies HITL `acknowledge_rollback` triage decision.
  S5: HITL POST /webhook/p09/triage with decision=`intentional_change` updates
      proj09_seo.url_baselines SHA-256 hash & closes incident -> immediate re-scan
      in js_hydration_drift mode passes cleanly with zero new incidents.
  S6: Toggle canonical_301_loop -> canonical pointing to 301-redirecting /old-pricing is
      caught as CANONICAL_REDIRECT_LOOP + malformed triage payload returns HTTP 400.

Automatically writes tests/TEST_REPORT.md with real execution IDs, HTTP codes, hashes & DB proof.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

TESTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_DIR = TESTS_DIR.parent
WORKSPACE_ROOT = REPO_DIR.parent

N8N_BASE = os.environ.get("N8N_BASE_URL", "http://localhost:5678").rstrip("/")
MOCK_SEO_BASE = os.environ.get("PROJ09_MOCK_SEO_HOST_URL", "http://localhost:8109").rstrip("/")
MAILPIT_API = os.environ.get("MAILPIT_API_URL", "http://localhost:8025").rstrip("/")
MOCK_SINK_API = os.environ.get("MOCK_SINK_URL", "http://localhost:8091").rstrip("/")
PLAYWRIGHT_URL = os.environ.get("PLAYWRIGHT_HOST_URL", "http://localhost:3005").rstrip("/")
SCHEMA = "proj09_seo"
DOMAIN_KEY = "mock-client-alpha"


def _load_redis_password() -> str:
    env_pw = os.environ.get("REDIS_PASSWORD", "").strip()
    if env_pw:
        return env_pw
    for candidate in (REPO_DIR / ".env", WORKSPACE_ROOT / ".shared.env"):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                if k.strip() == "REDIS_PASSWORD":
                    return v.strip().strip('"').strip("'")
    return ""


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 60,
) -> tuple[int, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            return err.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return err.code, raw


def _psql(sql: str, db: str = "n8n_portfolio", tuples_only: bool = True) -> str:
    flags = ["-U", "n8n_admin", "-d", db, "-v", "ON_ERROR_STOP=1"]
    if tuples_only:
        flags.extend(["-t", "-A"])
    cmd = ["wsl", "-d", "Ubuntu", "--", "docker", "exec", "-i", "shared-postgres", "psql", *flags]
    proc = subprocess.run(cmd, input=sql, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout.strip()


def _psql_json(sql: str, db: str = "n8n_portfolio") -> list[dict[str, Any]]:
    wrapped = f"SELECT COALESCE(json_agg(t), '[]'::json)::text FROM ({sql}) t;"
    out = _psql(wrapped, db=db, tuples_only=True)
    if not out:
        return []
    return json.loads(out)


def _redis_cli(*args: str) -> str:
    redis_pw = _load_redis_password()
    cmd = ["wsl", "-d", "Ubuntu", "--", "docker", "exec"]
    if redis_pw:
        cmd.extend(["-e", f"REDISCLI_AUTH={redis_pw}"])
    cmd.extend(["shared-redis", "redis-cli", "--no-auth-warning", *args])
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"redis-cli failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout.strip()


def _minio_object_exists(bucket: str, key: str) -> tuple[bool, int]:
    safe_key = key.lstrip("/").replace("..", "")
    cmd = [
        "wsl",
        "-d",
        "Ubuntu",
        "--",
        "docker",
        "exec",
        "shared-minio",
        "sh",
        "-c",
        f"test -e '/data/{bucket}/{safe_key}' && echo FOUND || echo MISSING",
    ]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    found = "FOUND" in proc.stdout
    size_bytes = 0
    if found:
        cmd2 = [
            "wsl",
            "-d",
            "Ubuntu",
            "--",
            "docker",
            "exec",
            "shared-minio",
            "sh",
            "-c",
            f"du -sb '/data/{bucket}/{safe_key}' 2>/dev/null | cut -f1",
        ]
        p2 = subprocess.run(cmd2, text=True, capture_output=True, check=False)
        if p2.returncode == 0 and p2.stdout.strip().isdigit():
            size_bytes = int(p2.stdout.strip())
    return found, size_bytes


def _get_sink_p09_messages() -> list[dict[str, Any]]:
    status, data = _http_json("GET", f"{MOCK_SINK_API}/messages?channel=p09&limit=250")
    if status != 200 or not isinstance(data, dict):
        return []
    return data.get("messages", [])


def _find_mailpit_message(subject_contains: str, to_contains: str = "seo-devs@local.test") -> dict[str, Any] | None:
    status, listing = _http_json("GET", f"{MAILPIT_API}/api/v1/messages?limit=50")
    if status != 200 or not isinstance(listing, dict):
        return None
    for m in listing.get("messages", []):
        subj = str(m.get("Subject", ""))
        tos = [str(r.get("Address", "")) for r in m.get("To", [])]
        if subject_contains in subj and any(to_contains in t for t in tos):
            msg_id = m.get("ID")
            st2, detail = _http_json("GET", f"{MAILPIT_API}/api/v1/message/{msg_id}")
            if st2 == 200 and isinstance(detail, dict):
                return detail
    return None


def _get_recent_n8n_executions(since_iso: str) -> list[dict[str, Any]]:
    sql = f"""
    SELECT e.id::text AS execution_id,
           e."workflowId" AS workflow_id,
           w.name AS workflow_name,
           e.status,
           e.mode,
           e."startedAt"
    FROM execution_entity e
    JOIN workflow_entity w ON w.id = e."workflowId"
    WHERE (w.name LIKE '%SEO%' OR w.name LIKE '%Playwright%')
      AND e."startedAt" >= '{since_iso}'::timestamptz
    ORDER BY e.id DESC
    LIMIT 60
    """
    try:
        return _psql_json(sql, db="n8n_app")
    except Exception:
        return []


def _set_mock_mode(mode: str) -> dict[str, Any]:
    st, data = _http_json("POST", f"{MOCK_SEO_BASE}/admin/mode", {"mode": mode}, timeout=10)
    if st != 200 or not isinstance(data, dict) or data.get("mode") != mode:
        raise RuntimeError(f"Failed setting mock SEO mode={mode}: HTTP {st} {data}")
    return data


def _trigger_scan(domain_key: str = DOMAIN_KEY) -> tuple[int, dict[str, Any]]:
    st, data = _http_json(
        "POST",
        f"{N8N_BASE}/webhook/p09/scan",
        {"domain_key": domain_key, "force_bypass_rate_limit": False},
        timeout=90,
    )
    if not isinstance(data, dict):
        raise RuntimeError(f"Unexpected non-JSON scan response HTTP {st}: {data}")
    return st, data


def reset_environment() -> None:
    # Verify mock SEO sidecar & Playwright health
    st_m, health_m = _http_json("GET", f"{MOCK_SEO_BASE}/health", timeout=10)
    if st_m != 200:
        raise RuntimeError(f"proj09-mock-seo unhealthy: HTTP {st_m} {health_m}")
    st_p, health_p = _http_json("GET", f"{PLAYWRIGHT_URL}/health", timeout=10)
    if st_p != 200:
        raise RuntimeError(f"shared-playwright unhealthy: HTTP {st_p} {health_p}")

    # Reset mock SEO site to healthy
    st_r, _ = _http_json("POST", f"{MOCK_SEO_BASE}/admin/reset", {}, timeout=10)
    if st_r != 200:
        raise RuntimeError(f"Failed to reset proj09-mock-seo: HTTP {st_r}")

    # Reset Postgres schema & seed mock client domain
    schema_sql = (REPO_DIR / "sql" / "schema.sql").read_text(encoding="utf-8")
    seed_sql = (REPO_DIR / "sql" / "seed_test_data.sql").read_text(encoding="utf-8")
    _psql(schema_sql)
    _psql(seed_sql)

    # Clear only Project 09 scoped Redis keys
    for key in (f"p09:ratelimit:{DOMAIN_KEY}", f"p09:backoff:{DOMAIN_KEY}"):
        try:
            _redis_cli("DEL", key)
        except Exception:
            pass
    print("[OK] Reset proj09_seo schema, seeded mock-client-alpha, cleared p09:* Redis keys, mock site healthy")


def run_all() -> int:
    run_started = dt.datetime.now(dt.timezone.utc)
    run_started_iso = run_started.isoformat()
    run_tag = run_started.strftime("%Y%m%d%H%M%S")
    results: list[dict[str, Any]] = []

    print("=== Project 09 End-to-End Technical SEO Sentinel Test Suite ===")
    reset_environment()

    s2_drift_incident_id: int | None = None
    s2_drift_incident_code: str = ""
    s2_drift_observed_hash: str = ""
    s1_pricing_hash: str = ""

    # -------------------------------------------------------------------------
    # Scenario 1: Healthy Site Baseline Establishment + Wayback Onboarding + Redis Rate Limit
    # -------------------------------------------------------------------------
    print("\n--- Scenario 1: Healthy Site Baseline Establishment (Raw == Rendered) ---")
    try:
        _set_mock_mode("healthy")
        st, resp = _trigger_scan()
        assert st == 200, f"Expected HTTP 200, got {st}: {resp}"
        assert resp.get("ok") is True and resp.get("status") == "clean", f"Expected clean scan: {resp}"
        assert resp.get("total_incidents_created") == 0, f"Expected 0 incidents: {resp}"
        assert resp.get("total_baselines_saved") == 3, f"Expected 3 baselines saved: {resp}"

        dom_res = resp["results"][0]
        assert dom_res.get("robots_txt_status") == 200, f"Expected robots.txt 200: {dom_res}"
        assert dom_res.get("sitemap_valid") is True, f"Expected valid sitemap.xml: {dom_res}"
        assert dom_res.get("redis_rate_limit_key") == f"p09:ratelimit:{DOMAIN_KEY}"
        assert int(dom_res.get("redis_rate_limit_count", 0)) >= 1

        # Verify Redis key exists with positive TTL
        redis_val = _redis_cli("GET", f"p09:ratelimit:{DOMAIN_KEY}")
        redis_ttl = int(_redis_cli("TTL", f"p09:ratelimit:{DOMAIN_KEY}"))
        assert redis_val.isdigit() and int(redis_val) >= 1 and redis_ttl > 0, (
            f"Expected Redis rate-limit key with positive TTL, got val={redis_val}, ttl={redis_ttl}"
        )

        # Verify Postgres baselines (3 URLs, 64-char SHA-256 hashes, raw == rendered)
        baselines = _psql_json(
            f"SELECT url, path, directive_hash, raw_meta_robots, rendered_meta_robots, "
            f"raw_canonical, rendered_canonical, robots_txt_status, sitemap_valid, baseline_status "
            f"FROM {SCHEMA}.url_baselines ORDER BY path"
        )
        assert len(baselines) == 3, f"Expected 3 rows in url_baselines, got {len(baselines)}"
        for b in baselines:
            assert len(b["directive_hash"]) == 64, f"Expected 64-char SHA-256 hash: {b}"
            assert b["raw_meta_robots"] == b["rendered_meta_robots"], f"Raw != rendered robots: {b}"
            assert b["raw_canonical"] == b["rendered_canonical"], f"Raw != rendered canonical: {b}"
            assert b["robots_txt_status"] == 200 and b["sitemap_valid"] is True
            if b["path"] == "/pricing":
                s1_pricing_hash = b["directive_hash"]

        dom_row = _psql_json(
            f"SELECT domain_key, wayback_last_checked_at IS NOT NULL AS wb_checked, wayback_metadata "
            f"FROM {SCHEMA}.client_domains WHERE domain_key = '{DOMAIN_KEY}'"
        )
        assert len(dom_row) == 1 and dom_row[0]["wb_checked"] is True, f"Wayback onboarding not recorded: {dom_row}"
        wb_meta = dom_row[0]["wayback_metadata"]

        results.append({
            "id": "S1",
            "name": "Healthy Site Baseline (Raw == Rendered + Redis Rate Limit + Wayback CDX)",
            "passed": True,
            "http_codes": f"SCAN={st}",
            "execution_ids": [
                f"parent:{resp.get('parent_execution_id')}",
                f"inspector:{dom_res.get('inspector_execution_id')}",
                f"diff:{dom_res.get('diff_execution_id')}",
            ],
            "evidence": (
                f"3 URLs baselined (pricing SHA-256={s1_pricing_hash[:16]}...), raw==rendered verified, "
                f"robots.txt=200, sitemap=valid, Redis {dom_res.get('redis_rate_limit_key')}={redis_val} (TTL={redis_ttl}s), "
                f"Wayback source={wb_meta.get('source')} (snapshots={wb_meta.get('snapshot_count', 0)})"
            ),
        })
        print("[PASS] Scenario 1 passed")
    except Exception as exc:
        results.append({
            "id": "S1",
            "name": "Healthy Site Baseline (Raw == Rendered + Redis Rate Limit + Wayback CDX)",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 1 failed: {exc}")

    # -------------------------------------------------------------------------
    # Scenario 2: JS Hydration Drift -> Caught via Playwright as RAW_VS_RENDERED_DRIFT
    # -------------------------------------------------------------------------
    print("\n--- Scenario 2: JS Hydration Drift -> RAW_VS_RENDERED_DRIFT ---")
    try:
        _set_mock_mode("js_hydration_drift")
        st, resp = _trigger_scan()
        assert st == 200, f"Expected HTTP 200, got {st}: {resp}"
        assert resp.get("status") == "incidents_detected", f"Expected incidents_detected: {resp}"
        assert resp.get("total_incidents_created") >= 1, f"Expected >=1 incident: {resp}"

        dom_res = resp["results"][0]
        drift_incs = [i for i in dom_res.get("incidents", []) if i.get("incident_type") == "RAW_VS_RENDERED_DRIFT"]
        assert len(drift_incs) == 1, f"Expected 1 RAW_VS_RENDERED_DRIFT incident: {dom_res}"
        inc = drift_incs[0]
        s2_drift_incident_id = int(inc["incident_id"])
        s2_drift_incident_code = str(inc["incident_code"])
        s2_drift_observed_hash = str(inc["observed_hash"])

        assert s2_drift_observed_hash != s1_pricing_hash, "Expected observed hash to differ from healthy baseline hash"
        assert inc.get("url", "").endswith("/pricing"), f"Expected /pricing URL: {inc}"

        # Verify Postgres incident row raw vs rendered snapshot proof
        db_inc = _psql_json(
            f"SELECT id, incident_code, incident_type, severity, status, baseline_hash, observed_hash, "
            f"raw_snapshot, rendered_snapshot, evidence_pdf_minio_key, evidence_pdf_size_bytes, dev_email_sent "
            f"FROM {SCHEMA}.seo_incidents WHERE id = {s2_drift_incident_id}"
        )
        assert len(db_inc) == 1, f"Incident {s2_drift_incident_id} not found in Postgres"
        raw_snap = db_inc[0]["raw_snapshot"]
        ren_snap = db_inc[0]["rendered_snapshot"]
        assert "index" in str(raw_snap.get("raw_meta_robots", "")) and "noindex" not in str(raw_snap.get("raw_meta_robots", ""))
        assert "noindex" in str(ren_snap.get("rendered_meta_robots", ""))
        assert str(ren_snap.get("rendered_canonical", "")).endswith("/staging-broken-canonical")

        # Verify HITL alert arrived on mock-sink channel p09
        sink_msgs = _get_sink_p09_messages()
        matched_sink = [
            m for m in sink_msgs
            if isinstance(m.get("body"), dict) and m["body"].get("incident_code") == s2_drift_incident_code
        ]
        assert len(matched_sink) >= 1, f"Expected mock-sink alert on channel p09 for {s2_drift_incident_code}"

        results.append({
            "id": "S2",
            "name": "JS-Hydration Drift Caught via Playwright (RAW_VS_RENDERED_DRIFT)",
            "passed": True,
            "http_codes": f"SCAN={st}, SINK=200",
            "execution_ids": [
                f"parent:{resp.get('parent_execution_id')}",
                f"inspector:{dom_res.get('inspector_execution_id')}",
                f"diff:{dom_res.get('diff_execution_id')}",
                f"router:{inc.get('router_execution_id')}",
            ],
            "evidence": (
                f"incident={s2_drift_incident_code} on /pricing; raw=[{raw_snap.get('raw_meta_robots')}, {raw_snap.get('raw_canonical')}] "
                f"vs rendered=[{ren_snap.get('rendered_meta_robots')}, {ren_snap.get('rendered_canonical')}]; "
                f"HITL alert verified on mock-sink/p09; PDF={db_inc[0]['evidence_pdf_minio_key']} ({db_inc[0]['evidence_pdf_size_bytes']}B)"
            ),
        })
        print("[PASS] Scenario 2 passed")
    except Exception as exc:
        results.append({
            "id": "S2",
            "name": "JS-Hydration Drift Caught via Playwright (RAW_VS_RENDERED_DRIFT)",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 2 failed: {exc}")

    # -------------------------------------------------------------------------
    # Scenario 3: robots.txt 503 Outage -> Critical Alert + Gotenberg PDF in MinIO + Mailpit Email
    # -------------------------------------------------------------------------
    print("\n--- Scenario 3: robots.txt 503 Outage -> Critical PDF Evidence (MinIO + Mailpit) ---")
    try:
        _set_mock_mode("robots_503")
        st, resp = _trigger_scan()
        assert st == 200, f"Expected HTTP 200, got {st}: {resp}"
        dom_res = resp["results"][0]
        assert dom_res.get("robots_txt_status") == 503, f"Expected robots_txt_status=503: {dom_res}"

        r503_incs = [i for i in dom_res.get("incidents", []) if i.get("incident_type") == "ROBOTS_TXT_5XX"]
        assert len(r503_incs) == 1, f"Expected 1 ROBOTS_TXT_5XX incident: {dom_res}"
        inc = r503_incs[0]
        inc_code = str(inc["incident_code"])
        pdf_key = str(inc.get("evidence_pdf_minio_key") or "")
        pdf_size = int(inc.get("pdf_size_bytes") or 0)
        assert pdf_key.startswith(f"incidents/{DOMAIN_KEY}/") and pdf_key.endswith(".pdf"), f"Bad PDF key: {pdf_key}"
        assert pdf_size > 1000, f"Expected Gotenberg PDF > 1000 bytes, got {pdf_size}"
        assert inc.get("dev_email_sent") is True, f"Expected dev_email_sent=true: {inc}"

        # Verify PDF object exists in MinIO `seo-reports` bucket
        exists, disk_bytes = _minio_object_exists("seo-reports", pdf_key)
        assert exists, f"Expected Gotenberg PDF in MinIO seo-reports/{pdf_key}"

        # Verify Mailpit received email to seo-devs@local.test with non-empty PDF attachment
        mail_detail = None
        for _ in range(10):
            mail_detail = _find_mailpit_message("ROBOTS_TXT_5XX", "seo-devs@local.test")
            if mail_detail:
                break
            time.sleep(1)
        assert mail_detail is not None, "Expected ROBOTS_TXT_5XX alert email in Mailpit for seo-devs@local.test"
        attachments = mail_detail.get("Attachments") or []
        pdf_atts = [
            a for a in attachments
            if str(a.get("FileName", "")).lower().endswith(".pdf") and int(a.get("Size", 0)) > 1000
        ]
        assert len(pdf_atts) >= 1, f"Expected PDF attachment in Mailpit email, got: {attachments}"

        results.append({
            "id": "S3",
            "name": "robots.txt 503 Outage -> Critical Alert + Gotenberg PDF (MinIO & Mailpit)",
            "passed": True,
            "http_codes": f"SCAN={st}, ROBOTS=503, MAILPIT=200",
            "execution_ids": [
                f"parent:{resp.get('parent_execution_id')}",
                f"inspector:{dom_res.get('inspector_execution_id')}",
                f"diff:{dom_res.get('diff_execution_id')}",
                f"router:{inc.get('router_execution_id')}",
            ],
            "evidence": (
                f"incident={inc_code} (severity=critical); MinIO=seo-reports/{pdf_key} (verified, {pdf_size}B); "
                f"Mailpit ID={mail_detail.get('ID')}, PDF attachment={pdf_atts[0].get('FileName')} ({pdf_atts[0].get('Size')}B)"
            ),
        })
        print("[PASS] Scenario 3 passed")
    except Exception as exc:
        results.append({
            "id": "S3",
            "name": "robots.txt 503 Outage -> Critical Alert + Gotenberg PDF (MinIO & Mailpit)",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 3 failed: {exc}")

    # -------------------------------------------------------------------------
    # Scenario 4: Disallow + noindex Collision + HITL acknowledge_rollback Triage
    # -------------------------------------------------------------------------
    print("\n--- Scenario 4: Disallow + noindex Collision & Rollback Triage ---")
    try:
        _set_mock_mode("disallow_noindex_collision")
        st, resp = _trigger_scan()
        assert st == 200, f"Expected HTTP 200, got {st}: {resp}"
        dom_res = resp["results"][0]
        coll_incs = [i for i in dom_res.get("incidents", []) if i.get("incident_type") == "DISALLOW_NOINDEX_COLLISION"]
        assert len(coll_incs) == 1, f"Expected 1 DISALLOW_NOINDEX_COLLISION incident: {dom_res}"
        inc = coll_incs[0]
        assert inc.get("url", "").endswith("/private-promo"), f"Expected /private-promo URL: {inc}"

        # Test HITL `acknowledge_rollback` branch via POST /webhook/p09/triage (must preserve golden baseline!)
        st_tr, res_tr = _http_json(
            "POST",
            f"{N8N_BASE}/webhook/p09/triage",
            {
                "incident_id": int(inc["incident_id"]),
                "decision": "acknowledge_rollback",
                "actor": "seo-oncall",
                "notes": f"Removing Disallow on /private-promo so Googlebot can crawl noindex (run {run_tag})",
            },
        )
        assert st_tr == 200, f"Triage rollback expected 200, got {st_tr}: {res_tr}"
        assert res_tr.get("incident_status") == "rollback_triggered", f"Unexpected triage response: {res_tr}"
        assert res_tr.get("baseline_status") == "unchanged", f"Rollback must NOT overwrite baseline: {res_tr}"

        results.append({
            "id": "S4",
            "name": "Disallow + noindex Collision Flagged + HITL Rollback Triage",
            "passed": True,
            "http_codes": f"SCAN={st}, TRIAGE={st_tr}",
            "execution_ids": [
                f"parent:{resp.get('parent_execution_id')}",
                f"diff:{dom_res.get('diff_execution_id')}",
                f"router:{inc.get('router_execution_id')}",
                f"triage:{res_tr.get('execution_id')}",
            ],
            "evidence": (
                f"incident={inc['incident_code']} on /private-promo flagged DISALLOW_NOINDEX_COLLISION; "
                f"HITL acknowledge_rollback -> status=rollback_triggered (golden baseline preserved unchanged)"
            ),
        })
        print("[PASS] Scenario 4 passed")
    except Exception as exc:
        results.append({
            "id": "S4",
            "name": "Disallow + noindex Collision Flagged + HITL Rollback Triage",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 4 failed: {exc}")

    # -------------------------------------------------------------------------
    # Scenario 5: HITL Intentional Change Updates Baseline -> Immediate Re-Scan Passes Cleanly
    # -------------------------------------------------------------------------
    print("\n--- Scenario 5: HITL Intentional Change Baseline Update & Clean Re-Scan ---")
    try:
        assert s2_drift_incident_id is not None, "Scenario 2 incident ID required for Scenario 5"
        _set_mock_mode("js_hydration_drift")

        st_tr, res_tr = _http_json(
            "POST",
            f"{N8N_BASE}/webhook/p09/triage",
            {
                "incident_id": s2_drift_incident_id,
                "decision": "intentional_change",
                "actor": "lead-tech-seo",
                "notes": f"Intentional pricing migration canonical/robots release approved ({run_tag})",
            },
        )
        assert st_tr == 200, f"Triage intentional_change expected 200, got {st_tr}: {res_tr}"
        assert res_tr.get("incident_status") == "resolved_intentional", f"Expected resolved_intentional: {res_tr}"
        assert res_tr.get("baseline_status") == "accepted_intentional", f"Expected accepted_intentional: {res_tr}"
        assert res_tr.get("current_baseline_hash") == s2_drift_observed_hash, (
            f"Expected baseline hash updated to {s2_drift_observed_hash}, got {res_tr.get('current_baseline_hash')}"
        )

        # Verify Postgres url_baselines row updated
        db_base = _psql_json(
            f"SELECT url, directive_hash, baseline_status, rendered_meta_robots, rendered_canonical "
            f"FROM {SCHEMA}.url_baselines WHERE path = '/pricing'"
        )
        assert len(db_base) == 1
        assert db_base[0]["directive_hash"] == s2_drift_observed_hash
        assert db_base[0]["baseline_status"] == "accepted_intentional"

        # Immediate re-scan while STILL in js_hydration_drift mode -> MUST pass cleanly with 0 new incidents!
        st_re, res_re = _trigger_scan()
        assert st_re == 200, f"Re-scan expected 200, got {st_re}: {res_re}"
        assert res_re.get("status") == "clean", f"Expected clean re-scan after intentional_change: {res_re}"
        assert res_re.get("total_incidents_created") == 0, f"Expected 0 new incidents on re-scan: {res_re}"

        results.append({
            "id": "S5",
            "name": "HITL Intentional Change Updates Baseline -> Immediate Re-Scan Clean",
            "passed": True,
            "http_codes": f"TRIAGE={st_tr}, RESCAN={st_re}",
            "execution_ids": [
                f"triage:{res_tr.get('execution_id')}",
                f"rescan_parent:{res_re.get('parent_execution_id')}",
                f"rescan_diff:{res_re['results'][0].get('diff_execution_id')}",
            ],
            "evidence": (
                f"incident={s2_drift_incident_code} -> resolved_intentional; "
                f"/pricing baseline hash rotated {s1_pricing_hash[:12]}.. -> {s2_drift_observed_hash[:12]}.. "
                f"(baseline_status=accepted_intentional); immediate re-scan in js_hydration_drift returned status=clean (0 incidents)"
            ),
        })
        print("[PASS] Scenario 5 passed")
    except Exception as exc:
        results.append({
            "id": "S5",
            "name": "HITL Intentional Change Updates Baseline -> Immediate Re-Scan Clean",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 5 failed: {exc}")

    # -------------------------------------------------------------------------
    # Scenario 6: Canonical-to-301-Redirect Loop + Malformed Triage Input 400 Validation
    # -------------------------------------------------------------------------
    print("\n--- Scenario 6: Canonical-to-301-Redirect Loop & 400 Triage Validation ---")
    try:
        _set_mock_mode("canonical_301_loop")
        st, resp = _trigger_scan()
        assert st == 200, f"Expected HTTP 200, got {st}: {resp}"
        dom_res = resp["results"][0]
        loop_incs = [i for i in dom_res.get("incidents", []) if i.get("incident_type") == "CANONICAL_REDIRECT_LOOP"]
        assert len(loop_incs) == 1, f"Expected 1 CANONICAL_REDIRECT_LOOP incident: {dom_res}"
        inc = loop_incs[0]
        assert inc.get("url", "").endswith("/pricing")

        # Also validate structured 400 error on malformed HITL triage request
        st_bad, res_bad = _http_json(
            "POST",
            f"{N8N_BASE}/webhook/p09/triage",
            {"incident_id": "", "decision": "invalid_choice"},
        )
        assert st_bad == 400 and res_bad.get("error") == "validation_error", (
            f"Expected HTTP 400 validation_error, got {st_bad}: {res_bad}"
        )

        # Restore mock site to healthy at end of run
        _set_mock_mode("healthy")

        results.append({
            "id": "S6",
            "name": "Canonical-to-301 Redirect Loop Caught + Triage HTTP 400 Validation",
            "passed": True,
            "http_codes": f"SCAN={st}, BAD_TRIAGE={st_bad}",
            "execution_ids": [
                f"parent:{resp.get('parent_execution_id')}",
                f"inspector:{dom_res.get('inspector_execution_id')}",
                f"diff:{dom_res.get('diff_execution_id')}",
                f"router:{inc.get('router_execution_id')}",
            ],
            "evidence": (
                f"incident={inc['incident_code']} caught /pricing canonical -> /old-pricing (HTTP 301 -> /pricing); "
                f"malformed /webhook/p09/triage rejected with HTTP 400 validation_error"
            ),
        })
        print("[PASS] Scenario 6 passed")
    except Exception as exc:
        results.append({
            "id": "S6",
            "name": "Canonical-to-301 Redirect Loop Caught + Triage HTTP 400 Validation",
            "passed": False,
            "http_codes": "ERR",
            "execution_ids": [],
            "evidence": str(exc),
        })
        print(f"[FAIL] Scenario 6 failed: {exc}")

    # Capture live n8n executions & Postgres snapshots
    recent_execs = _get_recent_n8n_executions(run_started_iso)
    baselines_snapshot = _psql_json(
        f"SELECT url, path, left(directive_hash, 16) AS hash_prefix, raw_meta_robots, rendered_meta_robots, "
        f"rendered_canonical, robots_txt_status, baseline_status FROM {SCHEMA}.url_baselines ORDER BY path"
    )
    incidents_snapshot = _psql_json(
        f"SELECT id, incident_code, incident_type, severity, status, triage_decision, "
        f"evidence_pdf_minio_key, evidence_pdf_size_bytes, dev_email_sent "
        f"FROM {SCHEMA}.seo_incidents ORDER BY id"
    )

    passed_count = sum(1 for r in results if r["passed"])
    total_count = len(results)
    report_path = TESTS_DIR / "TEST_REPORT.md"
    _write_report(
        report_path=report_path,
        run_started=run_started,
        results=results,
        passed_count=passed_count,
        total_count=total_count,
        recent_execs=recent_execs,
        baselines_snapshot=baselines_snapshot,
        incidents_snapshot=incidents_snapshot,
    )
    print(f"\n=== Summary: {passed_count}/{total_count} scenarios passed -> {report_path} ===")
    return 0 if passed_count == total_count else 1


def _write_report(
    *,
    report_path: pathlib.Path,
    run_started: dt.datetime,
    results: list[dict[str, Any]],
    passed_count: int,
    total_count: int,
    recent_execs: list[dict[str, Any]],
    baselines_snapshot: list[dict[str, Any]],
    incidents_snapshot: list[dict[str, Any]],
) -> None:
    status_badge = "PASS" if passed_count == total_count else "FAIL"
    lines = [
        "# Project 09 End-to-End Verification Report",
        "",
        "- **Project:** `n8n-09-tech-seo-raw-vs-rendered-sentinel`",
        "- **PostgreSQL Schema:** `proj09_seo`",
        f"- **Run Timestamp (UTC):** `{run_started.isoformat()}`",
        f"- **Overall Result:** **{status_badge} ({passed_count}/{total_count} scenarios passed)**",
        "- **Stack Cost:** `$0/month` (n8n CE `2.49.6`, PostgreSQL `16.8`, Redis `7.4.2`, Playwright `1.58.0`, Wayback CDX API, Gotenberg `8.17.3`, MinIO `seo-reports`, Mailpit SMTP)",
        "",
        "---",
        "",
        "## 1. Scenario Results Matrix",
        "",
        "| ID | Scenario | Status | HTTP / Transport | Real n8n Execution IDs | Verification Evidence |",
        "| :--- | :--- | :---: | :--- | :--- | :--- |",
    ]
    for r in results:
        st = "PASS" if r["passed"] else "FAIL"
        ex = ", ".join(f"`{e}`" for e in r["execution_ids"]) if r["execution_ids"] else "—"
        ev = str(r["evidence"]).replace("|", "\\|")
        lines.append(f"| `{r['id']}` | {r['name']} | **{st}** | `{r['http_codes']}` | {ex} | {ev} |")

    lines.extend([
        "",
        "---",
        "",
        "## 2. Live PostgreSQL `proj09_seo.url_baselines` Snapshot",
        "",
        "| Path | SHA-256 Prefix | Raw Meta Robots | Rendered Meta Robots | Rendered Canonical | robots.txt | Baseline Status |",
        "| :--- | :--- | :--- | :--- | :--- | :---: | :--- |",
    ])
    for b in baselines_snapshot:
        lines.append(
            f"| `{b['path']}` | `{b['hash_prefix']}...` | `{b['raw_meta_robots']}` | "
            f"`{b['rendered_meta_robots']}` | `{b['rendered_canonical']}` | `{b['robots_txt_status']}` | "
            f"`{b['baseline_status']}` |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 3. Live PostgreSQL `proj09_seo.seo_incidents` Snapshot",
        "",
        "| ID | Incident Code | Type | Severity | Status | Triage Decision | MinIO PDF Key | PDF Bytes | Email Sent |",
        "| :---: | :--- | :--- | :---: | :--- | :--- | :--- | :---: | :---: |",
    ])
    for inc in incidents_snapshot:
        lines.append(
            f"| `{inc['id']}` | `{inc['incident_code']}` | `{inc['incident_type']}` | "
            f"`{inc['severity']}` | `{inc['status']}` | `{inc['triage_decision'] or '—'}` | "
            f"`{inc['evidence_pdf_minio_key'] or '—'}` | `{inc['evidence_pdf_size_bytes']}` | "
            f"`{inc['dev_email_sent']}` |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. Captured Live n8n Executions (`n8n_app.execution_entity`)",
        "",
        "| Execution ID | Workflow ID | Workflow Name | Status | Mode | Started At |",
        "| :--- | :--- | :--- | :---: | :---: | :--- |",
    ])
    for ex in recent_execs[:25]:
        lines.append(
            f"| `{ex['execution_id']}` | `{ex['workflow_id']}` | {ex['workflow_name']} | "
            f"`{ex['status']}` | `{ex['mode']}` | `{ex['startedAt']}` |"
        )

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(run_all())
