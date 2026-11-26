#!/usr/bin/env python3
"""
Configurable Localhost Mock Technical SEO Target Site (Project 09 Sidecar)
100% Python standard library — runs inside container `proj09-mock-seo` on port 8109.

Supported modes (via POST /admin/mode {"mode": "..."}):
  - healthy                    : Raw HTML == JS-rendered DOM, robots.txt 200, valid sitemap.xml
  - js_hydration_drift         : /pricing raw HTML is index,follow + self-canonical, but inline JS
                                 mutates meta robots to noindex,nofollow and canonical to
                                 /staging-broken-canonical on DOM hydration
  - robots_503                 : /robots.txt returns HTTP 503 Service Unavailable (critical outage)
  - disallow_noindex_collision : /robots.txt Disallows /private-promo AND /private-promo returns
                                 X-Robots-Tag + meta robots noindex,nofollow
  - canonical_301_loop         : /pricing sets canonical to /old-pricing, which 301-redirects back
                                 to /pricing (classic canonical-to-redirect loop)
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = os.environ.get("MOCK_SEO_HOST", "0.0.0.0")
PORT = int(os.environ.get("MOCK_SEO_PORT", "8109"))
SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(?::\d{1,5})?$")

VALID_MODES = {
    "healthy",
    "js_hydration_drift",
    "robots_503",
    "disallow_noindex_collision",
    "canonical_301_loop",
}

STATE_LOCK = threading.Lock()
STATE: dict[str, Any] = {
    "mode": "healthy",
    "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    "request_counts": {},
}


def _record_hit(path: str) -> None:
    with STATE_LOCK:
        STATE["request_counts"][path] = int(STATE["request_counts"].get(path, 0)) + 1


def _get_mode() -> str:
    with STATE_LOCK:
        return str(STATE["mode"])


def _set_mode(new_mode: str) -> dict[str, Any]:
    with STATE_LOCK:
        STATE["mode"] = new_mode
        STATE["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        return {
            "ok": True,
            "mode": STATE["mode"],
            "updated_at": STATE["updated_at"],
            "request_counts": dict(STATE["request_counts"]),
        }


def _reset_state() -> dict[str, Any]:
    with STATE_LOCK:
        STATE["mode"] = "healthy"
        STATE["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        STATE["request_counts"] = {}
        return {
            "ok": True,
            "mode": STATE["mode"],
            "updated_at": STATE["updated_at"],
            "request_counts": {},
        }


def _build_html_page(
    *,
    title: str,
    h1: str,
    canonical_href: str,
    meta_robots: str,
    body_copy: str,
    extra_script: str = "",
) -> str:
    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\" />\n"
        f"  <title>{title}</title>\n"
        f"  <meta name=\"robots\" content=\"{meta_robots}\" />\n"
        f"  <link rel=\"canonical\" href=\"{canonical_href}\" />\n"
        "</head>\n"
        "<body>\n"
        f"  <main><h1>{h1}</h1><p>{body_copy}</p></main>\n"
        f"{extra_script}"
        "</body>\n"
        "</html>\n"
    )


class MockSeoHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        print(f"[{ts}] {self.address_string()} - {format % args}", flush=True)

    def _origin(self) -> str:
        raw_host = (self.headers.get("Host") or "").strip()
        if raw_host and SAFE_HOST_RE.fullmatch(raw_host):
            return f"http://{raw_host}"
        return f"http://proj09-mock-seo:{PORT}"

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        raw = json.dumps(data, indent=2).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8")

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path or "/"
        _record_hit(path)
        mode = _get_mode()
        origin = self._origin()

        if path == "/health":
            with STATE_LOCK:
                counts = dict(STATE["request_counts"])
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "proj09-mock-seo",
                    "port": PORT,
                    "mode": mode,
                    "request_counts": counts,
                },
            )
            return

        if path == "/admin/mode":
            with STATE_LOCK:
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "mode": STATE["mode"],
                        "valid_modes": sorted(VALID_MODES),
                        "updated_at": STATE["updated_at"],
                        "request_counts": dict(STATE["request_counts"]),
                    },
                )
            return

        if path == "/robots.txt":
            if mode == "robots_503":
                self._send_bytes(
                    503,
                    b"503 Service Unavailable: upstream CDN origin failure serving robots.txt\n",
                    "text/plain; charset=utf-8",
                    {"Retry-After": "30"},
                )
                return

            if mode == "disallow_noindex_collision":
                robots_body = (
                    "User-agent: *\n"
                    "Allow: /\n"
                    "Disallow: /admin/\n"
                    "Disallow: /private-promo\n"
                    f"Sitemap: {origin}/sitemap.xml\n"
                )
            else:
                robots_body = (
                    "User-agent: *\n"
                    "Allow: /\n"
                    "Disallow: /admin/\n"
                    f"Sitemap: {origin}/sitemap.xml\n"
                )
            self._send_bytes(200, robots_body.encode("utf-8"), "text/plain; charset=utf-8")
            return

        if path == "/sitemap.xml":
            today = dt.date.today().isoformat()
            sitemap_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                f"  <url><loc>{origin}/</loc><lastmod>{today}</lastmod></url>\n"
                f"  <url><loc>{origin}/pricing</loc><lastmod>{today}</lastmod></url>\n"
                f"  <url><loc>{origin}/private-promo</loc><lastmod>{today}</lastmod></url>\n"
                "</urlset>\n"
            )
            self._send_bytes(200, sitemap_xml.encode("utf-8"), "application/xml; charset=utf-8")
            return

        if path == "/old-pricing":
            # Permanent 301 redirect back to /pricing (used in canonical_301_loop scenario)
            self._send_bytes(
                301,
                b"Moved Permanently to /pricing\n",
                "text/plain; charset=utf-8",
                {"Location": f"{origin}/pricing"},
            )
            return

        if path == "/staging-broken-canonical":
            html = _build_html_page(
                title="Staging Broken Canonical Target",
                h1="Staging Target",
                canonical_href=f"{origin}/staging-broken-canonical",
                meta_robots="noindex, nofollow",
                body_copy="Staging deployment leak target.",
            )
            self._send_bytes(
                200,
                html.encode("utf-8"),
                "text/html; charset=utf-8",
                {"X-Robots-Tag": "noindex, nofollow"},
            )
            return

        if path == "/":
            html = _build_html_page(
                title="Acme SaaS — Home",
                h1="Acme SaaS Platform",
                canonical_href=f"{origin}/",
                meta_robots="index, follow",
                body_copy="Production landing page monitored by n8n Technical SEO Sentinel.",
            )
            self._send_bytes(
                200,
                html.encode("utf-8"),
                "text/html; charset=utf-8",
                {"X-Robots-Tag": "index, follow"},
            )
            return

        if path == "/pricing":
            if mode == "js_hydration_drift":
                # Raw HTML looks 100% healthy, but client-side JS mutates robots + canonical on hydration!
                drift_script = (
                    "  <script>\n"
                    "    (function mutateSeoDirectives() {\n"
                    "      var r = document.querySelector('meta[name=\"robots\"]');\n"
                    "      if (r) { r.setAttribute('content', 'noindex, nofollow'); }\n"
                    "      var c = document.querySelector('link[rel=\"canonical\"]');\n"
                    f"      if (c) {{ c.setAttribute('href', '{origin}/staging-broken-canonical'); }}\n"
                    "    })();\n"
                    "  </script>\n"
                )
                html = _build_html_page(
                    title="Acme SaaS — Pricing",
                    h1="Transparent Pricing",
                    canonical_href=f"{origin}/pricing",
                    meta_robots="index, follow",
                    body_copy="Pricing tiers with accidental JS hydration SEO regression.",
                    extra_script=drift_script,
                )
                self._send_bytes(
                    200,
                    html.encode("utf-8"),
                    "text/html; charset=utf-8",
                    {"X-Robots-Tag": "index, follow"},
                )
                return

            if mode == "canonical_301_loop":
                html = _build_html_page(
                    title="Acme SaaS — Pricing",
                    h1="Transparent Pricing",
                    canonical_href=f"{origin}/old-pricing",
                    meta_robots="index, follow",
                    body_copy="Pricing page whose canonical erroneously points to a 301-redirecting URL.",
                )
                self._send_bytes(
                    200,
                    html.encode("utf-8"),
                    "text/html; charset=utf-8",
                    {"X-Robots-Tag": "index, follow"},
                )
                return

            html = _build_html_page(
                title="Acme SaaS — Pricing",
                h1="Transparent Pricing",
                canonical_href=f"{origin}/pricing",
                meta_robots="index, follow",
                body_copy="Healthy pricing page with aligned raw and JS-rendered SEO directives.",
            )
            self._send_bytes(
                200,
                html.encode("utf-8"),
                "text/html; charset=utf-8",
                {"X-Robots-Tag": "index, follow"},
            )
            return

        if path == "/private-promo":
            if mode == "disallow_noindex_collision":
                html = _build_html_page(
                    title="Acme SaaS — Private Promo",
                    h1="Private Partner Promotion",
                    canonical_href=f"{origin}/private-promo",
                    meta_robots="noindex, nofollow",
                    body_copy="Blocked by robots.txt Disallow AND tagged noindex — Googlebot cannot see noindex.",
                )
                self._send_bytes(
                    200,
                    html.encode("utf-8"),
                    "text/html; charset=utf-8",
                    {"X-Robots-Tag": "noindex, nofollow"},
                )
                return

            html = _build_html_page(
                title="Acme SaaS — Private Promo",
                h1="Partner Promotion",
                canonical_href=f"{origin}/private-promo",
                meta_robots="index, follow",
                body_copy="Healthy promotional landing page.",
            )
            self._send_bytes(
                200,
                html.encode("utf-8"),
                "text/html; charset=utf-8",
                {"X-Robots-Tag": "index, follow"},
            )
            return

        self._send_json(404, {"ok": False, "error": "not_found", "path": path})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path or "/"

        if path == "/admin/mode":
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json(400, {"ok": False, "error": "invalid_json"})
                return
            requested = str(body.get("mode") or "").strip().lower()
            if requested not in VALID_MODES:
                self._send_json(
                    400,
                    {
                        "ok": False,
                        "error": "invalid_mode",
                        "requested": requested,
                        "valid_modes": sorted(VALID_MODES),
                    },
                )
                return
            self._send_json(200, _set_mode(requested))
            return

        if path == "/admin/reset":
            self._send_json(200, _reset_state())
            return

        self._send_json(404, {"ok": False, "error": "not_found", "path": path})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), MockSeoHandler)
    print(f"proj09-mock-seo listening on http://{HOST}:{PORT} (mode={_get_mode()})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
