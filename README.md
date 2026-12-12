# ahyancreations.top — AI & Web Tools (static site foundation)

Fresh root site for https://ahyancreations.top, created anew at Ahyan's
instruction ("সবকিছু নতুন করে তৈরি করো", 2026-12-13). The old homepage is
not preserved in this build. **Nothing here is deployed yet** — pushing to
GitHub and connecting Cloudflare Pages are separate, later steps.

- **Domain:** https://ahyancreations.top
- **Stack:** Static HTML/CSS (no JS needed) + Python stdlib generator +
  GitHub + Cloudflare Pages
- **Category:** AI & Web Tools
- **Goal:** 100 SEO posts, 750–1000 words each, before sitemap submission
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
config.json                  ← origin + base_path + ad slots (edit this)
build.py                     ← generator (Python stdlib only)
assets/style.css             ← one small stylesheet, system fonts
content/posts/*.json         ← one JSON file per post
content-plan.md / .csv       ← 100-topic plan (keyword, slug, 3 internal links each)
scripts/make_content_plan.py ← regenerates the content plan
scripts/check.py             ← validates dist/ (links, meta, structure, word counts)
dist/                        ← generated site (git-ignored, do not edit)
```

## Build & check

```bash
python3 build.py            # renders dist/, prints a word-count report
python3 scripts/check.py    # validates links/meta/structure; exit 1 on errors
python3 -m http.server -d dist 8000   # optional local preview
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
6. Set `status: "published"`, rebuild, run the checker.

The 4 posts currently in `content/posts/` (ChatGPT, Perplexity AI,
Canva, remove.bg) are **draft samples** with generic placeholder text to
prove the pipeline. Rewrite them fully before publishing.

## Ads (A-ADS / Adsterra)

Slots exist in the header, inside post content, as a native slot, and in
the footer. They are **disabled by default** and render as inert
"Advertisement" placeholders. To enable, Ahyan must supply real unit
codes from his own A-ADS/Adsterra accounts, paste the display/native
banner HTML into `config.json` under `ads`, and set `ads.enabled: true`.
Never paste popunder, redirect, pop-up or push-notification code, and
never invent unit IDs. `scripts/check.py` fails the build if banned ad
patterns appear in the output.

## Deploying to Cloudflare Pages

1. Push this folder to the GitHub repo (`iTsAhyan/AhyanCreationsLTD`).
2. In Cloudflare Pages, connect the repo with:
   - **Build command:** `python3 build.py`
   - **Build output directory:** `dist`
   - No framework preset, no environment variables needed.
3. Attach the root domain `ahyancreations.top` to this Pages project in
   Cloudflare. This replaces the previous homepage at the root.
4. Only after **100 posts are live**, submit `sitemap.xml` in Google
   Search Console. The sitemap is generated on every build, but
   submitting it early is against the blueprint.

## What Ahyan must supply

- [ ] A-ADS and/or Adsterra display/native banner unit codes (his accounts)
- [ ] Cloudflare Pages connection to the GitHub repo + domain routing
- [ ] Go-ahead to deploy to the live root domain (replaces old homepage)
- [ ] Approval of each post's facts/free limits before it is published

## Performance notes

One ~2.4 KB stylesheet, system fonts, zero JavaScript, zero external
assets, semantic HTML, responsive tables and dark-mode support. That
covers the basics for a 95+ mobile PageSpeed score; re-measure after ads
are enabled, since third-party banner code is the usual score killer.
