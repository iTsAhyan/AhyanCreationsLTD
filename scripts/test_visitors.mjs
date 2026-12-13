// Tests for functions/api/visitors.js (the /api/visitors statistics).
//
// Run from the project root:  node scripts/test_visitors.mjs
// Exits 0 when every check passes, 1 otherwise. No dependencies; uses the
// Request/Response globals built into Node 18+ and a Map-backed mock KV.

import {
  onRequest,
  onRequestGet,
  onRequestOptions,
  onRequestPost,
  countryCode,
  dhakaDate,
  isValidSid,
  lastDays,
} from "../functions/api/visitors.js";

const BASE = "https://ahyancreations.top/api/visitors";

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

function mockKv() {
  const store = new Map();
  const ttls = new Map();
  return {
    store,
    ttls,
    async get(key) {
      return store.has(key) ? store.get(key) : null;
    },
    async put(key, value, options = {}) {
      store.set(key, String(value));
      if (options.expirationTtl) ttls.set(key, options.expirationTtl);
    },
    async list({ prefix }) {
      return {
        keys: [...store.keys()]
          .filter((name) => name.startsWith(prefix))
          .map((name) => ({ name })),
      };
    },
  };
}

function postRequest(body, headers = {}, cf) {
  const request = new Request(BASE, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
  if (cf) request.cf = cf;
  return request;
}

async function bodyOf(response) {
  return JSON.parse(await response.text());
}

// --- helpers ---
check("sid valid", isValidSid("abc12345-def"));
check("sid too short rejected", !isValidSid("abc"));
check("sid bad chars rejected", !isValidSid("abc def ghi!"));
check(
  "dhakaDate is YYYY-MM-DD",
  /^\d{4}-\d{2}-\d{2}$/.test(dhakaDate(new Date("2026-12-13T20:00:00Z"))),
);
check(
  "dhakaDate rolls over at Dhaka midnight",
  dhakaDate(new Date("2026-12-13T20:00:00Z")) === "2026-12-14",
);
const days = lastDays(30, new Date("2026-12-13T02:00:00Z"));
check("lastDays returns 30 dates", days.length === 30);
check("lastDays ends today (Dhaka)", days[29] === "2026-12-13", days[29]);
check("lastDays starts 29 days earlier", days[0] === "2026-11-14", days[0]);
check(
  "countryCode from cf",
  countryCode(postRequest({}, {}, { country: "BD" })) === "BD",
);
check(
  "countryCode from header",
  countryCode(postRequest({}, { "CF-IPCountry": "us" })) === "US",
);
check("countryCode unknown -> ZZ", countryCode(postRequest({})) === "ZZ");
check(
  "countryCode XX -> ZZ",
  countryCode(postRequest({}, {}, { country: "XX" })) === "ZZ",
);

// --- empty stats ---
{
  const env = { VIEWS: mockKv() };
  const res = await onRequestGet({
    request: new Request(BASE),
    env,
  });
  const data = await bodyOf(res);
  check("GET empty -> 200", res.status === 200);
  check("GET empty total/today/now = 0",
    data.total === 0 && data.today === 0 && data.now === 0);
  check("GET empty countries = []", Array.isArray(data.countries)
    && data.countries.length === 0);
  check("GET days has 30 entries", data.days.length === 30);
  check("GET since/timezone", data.since === "2026-12-13"
    && data.timezone === "Asia/Dhaka");
  check("GET empty posts = [] and totalPostViews = 0",
    Array.isArray(data.posts) && data.posts.length === 0
    && data.totalPostViews === 0);
}

// --- visit + heartbeat flow ---
{
  const kv = mockKv();
  const env = { VIEWS: kv };
  let res = await onRequestPost({
    request: postRequest({ sid: "session-aaaa1111", visit: true }, {}, { country: "BD" }),
    env,
  });
  check("POST visit -> 200 counted", res.status === 200
    && (await bodyOf(res)).counted === true);
  res = await onRequestPost({
    request: postRequest({ sid: "session-aaaa1111", visit: false }, {}, { country: "BD" }),
    env,
  });
  check("POST heartbeat -> not counted",
    (await bodyOf(res)).counted === false);
  await onRequestPost({
    request: postRequest({ sid: "session-bbbb2222", visit: true }, {}, { country: "US" }),
    env,
  });
  const data = await bodyOf(await onRequestGet({
    request: new Request(BASE),
    env,
  }));
  check("total = 2 after two visits", data.total === 2, String(data.total));
  check("today = 2", data.today === 2, String(data.today));
  check("now = 2 active sessions", data.now === 2, String(data.now));
  check("countries BD + US",
    data.countries.length === 2
    && data.countries.some((c) => c.code === "BD" && c.count === 1
      && c.name === "Bangladesh")
    && data.countries.some((c) => c.code === "US" && c.count === 1));
  check("active keys carry 300s TTL",
    kv.ttls.get("stats:active:session-aaaa1111") === 300);
  check("no IP-like keys stored",
    ![...kv.store.keys()].some((k) => /\d+\.\d+\.\d+\.\d+/.test(k)));
}

// --- per-post read counts (views:<slug> from the view counter) ---
{
  const kv = mockKv();
  kv.store.set("views:chatgpt", "7");
  kv.store.set("views:guide-background-removers", "12");
  kv.store.set("views:canva", "0");
  const data = await bodyOf(await onRequestGet({
    request: new Request(BASE),
    env: { VIEWS: kv },
  }));
  check("posts sorted desc, zero-view excluded",
    data.posts.length === 2
    && data.posts[0].slug === "guide-background-removers"
    && data.posts[0].views === 12
    && data.posts[1].slug === "chatgpt" && data.posts[1].views === 7);
  check("totalPostViews sums post views", data.totalPostViews === 19,
    String(data.totalPostViews));
}

// --- errors ---
{
  const env = { VIEWS: mockKv() };
  let res = await onRequestPost({
    request: postRequest({ sid: "x", visit: true }),
    env,
  });
  check("POST invalid sid -> 400", res.status === 400);
  res = await onRequestPost({ request: postRequest("not json"), env });
  check("POST bad JSON -> 400", res.status === 400);
  res = await onRequestPost({
    request: postRequest({ sid: "session-cccc3333", visit: true },
      { Origin: "https://evil.example" }),
    env,
  });
  check("POST cross-origin -> 403", res.status === 403);
  res = await onRequestGet({ request: new Request(BASE), env: {} });
  check("GET without KV -> 503", res.status === 503);
  res = await onRequestOptions({ request: new Request(BASE, { method: "OPTIONS" }) });
  check("OPTIONS same-origin -> 204", res.status === 204);
  res = await onRequest();
  check("other methods -> 405", res.status === 405);
}

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
