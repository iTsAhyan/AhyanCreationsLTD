// Tests for functions/api/views.js (the /api/views view counter).
//
// Run from the project root:  node scripts/test_views.mjs
// Exits 0 when every check passes, 1 otherwise. No dependencies; uses the
// Request/Response globals built into Node 18+ and a Map-backed mock KV.

import {
  onRequest,
  onRequestGet,
  onRequestOptions,
  onRequestPost,
  isValidSlug,
  viewKey,
} from "../functions/api/views.js";

const BASE = "https://ahyancreations.top/api/views";

let passed = 0;
let failed = 0;

function check(name, condition, detail = "") {
  if (condition) {
    passed += 1;
    console.log(`ok   ${name}`);
  } else {
    failed += 1;
    console.log(`FAIL ${name}${detail ? ` — ${detail}` : ""}`);
  }
}

// Map-backed stand-in for a Workers KV namespace binding.
function mockKv() {
  const store = new Map();
  return {
    store,
    async get(key) {
      return store.has(key) ? store.get(key) : null;
    },
    async put(key, value) {
      store.set(key, String(value));
    },
  };
}

function getRequest(slug, headers = {}) {
  const url = slug === null ? BASE : `${BASE}?slug=${encodeURIComponent(slug)}`;
  return new Request(url, { method: "GET", headers });
}

function postRequest(body, headers = {}) {
  return new Request(BASE, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

async function bodyOf(response) {
  return JSON.parse(await response.text());
}

const kv = mockKv();
const env = { VIEWS: kv };

// --- Helpers ---------------------------------------------------------------
check("isValidSlug accepts a plain slug", isValidSlug("chatgpt"));
check("isValidSlug accepts hyphens/digits", isValidSlug("guide-background-removers-2"));
check("isValidSlug rejects uppercase", !isValidSlug("ChatGPT"));
check("isValidSlug rejects leading hyphen", !isValidSlug("-chatgpt"));
check("isValidSlug rejects empty string", !isValidSlug(""));
check("isValidSlug rejects 81 chars", !isValidSlug("a".repeat(81)));
check("isValidSlug rejects non-string", !isValidSlug(42));
check("viewKey prefixes the slug", viewKey("chatgpt") === "views:chatgpt");

// --- GET on a slug with no views yet ---------------------------------------
{
  const res = await onRequestGet({ request: getRequest("chatgpt"), env });
  const body = await bodyOf(res);
  check("GET missing slug count returns 200", res.status === 200, `status ${res.status}`);
  check("GET missing slug count returns views 0", body.slug === "chatgpt" && body.views === 0, JSON.stringify(body));
  check("GET response is JSON", (res.headers.get("Content-Type") || "").includes("application/json"));
  check("GET response is no-store", res.headers.get("Cache-Control") === "no-store");
  check("GET response has no CORS wildcard", res.headers.get("Access-Control-Allow-Origin") === null);
}

// --- POST increments: 1, then 2; GET reflects the total --------------------
{
  const first = await onRequestPost({ request: postRequest({ slug: "chatgpt" }), env });
  const firstBody = await bodyOf(first);
  check("POST first view returns 200", first.status === 200, `status ${first.status}`);
  check("POST first view returns views 1", firstBody.slug === "chatgpt" && firstBody.views === 1, JSON.stringify(firstBody));
  check("POST response is no-store", first.headers.get("Cache-Control") === "no-store");

  const second = await onRequestPost({ request: postRequest({ slug: "chatgpt" }), env });
  const secondBody = await bodyOf(second);
  check("POST second view returns views 2", second.status === 200 && secondBody.views === 2, JSON.stringify(secondBody));

  const after = await onRequestGet({ request: getRequest("chatgpt"), env });
  const afterBody = await bodyOf(after);
  check("GET after two POSTs returns views 2", after.status === 200 && afterBody.views === 2, JSON.stringify(afterBody));

  check("count is stored under views:<slug> as an integer string", kv.store.get("views:chatgpt") === "2", `stored ${kv.store.get("views:chatgpt")}`);

  // A different slug keeps its own count.
  const other = await onRequestPost({ request: postRequest({ slug: "guide-background-removers" }), env });
  const otherBody = await bodyOf(other);
  check("POST for another slug starts at 1", otherBody.views === 1, JSON.stringify(otherBody));
}

// --- Same-origin POST (Origin matches) is allowed ---------------------------
{
  const res = await onRequestPost({
    request: postRequest({ slug: "chatgpt" }, { Origin: "https://ahyancreations.top" }),
    env,
  });
  const body = await bodyOf(res);
  check("same-origin POST is allowed and increments to 3", res.status === 200 && body.views === 3, `status ${res.status} ${JSON.stringify(body)}`);
}

// --- Invalid slug -> 400 (GET and POST) -------------------------------------
for (const bad of ["ChatGPT", "-leading-hyphen", "has space", "a".repeat(81), ""]) {
  const res = await onRequestGet({ request: getRequest(bad), env });
  const body = await bodyOf(res);
  check(`GET invalid slug ${JSON.stringify(bad.slice(0, 20))} returns 400`, res.status === 400 && typeof body.error === "string", `status ${res.status}`);
}
{
  const res = await onRequestGet({ request: getRequest(null), env });
  check("GET without slug param returns 400", res.status === 400, `status ${res.status}`);

  const post = await onRequestPost({ request: postRequest({ slug: "Bad Slug!" }), env });
  check("POST invalid slug returns 400", post.status === 400, `status ${post.status}`);

  const missing = await onRequestPost({ request: postRequest({}), env });
  check("POST without slug returns 400", missing.status === 400, `status ${missing.status}`);

  const notObject = await onRequestPost({ request: postRequest('"chatgpt"'), env });
  check("POST non-object JSON returns 400", notObject.status === 400, `status ${notObject.status}`);
}

// --- Invalid JSON -> 400 -----------------------------------------------------
{
  const res = await onRequestPost({ request: postRequest("{not json"), env });
  const body = await bodyOf(res);
  check("POST invalid JSON returns 400", res.status === 400 && typeof body.error === "string", `status ${res.status}`);
}

// --- Missing KV binding -> 503 ----------------------------------------------
{
  const get = await onRequestGet({ request: getRequest("chatgpt"), env: {} });
  const getBody = await bodyOf(get);
  check("GET without VIEWS binding returns 503", get.status === 503 && typeof getBody.error === "string", `status ${get.status}`);

  const post = await onRequestPost({ request: postRequest({ slug: "chatgpt" }), env: {} });
  check("POST without VIEWS binding returns 503", post.status === 503, `status ${post.status}`);

  const noEnv = await onRequestGet({ request: getRequest("chatgpt"), env: undefined });
  check("GET with no env at all returns 503", noEnv.status === 503, `status ${noEnv.status}`);
}

// --- Cross-origin -> 403, and the count does not move -----------------------
{
  const before = kv.store.get("views:chatgpt");
  const post = await onRequestPost({
    request: postRequest({ slug: "chatgpt" }, { Origin: "https://evil.example" }),
    env,
  });
  const postBody = await bodyOf(post);
  check("cross-origin POST returns 403", post.status === 403 && typeof postBody.error === "string", `status ${post.status}`);
  check("cross-origin POST does not increment", kv.store.get("views:chatgpt") === before);
  check("403 response has no CORS wildcard", post.headers.get("Access-Control-Allow-Origin") === null);

  const get = await onRequestGet({
    request: getRequest("chatgpt", { Origin: "https://evil.example" }),
    env,
  });
  check("cross-origin GET returns 403", get.status === 403, `status ${get.status}`);
}

// --- OPTIONS and other methods ----------------------------------------------
{
  const options = await onRequestOptions({
    request: new Request(BASE, { method: "OPTIONS", headers: { Origin: "https://ahyancreations.top" } }),
    env,
  });
  check("same-origin OPTIONS returns 204", options.status === 204, `status ${options.status}`);
  check("OPTIONS has no CORS wildcard", options.headers.get("Access-Control-Allow-Origin") === null);

  const crossOptions = await onRequestOptions({
    request: new Request(BASE, { method: "OPTIONS", headers: { Origin: "https://evil.example" } }),
    env,
  });
  check("cross-origin OPTIONS returns 403", crossOptions.status === 403, `status ${crossOptions.status}`);

  const put = await onRequest({ request: new Request(BASE, { method: "PUT" }), env });
  const putBody = await bodyOf(put);
  check("PUT returns 405 JSON", put.status === 405 && typeof putBody.error === "string", `status ${put.status}`);
  check("405 response lists Allow methods", (put.headers.get("Allow") || "").includes("GET") && (put.headers.get("Allow") || "").includes("POST"));
}

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);
