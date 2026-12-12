// View counter for ahyancreations.top — Cloudflare Pages Function.
//
// Route: /api/views  (this file: functions/api/views.js)
//
// API contract
//   GET  /api/views?slug=<id>      -> 200 { "slug": "<id>", "views": <n> }
//                                     (n is 0 when the slug has no views yet)
//   POST /api/views  { "slug": "<id>" }
//                                  -> 200 { "slug": "<id>", "views": <n> }
//                                     (increments first, returns the new total)
//   OPTIONS /api/views             -> 204 (same-origin only; see below)
//   Any other method               -> 405 { "error": "method not allowed" }
//
// Errors (all JSON { "error": "..." }, all Cache-Control: no-store)
//   400  slug missing/invalid, or POST body is not valid JSON / not an object
//   403  Origin header present and different from the request URL origin
//   405  method other than GET/POST/OPTIONS (Allow: GET, POST, OPTIONS)
//   503  KV binding VIEWS is not configured, or the KV operation failed
//
// Slug rule: ^[a-z0-9][a-z0-9-]{0,79}$  (1-80 chars, lowercase, digits,
// hyphens; must not start with a hyphen). Matches the site's post slugs,
// e.g. "chatgpt", "guide-background-removers".
//
// Storage
//   KV binding name: VIEWS (set in the Pages project settings; the variable
//   name must be exactly "VIEWS").
//   Key format:      "views:<slug>"   e.g. "views:chatgpt"
//   Value format:    the count as a decimal integer string, e.g. "42".
//
// CORS: same-origin only. No Access-Control-Allow-Origin header is ever
// sent. Browsers on this site don't need one, and cross-origin callers are
// rejected with 403 when they send an Origin header that differs from the
// request URL's origin. (Non-browser clients that send no Origin header are
// allowed; this is a public counter, not an authenticated endpoint.)
//
// Consistency note: increments are read-modify-write against Workers KV,
// which is eventually consistent (a write can take up to ~60s to be visible
// in every region) and offers no atomic increment. Two views landing at the
// same moment in different regions can therefore overwrite each other and
// lose a count. That is acceptable for a display-only view counter; do not
// use these numbers for billing or anything that must be exact.

const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{0,79}$/;

const ALLOW_METHODS = "GET, POST, OPTIONS";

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

export function isValidSlug(slug) {
  return typeof slug === "string" && SLUG_PATTERN.test(slug);
}

export function viewKey(slug) {
  return `views:${slug}`;
}

// Returns a 403 Response when an Origin header is present and cross-origin,
// otherwise null. A malformed Origin value is treated as cross-origin.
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

// --- Handlers ---

async function handleGet({ request, env }) {
  const rejected = crossOriginRejection(request);
  if (rejected) return rejected;

  const slug = new URL(request.url).searchParams.get("slug");
  if (!isValidSlug(slug)) {
    return errorResponse(400, "invalid slug");
  }
  if (!env || !env.VIEWS) {
    return errorResponse(503, "view counter is not configured");
  }

  let views;
  try {
    views = parseStoredCount(await env.VIEWS.get(viewKey(slug)));
  } catch {
    return errorResponse(503, "view counter is unavailable");
  }
  return jsonResponse({ slug, views });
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
  const slug =
    body !== null && typeof body === "object" ? body.slug : undefined;
  if (!isValidSlug(slug)) {
    return errorResponse(400, "invalid slug");
  }
  if (!env || !env.VIEWS) {
    return errorResponse(503, "view counter is not configured");
  }

  let views;
  try {
    // Read-modify-write; see the eventual-consistency note at the top.
    views = parseStoredCount(await env.VIEWS.get(viewKey(slug))) + 1;
    await env.VIEWS.put(viewKey(slug), String(views));
  } catch {
    return errorResponse(503, "view counter is unavailable");
  }
  return jsonResponse({ slug, views });
}

export async function onRequestGet(context) {
  return handleGet(context);
}

export async function onRequestPost(context) {
  return handlePost(context);
}

// Same-origin callers never trigger a CORS preflight, but answer OPTIONS
// gracefully instead of 405. Still no Access-Control-Allow-Origin: a
// cross-origin preflight gets 403 and the browser blocks the real request.
export async function onRequestOptions({ request }) {
  const rejected = crossOriginRejection(request);
  if (rejected) return rejected;
  return new Response(null, {
    status: 204,
    headers: {
      Allow: ALLOW_METHODS,
      "Cache-Control": "no-store",
    },
  });
}

// Fallback for every other method (PUT, DELETE, HEAD, ...). Pages invokes
// onRequest only when no verb-specific handler above matches.
export async function onRequest() {
  return errorResponse(405, "method not allowed", { Allow: ALLOW_METHODS });
}
