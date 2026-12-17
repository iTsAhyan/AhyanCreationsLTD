# SEO Audit — Ahyan Creations (ahyancreations.top)

- **Date:** 2026-12-17
- **Origin:** https://ahyancreations.top
- **Result:** PASS — 0 error(s), 1 warning(s)
- **Posts checked:** 160 published
- **HTML pages in repo root:** 177
- **Sitemap URLs:** 176
- **Feed items:** 160
- **Structure:** every post is a separate committed .html file in the repo root named from its full title (`<title-slug>.html`, e.g. `chatgpt-review-features-and-free-limits-explained.html`), served by Cloudflare Pages at the extensionless canonical `https://ahyancreations.top/<title-slug>` (100 tool-guide reviews + 40 Guides & How-Tos listicle/how-to guides, HowTo schema on the How-to guides); categories are `category/<category>.html` files at `/category/<category>`; home is `index.html` at `/`; company pages `about-us.html`, `contact-us.html` (Gmail compose form to support@ahyancreations.top), `privacy-policy.html` and `terms-of-service.html` are linked from every footer and in the sitemap (156 URLs, including the /visitors statistics page). All content is credited to Ahyan / Ahyan Creations LTD (byline, Article Person author, footer copyright).

## Check summary

| Check | Passed | Total | Result |
| --- | ---: | ---: | --- |
| Post page exists (title-named file) | 160 | 160 | PASS |
| Page filename from full title | 160 | 160 | PASS |
| Exactly one H1 (= title) | 160 | 160 | PASS |
| Canonical self-referencing (extensionless) | 160 | 160 | PASS |
| Meta description 100-170 chars | 160 | 160 | PASS |
| OpenGraph meta | 160 | 160 | PASS |
| Twitter meta | 160 | 160 | PASS |
| Meta robots index,follow | 160 | 160 | PASS |
| JSON-LD WebPage+Article+BreadcrumbList+FAQPage | 160 | 160 | PASS |
| JSON-LD URLs extensionless | 160 | 160 | PASS |
| Internal links extensionless, no old slugs | 160 | 160 | PASS |
| FAQ visible in HTML | 160 | 160 | PASS |
| Exactly 3 related links resolving | 160 | 160 | PASS |
| Alternatives/comparison table (caption + rows) | 160 | 160 | PASS |
| Official link rel=nofollow | 160 | 160 | PASS |
| Visible publish date | 160 | 160 | PASS |
| Byline + author credit (Ahyan / Ahyan Creations LTD) | 160 | 160 | PASS |
| Header menu (9 categories + About/Privacy/Terms/Contact) | 160 | 160 | PASS |
| Footer company links + copyright credit | 160 | 160 | PASS |
| Real-time view counter (placeholder + script, no fake count) | 160 | 160 | PASS |
| Thumbnail hero image + og:image/twitter:image | 160 | 160 | PASS |
| Word count 750-1000 | 160 | 160 | PASS |
| Guide internal links >= 3 (tools + related) | 60 | 60 | PASS |
| HowTo schema on How-to guides | 10 | 10 | PASS |
| Titles unique across site | 1 | 1 | PASS |
| Meta descriptions unique across site | 1 | 1 | PASS |
| Canonicals unique across site | 1 | 1 | PASS |
| Home JSON-LD WebSite+Organization | 1 | 1 | PASS |
| Organization founder + contact email | 1 | 1 | PASS |
| Homepage all posts + search/pager (no category filter) + SearchAction | 1 | 1 | PASS |
| Company pages (About/Contact/Privacy/Terms) | 4 | 4 | PASS |
| Contact form opens Gmail compose (Subject/Message/Send) | 1 | 1 | PASS |
| Category JSON-LD CollectionPage+BreadcrumbList+ItemList | 9 | 9 | PASS |
| Free Limits Index page + dataset | 1 | 1 | PASS |
| Visitors statistics page + API | 1 | 1 | PASS |
| Sitemap exact URL set | 1 | 1 | PASS |
| Sitemap lastmod on every URL | 176 | 176 | PASS |
| robots.txt Sitemap line | 1 | 1 | PASS |
| posts.json counts | 1 | 1 | PASS |
| posts.json entries match content | 160 | 160 | PASS |
| content/posts-index.json matches posts.json | 1 | 1 | PASS |
| feed.xml links extensionless title URLs | 1 | 1 | PASS |
| feed.xml items | 1 | 1 | PASS |
| _headers exists | 1 | 1 | PASS |
| _redirects old short slugs -> title URLs (no loop rules) | 1 | 1 | PASS |
| assets/favicon.svg exists | 1 | 1 | PASS |
| View counter Pages Function (KV binding VIEWS) | 1 | 1 | PASS |
| Privacy Policy discloses aggregate view counting | 1 | 1 | PASS |
| thumbnails.json covers all posts (free-license hosts, unique) | 1 | 1 | PASS |
| Sitemap image:image entries (one per post) | 1 | 1 | PASS |
| feed.xml media:content thumbnails | 1 | 1 | PASS |
| No orphan posts (linked from category page) | 160 | 160 | PASS |
| A-ADS unit iframe on homepage (no placeholder boxes) | 1 | 1 | PASS |
| Adsterra 728x90 banner on homepage (only atOptions unit) | 1 | 1 | PASS |
| A-ADS header/native/footer + Adsterra Native/300x250 on sample post | 1 | 1 | PASS |
| No popunder/redirect patterns | 183 | 183 | PASS |
| No AI-authorship credit (Ahyan / Ahyan Creations LTD) | 184 | 184 | PASS |
| At most one Adsterra atOptions banner per page | 183 | 183 | PASS |

## Failures

None. Every check passed.
## Warnings

- sitemap.xml: lastmod value(s) ['2026-12-17'] differ from 2026-12-17

## Honest note on rankings

No one can guarantee a #1 ranking on Google or any other search engine. What is implemented here is the legitimate on-page and technical SEO within the site owner's control: unique titles and meta descriptions, self-referencing canonicals, OpenGraph/Twitter cards, Article/BreadcrumbList/FAQPage structured data with the FAQ visible on the page, internal linking, a sitemap with lastmod dates, robots.txt, an RSS feed, fast static pages and clean URLs. Actual ranking also depends on factors outside this codebase: the strength of competing pages, backlinks from other sites, whether Search Console has indexed the pages, how fresh and accurate the content stays (especially free-limit facts), and user signals such as click-through rate and engagement. Treat a passing audit as "the technical foundation is correct", not as a promise of position.

## Post-deploy checklist

- [ ] Verify the domain in Google Search Console (and Bing Webmaster Tools) and submit `https://ahyancreations.top/sitemap.xml`.
- [ ] Run PageSpeed Insights on the home page and a few post pages; fix any Core Web Vitals regressions.
- [ ] Earn backlinks: share guides where they genuinely help (communities, directories, guest posts) — no link schemes.
- [ ] Update/refresh free-limit facts periodically; tool pricing and free tiers change often, and stale facts hurt trust and rankings.
- [ ] Monitor impressions, CTR and queries in Search Console; rewrite titles/meta descriptions that get impressions but few clicks.
- [x] A-ADS + Adsterra display/native banners enabled with reserved slot space; keep watching ad placement for layout shift (CLS) and never add popunder/social-bar/direct-link formats.
- [ ] Cloudflare Pages settings: no build command needed (generated .html files are committed in the repo root), build output directory `/` (repo root). Pages redirects `/page.html` to the extensionless `/page` by default (official Serving Pages behaviour), which is exactly why canonicals, sitemap, feed and internal links here are extensionless while the files on disk keep their .html names. After deploy, spot-check that a title URL returns 200 and its .html form 301s to it, and that an old short slug (e.g. `/chatgpt`) 301s to the title URL.
- [ ] Check the canonical/domain redirect: www vs apex must resolve to one host (`https://ahyancreations.top`) with a permanent redirect, matching the canonical tags.
- [ ] `feed.xml` and `posts.json` are informational only — submit them nowhere; the sitemap is the one file search engines need.
