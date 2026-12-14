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
  parseUserAgent,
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
  const puts = [];
  return {
    store,
    ttls,
    puts,
    async get(key) {
      return store.has(key) ? store.get(key) : null;
    },
    async put(key, value, options = {}) {
      puts.push(key);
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
  check("GET empty browsers/devices/os = [] + browserSince",
    Array.isArray(data.browsers) && data.browsers.length === 0
    && Array.isArray(data.devices) && data.devices.length === 0
    && Array.isArray(data.os) && data.os.length === 0
    && data.browserSince === "2026-12-13");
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

// --- browser / app / device / OS parsing ---
{
  const cases = [
    // [label, UA, browser, device, os]
    ["Chrome Android",
      "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
      "chrome", "mobile", "android"],
    ["Safari iPhone",
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
      "safari", "mobile", "ios"],
    ["Facebook in-app Android",
      "Mozilla/5.0 (Linux; Android 13; Pixel 7 Build/TQ3A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36 [FB_IAB/FB4A;FBAV/441.0.0.0.0;]",
      "facebook-app", "mobile", "android"],
    ["Instagram in-app iPhone",
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 324.0.0.0.0 (iPhone15,2; iOS 17_5; en_US)",
      "instagram-app", "mobile", "ios"],
    ["Messenger iOS",
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/MessengerForiOS;FBAV/441.0.0.0.0;]",
      "messenger", "mobile", "ios"],
    ["WhatsApp Android",
      "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 WhatsApp/2.24.0.0",
      "whatsapp", "mobile", "android"],
    ["Telegram Android",
      "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 Telegram-Android/10.0.0",
      "telegram", "mobile", "android"],
    ["TikTok Android",
      "Mozilla/5.0 (Linux; Android 13; SM-A536E) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 musical_ly_2024",
      "tiktok", "mobile", "android"],
    ["Edge desktop Windows",
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
      "edge", "desktop", "windows"],
    ["Firefox desktop Linux",
      "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
      "firefox", "desktop", "linux"],
    ["Samsung Internet",
      "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36",
      "samsung-internet", "mobile", "android"],
    ["Safari macOS",
      "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
      "safari", "desktop", "macos"],
    ["iPad Safari",
      "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
      "safari", "tablet", "ios"],
    ["unknown UA -> other buckets",
      "curl/8.0.0",
      "other-browser", "desktop", "other-os"],
    ["empty UA -> other buckets", "",
      "other-browser", "desktop", "other-os"],
  ];
  for (const [label, ua, browser, device, os] of cases) {
    const got = parseUserAgent(ua);
    check(`UA ${label}`,
      got.browser === browser && got.device === device && got.os === os,
      JSON.stringify(got));
  }
}

// --- browser aggregates counted on visit, not heartbeat ---
{
  const kv = mockKv();
  const env = { VIEWS: kv };
  const chromeUa = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36";
  await onRequestPost({
    request: postRequest({ sid: "session-dddd4444", visit: true },
      { "User-Agent": chromeUa }, { country: "BD" }),
    env,
  });
  await onRequestPost({
    request: postRequest({ sid: "session-dddd4444", visit: false },
      { "User-Agent": chromeUa }, { country: "BD" }),
    env,
  });
  const data = await bodyOf(await onRequestGet({
    request: new Request(BASE),
    env,
  }));
  check("browsers counted once (Chrome 1)",
    data.browsers.length === 1 && data.browsers[0].name === "Chrome"
    && data.browsers[0].count === 1, JSON.stringify(data.browsers));
  check("devices counted (Mobile 1)",
    data.devices.length === 1 && data.devices[0].name === "Mobile"
    && data.devices[0].count === 1);
  check("os counted (Android 1)",
    data.os.length === 1 && data.os[0].name === "Android"
    && data.os[0].count === 1);
  check("no raw UA stored in KV",
    ![...kv.store.keys(), ...kv.store.values()]
      .some((v) => v.includes("Mozilla")));
}

// --- aggregate storage: write budget + legacy migration + cache ---
{
  const kv = mockKv();
  const env = { VIEWS: kv };
  await onRequestPost({
    request: postRequest({ sid: "session-eeee5555", visit: true }, {}, { country: "BD" }),
    env,
  });
  check("counted visit = 2 KV writes (agg + active)",
    kv.puts.length === 2 && kv.puts.includes("stats:agg")
    && kv.puts.includes("stats:active:session-eeee5555"),
    kv.puts.join(","));
  kv.puts.length = 0;
  await onRequestPost({
    request: postRequest({ sid: "session-eeee5555", visit: false }, {}, { country: "BD" }),
    env,
  });
  check("heartbeat = 1 KV write (active only)",
    kv.puts.length === 1 && kv.puts[0] === "stats:active:session-eeee5555",
    kv.puts.join(","));
  const res = await onRequestGet({ request: new Request(BASE), env });
  check("GET is edge-cacheable for 60s",
    (res.headers.get("Cache-Control") || "").includes("s-maxage=60"),
    res.headers.get("Cache-Control") || "");
}
{
  // Legacy per-counter keys migrate into stats:agg with no loss.
  const kv = mockKv();
  const today = dhakaDate();
  kv.store.set("stats:total", "147");
  kv.store.set(`stats:day:${today}`, "95");
  kv.store.set("stats:country:CN", "84");
  kv.store.set("stats:country:BD", "36");
  kv.store.set("stats:browser:chrome", "109");
  kv.store.set("stats:browser:facebook-app", "13");
  kv.store.set("stats:device:desktop", "101");
  kv.store.set("stats:os:windows", "88");
  kv.store.set("views:chatgpt", "3");
  const env = { VIEWS: kv };
  const data = await bodyOf(await onRequestGet({
    request: new Request(BASE),
    env,
  }));
  check("migration preserves total/today",
    data.total === 147 && data.today === 95,
    `${data.total}/${data.today}`);
  check("migration preserves countries/browsers/devices/os",
    data.countries[0].code === "CN" && data.countries[0].count === 84
    && data.browsers[0].name === "Chrome" && data.browsers[0].count === 109
    && data.devices[0].count === 101 && data.os[0].count === 88);
  check("migration writes stats:agg once", kv.store.has("stats:agg"));
  check("migration keeps most-read posts",
    data.posts.length === 1 && data.totalPostViews === 3);
  // A visit after migration increments the aggregate, not legacy keys.
  await onRequestPost({
    request: postRequest({ sid: "session-ffff6666", visit: true }, {}, { country: "BD" }),
    env,
  });
  const after = await bodyOf(await onRequestGet({
    request: new Request(BASE),
    env,
  }));
  check("post-migration visit increments aggregate",
    after.total === 148 && after.today === 96
    && after.countries.find((c) => c.code === "BD").count === 37,
    `${after.total}/${after.today}`);
  check("legacy keys untouched after migration",
    kv.store.get("stats:total") === "147");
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
