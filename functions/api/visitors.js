// Visitor statistics for ahyancreations.top — Cloudflare Pages Function.
//
// Route: /api/visitors  (this file: functions/api/visitors.js)
//
// API contract
//   GET  /api/visitors -> 200 {
//     total, today, now,
//     countries: [{ code, name, count }, ...]   (desc by count),
//     days: [{ date: "YYYY-MM-DD", count }, ...] (last 30 days, oldest first),
//     posts: [{ slug, views }, ...]  (per-post read counts from the
//            view counter's views:<slug> keys, desc by views; only
//            posts read at least once — the page fills in 0 for the
//            rest from its embedded post list),
//     totalPostViews: <n>  (sum of posts[].views),
//     since: "2026-12-13", timezone: "Asia/Dhaka" }
//   POST /api/visitors { sid: "<anonymous session id>", visit: true|false }
//        visit=true  -> counts one visitor (total + today + country)
//                       and marks the session active; the client sends
//                       this once per browser session (sessionStorage).
//        visit=false -> heartbeat only: refreshes the active marker.
//        -> 200 { ok: true, counted: <bool> }
//   OPTIONS -> 204 (same-origin only). Other methods -> 405.
//
// Privacy: no IP address, name, email or browsing history is stored.
// The session id is a random anonymous token generated in the browser;
// it only backs the "visitors now" count and expires after 5 minutes.
// Country comes from Cloudflare's request metadata (request.cf.country
// / CF-IPCountry header) and is stored only as an aggregate counter
// per country code.
//
// Storage (KV binding VIEWS, shared with the view counter):
//   stats:total            -> decimal integer string
//   stats:day:YYYY-MM-DD   -> decimal integer string (Asia/Dhaka date)
//   stats:country:XX       -> decimal integer string (ISO country code,
//                             ZZ = unknown)
//   stats:active:<sid>     -> "1" with a 300s TTL (auto-pruned by KV)
//   views:<slug>           -> per-post read count (written by
//                             functions/api/views.js, read here)
//
// Consistency note: like the view counter, increments are
// read-modify-write against eventually-consistent Workers KV, so two
// visitors arriving at the same moment in different regions can
// occasionally overwrite each other and lose a count. Acceptable for
// public display statistics; not billing-grade. Counting starts at
// launch (13 Dec 2026) — there is no historical data before that.

const ALLOW_METHODS = "GET, POST, OPTIONS";
const SINCE = "2026-12-13";
const TIME_ZONE = "Asia/Dhaka";
const ACTIVE_TTL_SECONDS = 300; // "Now" = active within the last 5 minutes
const SID_PATTERN = /^[A-Za-z0-9-]{8,64}$/;
const COUNTRY_PATTERN = /^[A-Z]{2}$/;

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extraHeaders,
    },
  });
}

function errorResponse(status, message, extraHeaders = {}) {
  return jsonResponse({ error: message }, status, extraHeaders);
}

// --- Helpers (exported for tests; Pages only invokes the onRequest* ones) ---

export function isValidSid(sid) {
  return typeof sid === "string" && SID_PATTERN.test(sid);
}

// "YYYY-MM-DD" for an instant in Asia/Dhaka (en-CA formats ISO-style).
export function dhakaDate(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

// The last `count` Dhaka dates ending today, oldest first.
export function lastDays(count = 30, now = new Date()) {
  const [y, m, d] = dhakaDate(now).split("-").map(Number);
  const days = [];
  for (let i = count - 1; i >= 0; i--) {
    const date = new Date(Date.UTC(y, m - 1, d - i));
    days.push(date.toISOString().slice(0, 10));
  }
  return days;
}

export function countryCode(request) {
  const raw =
    (request.cf && request.cf.country) ||
    request.headers.get("CF-IPCountry") ||
    "";
  const code = String(raw).toUpperCase();
  // XX/T1 are Cloudflare's unknown/Tor markers; normalise to ZZ.
  return COUNTRY_PATTERN.test(code) && code !== "XX" && code !== "T1"
    ? code
    : "ZZ";
}

export function countryName(code) {
  if (code === "ZZ") return "Unknown";
  try {
    return (
      new Intl.DisplayNames(["en"], { type: "region" }).of(code) || code
    );
  } catch {
    return code;
  }
}

// Same-origin only, mirroring /api/views: a present-but-foreign Origin
// is rejected; no Access-Control-Allow-Origin is ever sent.
export function crossOriginRejection(request) {
  const origin = request.headers.get("Origin");
  if (origin === null) return null;
  let requestOrigin;
  try {
    requestOrigin = new URL(request.url).origin;
  } catch {
    return errorResponse(403, "cross-origin requests are not allowed");
  }
  if (origin !== requestOrigin) {
    return errorResponse(403, "cross-origin requests are not allowed");
  }
  return null;
}

function parseStoredCount(raw) {
  if (raw === null || raw === undefined) return 0;
  const n = Number.parseInt(raw, 10);
  if (!Number.isSafeInteger(n) || n < 0) return 0;
  return n;
}

async function increment(kv, key) {
  const next = parseStoredCount(await kv.get(key)) + 1;
  await kv.put(key, String(next));
  return next;
}

// KV list is paginated (1000 keys/page); follow the cursor so the
// per-post counts stay complete as the library grows.
async function listAllKeys(kv, prefix) {
  const names = [];
  let cursor;
  do {
    const page = await kv.list(cursor ? { prefix, cursor } : { prefix });
    for (const key of page.keys) names.push(key.name);
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return names;
}

// --- Handlers ---

async function handleGet({ request, env }) {
  const rejected = crossOriginRejection(request);
  if (rejected) return rejected;
  if (!env || !env.VIEWS) {
    return errorResponse(503, "visitor statistics are not configured");
  }
  const kv = env.VIEWS;
  try {
    const dates = lastDays(30);
    const [totalRaw, dayRaws, countryKeys, activeKeys, viewKeys] =
      await Promise.all([
        kv.get("stats:total"),
        Promise.all(dates.map((date) => kv.get(`stats:day:${date}`))),
        listAllKeys(kv, "stats:country:"),
        listAllKeys(kv, "stats:active:"),
        listAllKeys(kv, "views:"),
      ]);
    const countryRaws = await Promise.all(
      countryKeys.map((key) => kv.get(key)),
    );
    const countries = countryKeys
      .map((key, i) => {
        const code = key.slice("stats:country:".length);
        return { code, name: countryName(code), count: parseStoredCount(countryRaws[i]) };
      })
      .filter((c) => c.count > 0)
      .sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));
    const days = dates.map((date, i) => ({
      date,
      count: parseStoredCount(dayRaws[i]),
    }));
    const viewRaws = await Promise.all(viewKeys.map((key) => kv.get(key)));
    const posts = viewKeys
      .map((key, i) => ({
        slug: key.slice("views:".length),
        views: parseStoredCount(viewRaws[i]),
      }))
      .filter((post) => post.views > 0)
      .sort((a, b) => b.views - a.views || a.slug.localeCompare(b.slug));
    const totalPostViews = posts.reduce((sum, post) => sum + post.views, 0);
    return jsonResponse({
      total: parseStoredCount(totalRaw),
      today: days[days.length - 1].count,
      now: activeKeys.length,
      countries,
      days,
      posts,
      totalPostViews,
      since: SINCE,
      timezone: TIME_ZONE,
    });
  } catch {
    return errorResponse(503, "visitor statistics are unavailable");
  }
}

async function handlePost({ request, env }) {
  const rejected = crossOriginRejection(request);
  if (rejected) return rejected;
  let body;
  try {
    body = await request.json();
  } catch {
    return errorResponse(400, "request body must be valid JSON");
  }
  const sid = body !== null && typeof body === "object" ? body.sid : undefined;
  if (!isValidSid(sid)) {
    return errorResponse(400, "invalid session id");
  }
  if (!env || !env.VIEWS) {
    return errorResponse(503, "visitor statistics are not configured");
  }
  const kv = env.VIEWS;
  const counted = body.visit === true;
  try {
    await kv.put(`stats:active:${sid}`, "1", {
      expirationTtl: ACTIVE_TTL_SECONDS,
    });
    if (counted) {
      await Promise.all([
        increment(kv, "stats:total"),
        increment(kv, `stats:day:${dhakaDate()}`),
        increment(kv, `stats:country:${countryCode(request)}`),
      ]);
    }
  } catch {
    return errorResponse(503, "visitor statistics are unavailable");
  }
  return jsonResponse({ ok: true, counted });
}

export async function onRequestGet(context) {
  return handleGet(context);
}

export async function onRequestPost(context) {
  return handlePost(context);
}

export async function onRequestOptions({ request }) {
  const rejected = crossOriginRejection(request);
  if (rejected) return rejected;
  return new Response(null, {
    status: 204,
    headers: { Allow: ALLOW_METHODS, "Cache-Control": "no-store" },
  });
}

export async function onRequest() {
  return errorResponse(405, "method not allowed", { Allow: ALLOW_METHODS });
}
