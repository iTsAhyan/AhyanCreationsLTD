# ahyancreations.top — AI & Web Tools (static site foundation)

Fresh root site for https://ahyancreations.top, created anew at Ahyan's
instruction ("সবকিছু নতুন করে তৈরি করো", 2026-12-13). The old homepage is
not preserved in this build. **Nothing here is deployed yet** — pushing to
GitHub and connecting Cloudflare Pages are separate, later steps.

- **Domain:** https://ahyancreations.top
- **Stack:** Static HTML/CSS (no JS needed) + Python stdlib generator +
  GitHub + Cloudflare Pages
- **Category:** AI & Web Tools
- **Content:** 130 published SEO posts (750–1000 words each, 9 categories:
  100 single-tool reviews + 30 listicle/how-to guides in
  **Guides & How-Tos**),
  each as its own separate `.html` file in the repo root named from its
  full title (`<title-slug>.html`, e.g.
  `chatgpt-review-features-and-free-limits-explained.html`), served at
  the extensionless canonical
  `https://ahyancreations.top/chatgpt-review-features-and-free-limits-explained`
- **Monetization:** A-ADS & Adsterra display/native banners ONLY.
  No popunders, redirects, pop-ups or push ads — ever.

## Placement (resolved)

- **Root domain:** `origin: https://ahyancreations.top`, `base_path: /`
  in `config.json`. Canonical URLs, OpenGraph URLs, internal links,
  `robots.txt` and `sitemap.xml` all use the root.
- Deploying this build to the root **replaces** the previous homepage.
  That is Ahyan's stated decision; keep a backup of the old site outside
  this repo if it might ever be needed.
- `origin`/`base_path` remain configurable in `config.json` only so a
  future move stays a one-line change.

## Project structure

```
index.html                   ← generated home page (committed)
<title-slug>.html  (×130)    ← generated post pages, filename = slugified
                               full post title, one .html file per post
category/<category>.html (×9)← generated category pages
about-us.html, contact-us.html, privacy-policy.html,
terms-of-service.html        ← generated company pages (footer-linked,
                               in sitemap; contact form opens Gmail
                               compose to support@ahyancreations.top)
free-limits-index.html       ← generated dataset page (/free-limits-index):
                               100 tools' free limits in one filterable
                               table + free-limits-index.csv/.json downloads
visitors.html                ← generated statistics page (/visitors):
                               total/today/now visitors, most read posts,
                               browser/app + country + last-30-days charts (/api/visitors)
404.html, sitemap.xml, robots.txt, feed.xml, posts.json,
_headers, _redirects         ← generated site files (committed)
config.json                  ← origin + base_path + ad slots (edit this)
build.py                     ← generator (Python stdlib only)
assets/style.css             ← stylesheet source (hashed copy generated beside it)
assets/favicon.svg           ← site icon
content/posts/*.json         ← one JSON file per post (source of truth)
content/posts-index.json     ← generated inventory of every post (see below)
content-plan.md / .csv       ← 120-topic plan (keyword, slug, 3 internal links each)
scripts/make_content_plan.py ← regenerates the content plan
functions/api/views.js       ← real-time view counter (Pages Function, KV binding VIEWS)
functions/api/visitors.js    ← visitor statistics (Pages Function, same VIEWS KV)
content/thumbnails.json      ← external free-license thumbnail URL per post
                               (Pexels/Unsplash/Pixabay/Wikimedia; hotlinked,
                               verified; slug -> image_url/source_page/alt/credit)
scripts/test_views.mjs       ← node tests for the view counter (mock KV)
scripts/test_visitors.mjs    ← node tests for visitor statistics (mock KV)
scripts/check.py             ← validates root .html site (links, meta, structure)
scripts/seo_audit.py         ← full SEO audit of root site; writes SEO-AUDIT.md
SEO-AUDIT.md                 ← latest audit report + post-deploy checklist

The generated `.html` files live in the repo root and are committed, so
the repo deploys directly as a static site. Do not hand-edit them —
edit `content/posts/*.json` (or templates in `build.py`) and rebuild.
`build.py` only writes/removes files it manages (stale post/category
pages are tracked via the previous `content/posts-index.json`); it
never wipes the repo root.
```

## Build & check

```bash
python3 build.py            # regenerates root .html files + posts index
python3 scripts/check.py    # validates links/meta/structure; exit 1 on errors
python3 scripts/seo_audit.py  # SEO audit; writes SEO-AUDIT.md, exit 1 on failure
python3 -m http.server 8000   # optional local preview of the repo root
# python3 build.py --out preview   # optional throwaway preview directory
```

## Adding a post

1. Pick the next topic from `content-plan.md` (slug, target keyword and
   its 3 internal-link targets are already planned).
2. Copy an existing file in `content/posts/` to `content/posts/<slug>.json`.
3. Fill every field. The template enforces this exact structure:
   Intro → Key Features → How to Use → Free Limits → Pros/Cons →
   3 Free Alternatives table → Official Link (`rel="nofollow noopener"`,
   new tab) → Related Posts (exactly 3 internal links).
4. Verify facts, pricing and free limits on the tool's official site the
   day you write it — never copy limits from memory. Note the date.
5. Keep `status: "draft"` while writing (drafts render with `noindex`
   and are excluded from `sitemap.xml`). The build refuses to publish a
   post outside 750–1000 words, with other than 3 alternatives/related
   posts, with a duplicate title/meta, or linking to a post that does
   not exist yet — so write related posts in plan order, or temporarily
   point `related` at existing posts and fix it when the planned ones land.
6. Set `status: "published"`, rebuild, run the checker. The page
   filename/URL derive from the title, so changing a published title
   renames its page — add a 301 from the old title URL in that case.

**Guide posts** (`type: "guide"`, category `Guides & How-Tos`, slug
`guide-<short-id>`) use a listicle/how-to schema instead: `intro`,
`quick_picks`, `tools` (4–6 entries with name, optional internal
`slug` linking to that tool's review, official URL, `best_for`,
honest `free_limits`), `steps`, `choosing_tips`, explicit `faqs`
(exactly 3) and `related` (exactly 3). At least 3 recommended tools
must link to existing tool-guide pages. Titles are exact
Best/How-to titles (Ahyan's list); the filename is the slugified
full title as with every post.


## Posts index (JSON)

`python3 build.py` regenerates two identical inventories so it is always
clear exactly which posts exist and what type they are:

- `content/posts-index.json` — committed in the repo
- `posts.json` — public copy in the repo root, served at `/posts.json`

Each contains the generated date, origin, total/published/draft counts,
categories with counts, and a `posts[]` list (sorted by category, then
slug) with slug (internal ID), title, tool name, category,
`type` (`"tool-guide"` or `"guide"`), status, `file` (the title-named .html file),
extensionless path, canonical URL, meta description, word count,
official URL, related slugs, alternatives (names + slugs; guides list
their recommended `tools` instead) and
published/modified dates.

**Page names come from post titles** (Ahyan's instruction): the title
is slugified (lowercase, punctuation/dots removed, spaces to hyphens),
so "Beautiful.ai Review: Features and Free Limits Explained" becomes
`beautiful-ai-review-features-and-free-limits-explained.html`.
Canonicals, internal links, sitemap and feed use the **extensionless**
form (`/beautiful-ai-review-features-and-free-limits-explained`)
because Cloudflare Pages — the blueprint host — 301-redirects
`/page.html` to `/page` by default (official Serving Pages behaviour);
the extensionless URL is the one Pages serves with 200, so it is the
only correct canonical form, while the `.html` file stays in the repo.
Categories follow the same rule (`category/<category>.html` file at
`/category/<category>`). Old short-slug URLs (`/chatgpt` and
`/chatgpt/`) 301-redirect to the title URL via the generated
`_redirects` (209 rules: 100 tool posts × bare+slash + 9 category folder forms;
guides are new and need no old-slug redirect); no rule points extensionless → `.html`,
which would loop against Pages' own redirect.

## Free Limits Index

`/free-limits-index` is the site's linkable dataset: one row per
tool-guide (100 tools) with free-plan status (free plan / trial or
limited only / no free plan), a key-free-limits summary condensed from
that review's verified free-limits section, and watermark /
commercial-use flags only where the review states them ("Not stated"
otherwise — never guessed). The table filters by search text,
category and status in the browser and shows all rows without JS.
`free-limits-index.csv` and `free-limits-index.json` in the repo root
are the downloadable dataset; the page carries a copyable "Cite this
index" attribution snippet crediting Ahyan Creations LTD. Rows are
derived in `build.py` (`free_limits_rows`); tools with no permanent
free plan are listed in `FREE_PLAN_OVERRIDES` there — update that map
when a review's free-plan verdict changes, then rebuild.

## SEO features

Implemented legitimate on-page/technical SEO throughout:

- Unique title/meta/canonical per page; canonicals are self-referencing
- OpenGraph + Twitter `summary_large_image` cards with per-post thumbnail
  `og:image`/`twitter:image` (+ dimensions/alt), `og:locale`, article
  published/modified/section/author
- Meta robots `index,follow,max-image-preview:large,max-snippet:-1`
  (drafts and 404 stay `noindex`)
- JSON-LD structured data describing visible content only: `WebPage` +
  `Article` +
  `BreadcrumbList` + `FAQPage` on posts, `WebSite` + `Organization` on
  the home page (plus `HowTo` on How-to guides, steps matching the
  visible list exactly), `CollectionPage` + `BreadcrumbList` + `ItemList` on
  category pages. No fake ratings or reviews — ever.
- A visible 3-question FAQ on every post, generated from that post's own
  verified data, matching its `FAQPage` schema exactly
- Header/footer category navigation, breadcrumbs, exactly 3 related-post
  internal links per post, skip-to-content link, table captions; the audit
  also verifies no orphan posts (every post linked from its category page)
- `sitemap.xml` with `<lastmod>`, `robots.txt`, RSS at `/feed.xml`
  (130 items), favicon, theme-color
- Content-hashed CSS filename with 1-year immutable cache via the
  generated Cloudflare `_headers` file (plus security headers and
  `Cache-Control: no-store` for `/api/*`; deliberately no strict CSP,
  which would break future ad banner code)

**Honest ranking note:** nobody can guarantee a #1 search ranking. This
setup covers the on-page and technical factors under our control; ranking
also depends on competition, backlinks, indexing, content freshness and
user signals. See `SEO-AUDIT.md` for the audit results and the
post-deploy checklist (Search Console, PageSpeed, backlinks, CTR
monitoring, periodic free-limit refreshes, ad CLS watch).

## Real-time view counter

Every post/guide page shows a live view count in its byline
(eye icon + "N views"), served by the Cloudflare Pages Function in
`functions/api/views.js` backed by a Workers KV namespace bound as
**`VIEWS`**:

- `GET /api/views?slug=<post-slug>` → `{ "slug": ..., "views": n }`
- `POST /api/views` with JSON `{ "slug": ... }` → increments, returns the
  new total. The page script counts once per browser session per post
  (`sessionStorage` flag), then just reads the total on later views in
  the same session. Only the aggregate total per page is stored
  (KV key `views:<slug>`); no personal data is recorded — see the
  Privacy Policy page.
- If the Function or KV binding is unavailable (local preview, binding
  not set up yet), the counter stays invisible. A number is never
  hard-coded or invented.
- KV is eventually consistent and increments are read-modify-write, so
  simultaneous views in different regions can occasionally lose a count.
  Fine for a display counter; not billing-grade.
- Tests: `node scripts/test_views.mjs` (mock KV; covers increment,
  invalid slug, missing binding, cross-origin rejection).

**One-time setup Ahyan does in Cloudflare (after the Pages project
exists):**

1. Cloudflare dashboard → **Workers & Pages** → **KV** → **Create a
   namespace**, name it e.g. `ahyancreations-views`.
2. Open the **Pages project** for this site → **Settings** →
   **Bindings** (Functions → KV namespace bindings) → **Add binding**:
   variable name exactly **`VIEWS`**, KV namespace
   `ahyancreations-views`. Add it for Production (and Preview if you
   want counts there too — they would share the same namespace).
3. **Redeploy** the Pages project (Deployments → Retry deployment, or
   push any commit) so the Function picks up the binding.
4. Open any post on the live site: the byline should show the eye icon
   and a count that rises once per browser session.

Until step 2 is done the site works normally and simply shows no count.

Free-tier note: Workers KV free plan allows 1,000 writes/day site-wide
(100,000 reads/day), resetting 00:00 UTC, max 1 write/sec to the same
key. Beyond that the counter endpoint returns 503 and pages simply keep
the count hidden for that view. Workers Paid ($5/mo) raises writes to
1M/month if traffic outgrows the free tier.

## Visitor statistics (/visitors)

A public page at `/visitors` (linked from the header Menu and the
footer Explore column) shows Total Visitors, Today Visitors, Now
Visitors (active in the last 5 minutes), a Most Read Posts list
(every post's read count, top 20 with a show-all toggle and search),
a Browsers & Apps breakdown (browser/in-app app, device type and OS,
with counts and percentages), a visitors-by-country chart and a
last-30-days daily chart, drawn with inline SVG/CSS only (no
chart library). Counting starts at launch, **13 December 2026** —
there is no historical data before that, and the page says so.

- Every page carries a tiny beacon: once per browser session it counts
  one visitor (`sessionStorage` flag + random anonymous session id),
  then heartbeats every 240s while the page is visible.
- `POST /api/visitors` `{ "sid": "...", "visit": true|false }` counts
  (visit) or refreshes the active marker (heartbeat);
  `GET /api/visitors` returns `{ total, today, now, countries, days,
  posts, totalPostViews, browsers, devices, os, browserSince, since,
  timezone }`, where `posts` is
  `[{ slug, views }]` read from the view counter's `views:<slug>`
  keys (only posts read at least once; the page fills in 0 for the
  rest from its embedded post list). Today/daily buckets use the **Asia/Dhaka** date;
  country comes from Cloudflare request metadata
  (`request.cf.country` / `CF-IPCountry`), stored only as an aggregate
  per-country counter. Browser/app (Chrome, Safari, Facebook app,
  Instagram, Messenger, WhatsApp, Telegram, TikTok, ...), device type
  (Mobile/Desktop/Tablet) and OS are parsed server-side from the
  User-Agent header into fixed aggregate categories — the raw
  user-agent string is never stored. That breakdown counts from
  13 December 2026; visitors counted before it existed are not in it,
  and the page says so (percentages are of visitors counted with
  browser data). No IP address or personal data is stored; the
  active marker (`stats:active:<sid>`) expires after 5 minutes.
- KV keys (same `VIEWS` binding, no extra setup): one aggregate
  JSON key `stats:agg` (`{ total, days, countries, browsers,
  devices, os }`), `stats:active:<sid>`, plus the view counter's
  `views:<slug>` read counts. Legacy per-counter keys
  (`stats:total`, `stats:day:*`, `stats:country:*`,
  `stats:browser:*`, `stats:device:*`, `stats:os:*`) are migrated
  into `stats:agg` once on first use and then ignored. A counted
  visit costs 2 KV writes (aggregate + active marker), heartbeats
  run every 240s, and `GET /api/visitors` is edge-cached for 300s —
  all to stay inside the KV free tier (1,000 writes + 1,000 lists
  per day). Increments are read-modify-write on
  eventually-consistent KV, so simultaneous visitors can
  occasionally lose a count — fine for public display statistics,
  not billing-grade.
- If the API is unavailable the page shows an honest error message
  instead of invented numbers. Tests: `node scripts/test_visitors.mjs`.

## Post thumbnails (external image links)

Every post has a thumbnail image specific to its title/topic, hotlinked
from a free-license host — no image files are stored in this repo. The
mapping lives in `content/thumbnails.json` (slug → `image_url`,
`source_page`, `alt`, `credit`, dimensions; `_default` is the
home/company social image). Sources are restricted to
`images.pexels.com`, `images.unsplash.com`, `cdn.pixabay.com` and
`upload.wikimedia.org` (Wikimedia Commons CC/PD only); every URL was
verified to load hotlinked with a cross-origin referer before being
recorded, and each post's image is unique. Thumbnails appear as the
article hero (with a Photo credit line linking the source page), on
home/category/related cards (lazy-loaded), and in `og:image` /
`twitter:image`, Article JSON-LD, sitemap `image:image` entries, RSS
`media:content` and `posts.json`. If a remote image ever fails, the
hero/card image hides itself gracefully. Caveat: hotlinking depends on
the source host staying up and keeping its licence terms; the credit +
source page in `thumbnails.json` is the provenance record if an image
ever needs replacing.

## Ads (A-ADS / Adsterra)

**Ads are enabled with two providers** (both recorded in `config.json`
under `ads.providers`), display/native banners only, every slot with a
tasteful Advertisement label, reserved height and phone-safe
`max-width:100%` / `overflow:hidden` wrappers:

- **A-ADS** Adaptive unit `2465380` (domain ahyancreations.top,
  Gambling + NSFW blocked): header and footer slots on every page,
  plus the native slot inside post/guide pages. Unique wrapper ids
  per slot.
- **Adsterra** website `6275534` (Approved, adult ads off):
  Native Banner unit `32828572` in post/guide content; Banner
  `728x90` unit `32828574` on the homepage below the hero; Banner
  `300x250` unit `32828573` on post/guide pages before Related Posts.
  Adsterra banner code uses the `atOptions` page global, so at most
  ONE banner unit runs per page (728x90 home OR 300x250 posts) and
  the global can never collide.

Never paste popunder, social bar, direct link, redirect, pop-up or
push-notification code, and never invent unit IDs. `scripts/check.py`
and `scripts/seo_audit.py` fail if banned ad patterns appear, if a
page carries more than one `atOptions` banner, or if either provider's
units go missing from their slots.

## Deploying to Cloudflare Pages

1. Push this folder to the GitHub repo (`iTsAhyan/AhyanCreationsLTD`).
2. In Cloudflare Pages, connect the repo with:
- **Build command:** none needed (the generated `.html` files are
     committed in the repo root). Optionally `python3 build.py` to
     regenerate them on each deploy.
   - **Build output directory:** `/` (repo root)
   - No framework preset, no environment variables needed.

   **Why canonicals are extensionless:** Cloudflare Pages redirects
   `/page.html` to the extensionless `/page` by default (official
   Serving Pages behaviour). The `.html` files live in the repo with
   title-derived names; Pages serves each at its clean title URL, and
   canonicals/sitemap/feed/internal links all use that clean form, so
   no declared URL is a redirect. After deploy, spot-check that a
   title URL returns 200, its `.html` form 301s to it, and an old
   short slug (e.g. `/chatgpt`) 301s to the title URL.
3. Attach the root domain `ahyancreations.top` to this Pages project in
   Cloudflare. This replaces the previous homepage at the root.
4. After deploy, verify the domain in Google Search Console and submit
   `https://ahyancreations.top/sitemap.xml` (146 URLs: home + 9
   categories + 130 posts + 4 company pages + Free Limits Index +
   Visitors, each with `<lastmod>`).

## Credit and contact

All content on ahyancreations.top is credited to **Ahyan** and
**Ahyan Creations LTD**: every post carries the byline "By Ahyan ·
Ahyan Creations LTD", Article structured data names Ahyan as author
and Ahyan Creations LTD as publisher, the home-page Organization
schema names Ahyan as founder, and every footer carries the copyright
line. Contact: support@ahyancreations.top — the Contact Us page form
(Subject + Message, Send Message button) opens the visitor's Gmail
compose window pre-addressed to that inbox; the static site itself
collects and stores nothing.

## What Ahyan must supply

- [x] A-ADS display banner unit 2465380 installed and enabled
- [x] Adsterra Native 32828572 + Banner 728x90 32828574 + Banner 300x250 32828573 installed and enabled (website 6275534)
- [ ] Cloudflare Pages connection to the GitHub repo + domain routing
- [ ] KV namespace + `VIEWS` binding for the view counter (steps above)
- [ ] Go-ahead to deploy to the live root domain (replaces old homepage)
- [ ] Approval of each post's facts/free limits before it is published

## Performance notes

Premium editorial design in one stylesheet (~33 KB, content-hashed copy in
`assets/`): navy/indigo brand identity with logo lockup, sticky blurred
header with the site logo on the left and a Menu Bar on the right
(native `<details>` dropdown — all 9 categories with counts, About Us,
Privacy Policy, Terms and Conditions, Contact Us; Esc/click-outside
close, links reachable without JS), hero homepage with a glass search
card — the only element on top, per Ahyan (live search over all 130
posts — title, tool name, category and the tools named inside each
post, relevance-ranked, `?q=` deep links + SearchAction schema; no
category showcase or filter pills on the homepage, categories live in
the header Menu and Footer), then an "All guides &
reviews" grid carrying every published post in the HTML (guides first,
then reviews by category) shown 10 at a time with Load More / Previous
pagination that also applies to filtered results (thumbnails
lazy-loaded, first page eager; without JS all 130 stay visible). Card
grids are 1 column phone / 2 tablet / 3 desktop; readable article
column with byline, numbered sections, pros/cons cards, comparison
tables and FAQ cards; premium multi-column footer (brand + stats,
categories with counts, popular guides, company, explore, support
email, copyright/founder credit). System fonts, no JavaScript except
the tiny inline menu script, view-counter script on article pages and
the homepage search/filter/pager script, zero
external assets, semantic HTML, responsive tables, dark-mode support
(`prefers-color-scheme`), AA contrast, 44px touch targets and
reduced-motion respect. That covers the basics for a 95+ mobile PageSpeed
score; re-measure after ads are enabled, since third-party banner code is
the usual score killer.
