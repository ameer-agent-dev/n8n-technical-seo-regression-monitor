const http = require("http");
const { chromium } = require("playwright");

const PORT = Number(process.env.PORT || 3005);
let browserPromise = null;

async function getBrowser() {
  if (!browserPromise) {
    browserPromise = chromium.launch({
      headless: true,
      args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
    });
  }
  const browser = await browserPromise;
  if (!browser.isConnected()) {
    browserPromise = chromium.launch({
      headless: true,
      args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
    });
    return browserPromise;
  }
  return browser;
}

function sendJson(res, status, data) {
  const payload = JSON.stringify(data);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(payload),
  });
  res.end(payload);
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      try {
        const raw = Buffer.concat(chunks).toString("utf8");
        resolve(raw ? JSON.parse(raw) : {});
      } catch (err) {
        reject(err);
      }
    });
    req.on("error", reject);
  });
}

const server = http.createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/health") {
    return sendJson(res, 200, {
      status: "ok",
      service: "playwright-renderer",
      playwright: "1.58.0",
      port: PORT,
    });
  }

  if (req.method === "POST" && req.url === "/render") {
    let body;
    try {
      body = await readJsonBody(req);
    } catch {
      return sendJson(res, 400, { error: "Invalid JSON body" });
    }

    const targetUrl = body.url;
    if (!targetUrl || typeof targetUrl !== "string") {
      return sendJson(res, 400, { error: "Missing required field: url" });
    }

    const waitUntil = body.waitUntil || "networkidle";
    const timeoutMs = Number(body.timeoutMs || 20000);
    const start = Date.now();
    let context = null;

    try {
      const browser = await getBrowser();
      context = await browser.newContext({
        userAgent: body.userAgent || "n8n-SEO-Sentinel-Playwright/1.0",
        ignoreHTTPSErrors: Boolean(body.ignoreHTTPSErrors),
      });
      const page = await context.newPage();
      const consoleErrors = [];
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });

      const response = await page.goto(targetUrl, { waitUntil, timeout: timeoutMs });
      if (body.waitExtraMs) {
        await page.waitForTimeout(Number(body.waitExtraMs));
      }

      const seo = await page.evaluate(() => {
        const canonicalEl = document.querySelector('link[rel="canonical"]');
        const robotsEls = Array.from(document.querySelectorAll('meta[name="robots" i]')).map(
          (m) => m.getAttribute("content") || ""
        );
        const googlebotEls = Array.from(document.querySelectorAll('meta[name="googlebot" i]')).map(
          (m) => m.getAttribute("content") || ""
        );
        const h1s = Array.from(document.querySelectorAll("h1")).map((h) => h.textContent.trim());
        return {
          title: document.title || "",
          canonical: canonicalEl ? canonicalEl.getAttribute("href") : null,
          metaRobots: robotsEls,
          metaGooglebot: googlebotEls,
          h1: h1s,
          textLength: (document.body ? document.body.innerText : "").length,
        };
      });

      const renderedHtml = body.includeHtml === false ? null : await page.content();
      const headers = response ? response.headers() : {};

      return sendJson(res, 200, {
        requestedUrl: targetUrl,
        finalUrl: page.url(),
        status: response ? response.status() : null,
        xRobotsTag: headers["x-robots-tag"] || null,
        responseHeaders: headers,
        ...seo,
        consoleErrors,
        renderMs: Date.now() - start,
        renderedHtml,
      });
    } catch (err) {
      return sendJson(res, 502, {
        error: "Render failed",
        detail: String(err && err.message ? err.message : err),
        requestedUrl: targetUrl,
        renderMs: Date.now() - start,
      });
    } finally {
      if (context) {
        await context.close().catch(() => {});
      }
    }
  }

  return sendJson(res, 404, { error: "Not found" });
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`Playwright renderer listening on 0.0.0.0:${PORT}`);
});

process.on("SIGTERM", async () => {
  server.close();
  if (browserPromise) {
    const b = await browserPromise.catch(() => null);
    if (b) await b.close().catch(() => {});
  }
  process.exit(0);
});
