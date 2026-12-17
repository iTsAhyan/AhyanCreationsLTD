#!/usr/bin/env python3
"""Validate the built .html site in the repo root.

Every post is a separate committed .html file named from its full
title (<title-slug>.html); canonical/internal URLs are extensionless
because Cloudflare Pages redirects /page.html to /page.

Checks: title-named HTML exists; every internal link is extensionless
(never .html, never an old short slug) and resolves to a file in the
output; title/meta description/canonical/OpenGraph present and unique,
canonicals extensionless and self-referencing; post pages carry the
required sections, a 3-row alternatives table, a nofollow official
link and exactly 3 related-post links to the title URLs; drafts are
noindex and absent from sitemap.xml; word counts against the 750-1000
target (published posts must be in range, drafts only warn); no popunder
or redirect ad code anywhere.

Run after build.py:  python3 scripts/check.py [--out .]
"""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build import (AUTHOR, COMPANY_PAGES, FREE_LIMITS_SLUG, ORGANIZATION,
                   VISITORS_SLUG,  # noqa: E402
                   SUPPORT_EMAIL, Site, free_limits_rows, load_posts, post_file,
                   post_type, title_slug, word_count, WORD_TARGET)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.metas = {}
        self.canonical = None
        self.links = []          # (href, rel)
        self.related_links = set()
        self._in_related = False
        self.alt_rows = 0
        self._in_alt_table = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.metas[key] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "section" and a.get("aria-labelledby") == "related":
            self._in_related = True
        elif tag == "section" and a.get("aria-labelledby") in ("alternatives", "comparison"):
            self._in_alt_table = True
        elif tag == "tr" and self._in_alt_table:
            self.alt_rows += 1
        elif tag == "a" and a.get("href"):
            self.links.append((a["href"], a.get("rel", "")))
            if self._in_related and "/category/" not in a["href"]:
                # card title link only; category text is not a link in cards
                self.related_links.add(a["href"])  # card image + title link = one related post

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "section":
            self._in_related = False
            self._in_alt_table = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def resolve(out, base_path, href):
    """Map an internal href to a file inside out/, or None if external."""
    if href.startswith(("http://", "https://", "mailto:", "#")):
        return None
    path = href.split("#")[0].split("?")[0]
    if base_path != "/" and path.startswith(base_path):
        path = "/" + path[len(base_path):]
    rel = path.lstrip("/")
    if rel == "":
        return out / "index.html"
    if "." not in rel.rsplit("/", 1)[-1]:
        # Extensionless clean URL -> the committed .html file Pages
        # serves there (post title page or category page).
        return out / (rel + ".html")
    return out / rel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    out = (ROOT / args.out).resolve()
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    base_path = config.get("base_path", "/")
    if not base_path.endswith("/"):
        base_path += "/"
    posts = load_posts()
    errors, warnings = [], []

    if not (out / "index.html").exists():
        print(f"ERROR {out}/index.html missing — run python3 build.py first")
        return 1

    pages = {}
    html_files = sorted(out.glob("*.html")) + \
        sorted((out / "category").glob("*.html")) \
        if (out / "category").is_dir() else sorted(out.glob("*.html"))
    for html_file in html_files:
        page = Page()
        page.feed(html_file.read_text(encoding="utf-8"))
        pages[html_file] = page
        label = str(html_file.relative_to(out))
        if not page.title.strip():
            errors.append(f"{label}: missing <title>")
        if not page.metas.get("description"):
            errors.append(f"{label}: missing meta description")
        if not page.canonical:
            errors.append(f"{label}: missing canonical link")
        elif not page.canonical.startswith(config["origin"].rstrip("/") + base_path):
            errors.append(f"{label}: canonical {page.canonical} does not match "
                          f"configured origin+base_path")
        elif page.canonical.endswith(".html"):
            errors.append(f"{label}: canonical {page.canonical} must be "
                          f"extensionless (Cloudflare Pages redirects "
                          f".html to the clean URL)")
        for prop in ("og:title", "og:description", "og:url"):
            if not page.metas.get(prop):
                errors.append(f"{label}: missing {prop}")
        raw_page = html_file.read_text(encoding="utf-8")
        href_set = {href for href, _r in page.links}
        for company in COMPANY_PAGES:
            if f"{base_path}{company['slug']}" not in href_set:
                errors.append(f"{label}: footer link to "
                              f"/{company['slug']} missing")
        for extra in ("sitemap.xml", "feed.xml", "posts.json",
                      FREE_LIMITS_SLUG, VISITORS_SLUG):
            if f"{base_path}{extra}" not in href_set:
                errors.append(f"{label}: footer link to /{extra} missing")
        # Header Menu Bar: logo left, Menu right with 9 categories +
        # About/Privacy/Terms and Conditions/Contact on every page.
        for needle, what in (
                ('class="site-menu"', "header menu"),
                ('aria-controls="site-menu-panel"', "menu button"),
                ('id="site-menu-panel"', "menu panel"),
                (">Menu</span>", "Menu label"),
                (">About Us</span>", "menu About Us"),
                (">Privacy Policy</span>", "menu Privacy Policy"),
                (">Terms and Conditions</span>", "menu Terms and Conditions"),
                (">Visitors</span>", "menu Visitors"),
                (">Contact Us</span>", "menu Contact Us")):
            if needle not in raw_page:
                errors.append(f"{label}: {what} missing")
        menu_cats = raw_page.count('class="menu-link" href="'
                                   f'{base_path}category/')
        if menu_cats != 9:
            errors.append(f"{label}: {menu_cats} menu category links, "
                          f"expected 9")
        if f"{base_path}api/visitors" not in raw_page or \
                "visitor-counted" not in raw_page:
            errors.append(f"{label}: visitor beacon missing")
        if f"© 2026 {ORGANIZATION}. All rights reserved." not in raw_page:
            errors.append(f"{label}: copyright credit missing")
        if f"Founded by {AUTHOR}" not in raw_page:
            errors.append(f"{label}: founder credit missing")
        if page.metas.get("author") != AUTHOR:
            errors.append(f"{label}: meta author must be {AUTHOR}")
        for href, _rel in page.links:
            if href.startswith("/") and href.split("#")[0].endswith(".html"):
                errors.append(f"{label}: internal link {href} must be "
                              f"extensionless, not .html")
            target = resolve(out, base_path, href)
            if target is not None and not target.exists():
                errors.append(f"{label}: internal link {href} -> missing {target}")

    titles = [p.title for p in pages.values()]
    if len(titles) != len(set(titles)):
        errors.append("Duplicate <title> values across pages")
    metas = [p.metas.get("description") for p in pages.values()]
    if len(metas) != len(set(metas)):
        errors.append("Duplicate meta descriptions across pages")

    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8") \
        if (out / "sitemap.xml").exists() else ""
    if not sitemap:
        errors.append("sitemap.xml missing")
    if not (out / "robots.txt").exists():
        errors.append("robots.txt missing")
    if not (out / "_redirects").exists():
        errors.append("_redirects missing")

    for company in COMPANY_PAGES:
        page_file = out / f"{company['slug']}.html"
        if not page_file.exists():
            errors.append(f"company page {company['slug']}.html missing")
            continue
        page = pages[page_file]
        expected = f"{config['origin'].rstrip('/')}{base_path}{company['slug']}"
        if page.canonical != expected:
            errors.append(f"{company['slug']}: canonical {page.canonical} "
                          f"!= {expected}")
        raw = page_file.read_text(encoding="utf-8")
        if raw.count("<h1>") != 1 or f"<h1>{company['title']}</h1>" not in raw:
            errors.append(f"{company['slug']}: exactly one H1 "
                          f"'{company['title']}' required")
        if f'"{company["schema_type"]}"' not in raw \
                or '"BreadcrumbList"' not in raw:
            errors.append(f"{company['slug']}: {company['schema_type']} + "
                          f"BreadcrumbList JSON-LD required")
        if "index" not in page.metas.get("robots", ""):
            errors.append(f"{company['slug']}: must be indexable")
        if f"/{company['slug']}</loc>" not in sitemap:
            errors.append(f"{company['slug']}: missing from sitemap.xml")
    contact_raw = (out / "contact-us.html").read_text(encoding="utf-8") \
        if (out / "contact-us.html").exists() else ""
    for needle in ('action="https://mail.google.com/mail/"', 'method="get"',
                   'name="view" value="cm"', 'name="fs" value="1"',
                   f'name="to" value="{SUPPORT_EMAIL}"',
                   'for="contact-subject">Subject</label>',
                   'id="contact-subject" name="su" type="text" required',
                   'for="contact-message">Message</label>',
                   'id="contact-message" name="body"',
                   "required", ">Send Message</button>",
                   f'href="mailto:{SUPPORT_EMAIL}"'):
        if needle not in contact_raw:
            errors.append(f"contact-us: form element missing: {needle}")

    by_slug = {p["slug"]: p for p in posts}
    origin = config["origin"].rstrip("/")
    lo, hi = WORD_TARGET
    print("Word-count report (target 750-1000):")
    for post in posts:
        count = word_count(post)
        flag = "OK " if lo <= count <= hi else "OUT"
        print(f"  [{flag}] {post['slug']:<40} {count:>5} words  [{post['status']}]")
        if not (lo <= count <= hi):
            msg = f"{post['slug']}: {count} words, target {lo}-{hi}"
            (errors if post["status"] == "published" else warnings).append(msg)

        page_file = out / post_file(post)
        if not page_file.exists():
            errors.append(f"{post['slug']}: title-named page "
                          f"{post_file(post)} missing")
            continue
        page = pages[page_file]
        expected_canonical = f"{origin}{base_path}{title_slug(post)}"
        if page.canonical != expected_canonical:
            errors.append(f"{post['slug']}: canonical {page.canonical} "
                          f"!= {expected_canonical}")
        raw = page_file.read_text(encoding="utf-8")
        if f"By {AUTHOR} · {ORGANIZATION}" not in raw:
            errors.append(f"{post['slug']}: byline credit missing")
        if (f'data-view-count data-slug="{post["slug"]}"' not in raw
                or "<span data-view-number></span> views" not in raw
                or f"{base_path}api/views" not in raw
                or "sessionStorage" not in raw):
            errors.append(f"{post['slug']}: view-counter placeholder/"
                          f"script missing or count hard-coded")
        if 'class="post-hero"' not in raw or not page.metas.get("og:image"):
            errors.append(f"{post['slug']}: thumbnail hero image or "
                          f"og:image missing")
        if f'"author": {{"@type": "Person", "name": "{AUTHOR}"}}' not in raw:
            errors.append(f"{post['slug']}: Article author must be "
                          f"Person {AUTHOR}")
        if post_type(post) == "guide":
            for section in ("Introduction", "Quick Picks", "Recommended Tools",
                            "Comparison Table", "Choosing Tips",
                            "Frequently Asked Questions", "Related Posts"):
                if section not in raw:
                    errors.append(f"{post['slug']}: missing section '{section}'")
            if page.alt_rows != len(post["tools"]) + 1:
                errors.append(f"{post['slug']}: comparison table has "
                              f"{page.alt_rows - 1} data rows, "
                              f"expected {len(post['tools'])}")
            for tool in post["tools"]:
                rels = [rel for href, rel in page.links
                        if href == tool["official_url"]]
                if not rels or not any("nofollow" in r for r in rels):
                    errors.append(f"{post['slug']}: official link for "
                                  f"{tool['name']} missing rel=nofollow")
            hrefs_all = {href for href, _rel in page.links}
            linked = [t for t in post["tools"] if t.get("slug")
                      and f"{base_path}{title_slug(by_slug[t['slug']])}" in hrefs_all]
            if len(linked) + len(post.get("related", [])) < 3:
                errors.append(f"{post['slug']}: only {len(linked)} internal "
                              f"tool-guide links, expected at least 3")
        else:
            for section in ("Introduction", "Key Features", "How to Use", "Free Limits",
                            "Pros and Cons", "Free Alternatives", "Official Link",
                            "Related Posts"):
                if section not in raw:
                    errors.append(f"{post['slug']}: missing section '{section}'")
            if page.alt_rows != 4:  # header row + exactly 3 alternatives
                errors.append(f"{post['slug']}: alternatives table has "
                              f"{page.alt_rows - 1} data rows, expected 3")
            official = [rel for href, rel in page.links if href == post["official_url"]]
            if not official or "nofollow" not in official[0]:
                errors.append(f"{post['slug']}: official link missing rel=nofollow")
        if len(page.related_links) != 3:
            errors.append(f"{post['slug']}: {len(page.related_links)} related-post "
                          f"links, expected exactly 3")
        hrefs = {href for href, _rel in page.links}
        for rel_slug in post["related"]:
            expected_href = f"{base_path}{title_slug(by_slug[rel_slug])}"
            if expected_href not in hrefs:
                errors.append(f"{post['slug']}: related link "
                              f"{expected_href} missing")
        for old_href in ((f"{base_path}{post['slug']}",
                         f"{base_path}{post['slug']}/",
                         f"{base_path}{post['slug']}.html")
                         if post_type(post) != "guide" else ()):
            if old_href in hrefs:
                errors.append(f"{post['slug']}: stale old-slug link "
                              f"{old_href} still present")
        in_sitemap = f"/{title_slug(post)}</loc>" in sitemap
        if post["status"] == "draft":
            if in_sitemap:
                errors.append(f"{post['slug']}: draft must not be in sitemap.xml")
            if "noindex" not in page.metas.get("robots", ""):
                errors.append(f"{post['slug']}: draft page must be noindex")
        elif not in_sitemap:
            errors.append(f"{post['slug']}: published post missing from sitemap.xml")

    # Free Limits Index dataset page + downloads.
    index_file = out / f"{FREE_LIMITS_SLUG}.html"
    if not index_file.exists():
        errors.append(f"{FREE_LIMITS_SLUG}.html missing")
    else:
        raw = index_file.read_text(encoding="utf-8")
        rows = free_limits_rows(Site(config), posts)
        if raw.count('data-status="') != len(rows):
            errors.append(f"{FREE_LIMITS_SLUG}: table rows "
                          f"{raw.count('data-status=')} != {len(rows)} tools")
        for needle, label in (
                ('<h1>Free Limits Index</h1>', "H1"),
                ('"Dataset"', "Dataset JSON-LD"),
                ('"FAQPage"', "FAQPage JSON-LD"),
                ('id="index-search"', "filter search"),
                ('id="index-category"', "category filter"),
                ('id="index-status"', "status filter"),
                ('id="cite-snippet"', "cite snippet"),
                (f'href="{base_path}{FREE_LIMITS_SLUG}.csv"', "CSV link"),
                (f'href="{base_path}{FREE_LIMITS_SLUG}.json"', "JSON link"),
                (f"By {AUTHOR}", "author credit")):
            if needle not in raw:
                errors.append(f"{FREE_LIMITS_SLUG}: missing {label}")
        if f"/{FREE_LIMITS_SLUG}</loc>" not in sitemap:
            errors.append(f"{FREE_LIMITS_SLUG}: missing from sitemap.xml")
        for ext in ("csv", "json"):
            data_file = out / f"{FREE_LIMITS_SLUG}.{ext}"
            if not data_file.exists():
                errors.append(f"{FREE_LIMITS_SLUG}.{ext} missing")
        csv_file = out / f"{FREE_LIMITS_SLUG}.csv"
        if csv_file.exists() and \
                csv_file.read_text(encoding="utf-8").count("\n") != len(rows) + 1:
            errors.append(f"{FREE_LIMITS_SLUG}.csv row count mismatch")
        json_file = out / f"{FREE_LIMITS_SLUG}.json"
        if json_file.exists():
            dataset = json.loads(json_file.read_text(encoding="utf-8"))
            if dataset.get("tool_count") != len(rows) or \
                    len(dataset.get("tools", [])) != len(rows):
                errors.append(f"{FREE_LIMITS_SLUG}.json tool count mismatch")
    home_index_raw = (out / "index.html").read_text(
        encoding="utf-8", errors="replace")
    if f'href="{base_path}{FREE_LIMITS_SLUG}"' not in home_index_raw:
        errors.append("index.html: Free Limits Index link missing")

    # Visitors statistics page + API.
    visitors_file = out / f"{VISITORS_SLUG}.html"
    if not visitors_file.exists():
        errors.append(f"{VISITORS_SLUG}.html missing")
    else:
        vraw = visitors_file.read_text(encoding="utf-8")
        vpage = pages[visitors_file]
        if vpage.canonical != f"{origin}{base_path}{VISITORS_SLUG}":
            errors.append(f"{VISITORS_SLUG}: canonical {vpage.canonical} "
                          f"!= {origin}{base_path}{VISITORS_SLUG}")
        for needle, label in (
                ("<h1>Visitors</h1>", "H1"),
                ('"WebPage"', "WebPage JSON-LD"),
                ('"BreadcrumbList"', "BreadcrumbList JSON-LD"),
                ('id="stat-total"', "total card"),
                ('id="stat-today"', "today card"),
                ('id="stat-now"', "now card"),
                ('id="visitors-posts"', "most read posts list"),
                ("Most Read Posts", "most read heading"),
                ('id="post-views-search"', "post search box"),
                ('id="post-views-toggle"', "show-all toggle"),
                ('id="post-views-total"', "total post views"),
                ('id="visitors-browsers"', "browser/app chart"),
                ("Browsers &amp; Apps", "browsers heading"),
                ('id="visitors-devices"', "device breakdown"),
                ('id="visitors-os"', "OS breakdown"),
                ("Browser/app counting since 13 December 2026",
                 "browser counting start note"),
                ('id="visitors-countries"', "country chart"),
                ('id="visitors-days"', "30-day chart"),
                ("Total Visitors", "total label"),
                ("Today Visitors", "today label"),
                ("Now Visitors", "now label"),
                ("Counting since 13 December 2026", "honest start note"),
                (f"{base_path}api/visitors", "statistics API fetch")):
            if needle not in vraw:
                errors.append(f"{VISITORS_SLUG}: missing {label}")
        if "index" not in vpage.metas.get("robots", ""):
            errors.append(f"{VISITORS_SLUG}: must be indexable")
        if f"/{VISITORS_SLUG}</loc>" not in sitemap:
            errors.append(f"{VISITORS_SLUG}: missing from sitemap.xml")
        if vraw.count("atOptions") != 0:
            errors.append(f"{VISITORS_SLUG}: no Adsterra banner allowed "
                          f"(A-ADS header/footer only)")
    if sitemap.count("<url>") != 176:
        errors.append(f"sitemap.xml has {sitemap.count('<url>')} URLs, "
                      f"expected 176")
    visitors_fn = ROOT / "functions" / "api" / "visitors.js"
    if not visitors_fn.exists() or "VIEWS" not in visitors_fn.read_text(
            encoding="utf-8", errors="replace") or \
            "stats:agg" not in visitors_fn.read_text(
                encoding="utf-8", errors="replace") or \
            "totalPostViews" not in visitors_fn.read_text(
                encoding="utf-8", errors="replace") or \
            "stats:browser:" not in visitors_fn.read_text(
                encoding="utf-8", errors="replace") or \
            "stats:device:" not in visitors_fn.read_text(
                encoding="utf-8", errors="replace") or \
            "stats:os:" not in visitors_fn.read_text(
                encoding="utf-8", errors="replace"):
        errors.append("functions/api/visitors.js missing or lacks the "
                      "VIEWS KV binding / stats keys")

    views_fn = ROOT / "functions" / "api" / "views.js"
    if not views_fn.exists() or "VIEWS" not in views_fn.read_text(
            encoding="utf-8", errors="replace"):
        errors.append("functions/api/views.js missing or lacks the "
                      "VIEWS KV binding")
    privacy_raw = (out / "privacy-policy.html").read_text(
        encoding="utf-8", errors="replace") \
        if (out / "privacy-policy.html").exists() else ""
    if "view count" not in privacy_raw or "sessionStorage" not in privacy_raw:
        errors.append("privacy-policy.html must disclose aggregate "
                      "view counting + sessionStorage")
    if "visitor statistics" not in privacy_raw or \
            "anonymous session" not in privacy_raw or \
            "country-level only" not in privacy_raw or \
            "browser or app" not in privacy_raw or \
            "no raw user-agent string is stored" not in privacy_raw:
        errors.append("privacy-policy.html must disclose aggregate "
                      "visitor statistics (anonymous session, "
                      "country-level only, browser/app aggregates, "
                      "no raw user-agent stored)")
    thumbs_file = ROOT / "content" / "thumbnails.json"
    thumbs = json.loads(thumbs_file.read_text(encoding="utf-8")) \
        if thumbs_file.exists() else {}
    allowed_hosts = ("images.pexels.com", "images.unsplash.com",
                     "cdn.pixabay.com", "upload.wikimedia.org")
    thumb_urls = []
    for post in posts:
        if post["status"] != "published":
            continue
        url = (thumbs.get(post["slug"]) or {}).get("image_url", "")
        thumb_urls.append(url)
        if not url.startswith("https://") or \
                url.split("/")[2] not in allowed_hosts:
            errors.append(f"{post['slug']}: thumbnail URL missing or "
                          f"host not free-license allowlist: {url!r}")
    if len(set(thumb_urls)) != len(thumb_urls):
        errors.append("duplicate thumbnail URLs in thumbnails.json")
    if not (thumbs.get("_default") or {}).get("image_url"):
        errors.append("thumbnails.json missing _default image")
    if sitemap.count("<image:image>") != len(
            [p for p in posts if p["status"] == "published"]):
        errors.append("sitemap.xml image:image entries != published posts")
    # No orphan posts: each published post linked from its category page.
    from build import category_slug as _cat_slug
    for post in posts:
        if post["status"] != "published":
            continue
        cat_file = out / "category" / f"{_cat_slug(post['category'])}.html"
        cat_hrefs = {href for href, _r in pages[cat_file].links} \
            if cat_file in pages else set()
        if f"{base_path}{title_slug(post)}" not in cat_hrefs:
            errors.append(f"{post['slug']}: orphan post, not linked "
                          f"from its category page")

    # Homepage: ALL published posts as cards + live search (no filter pills).
    home_raw = (out / "index.html").read_text(encoding="utf-8",
                                              errors="replace")
    published_posts = [p for p in posts if p["status"] == "published"]
    home_hrefs = {href for href, _r in pages[out / "index.html"].links} \
        if (out / "index.html") in pages else set()
    missing_home = [p["slug"] for p in published_posts
                    if f"{base_path}{title_slug(p)}" not in home_hrefs]
    if missing_home:
        errors.append(f"index.html: {len(missing_home)} published post(s) "
                      f"not linked from homepage: {missing_home[:5]}")
    card_count = home_raw.count('class="card"')
    if card_count != len(published_posts):
        errors.append(f"index.html: {card_count} post cards, expected "
                      f"{len(published_posts)} (all published posts)")
    # Ahyan: homepage keeps ONLY the search bar on top — no category
    # showcase section, no category filter pills (categories live in
    # the header Menu and Footer, verified sitewide elsewhere).
    for banned_home, label in (
            ('data-filter="', "category filter pills"),
            ('class="category-grid"', "category showcase grid"),
            ('class="category-card"', "category showcase cards"),
            ("Browse by job", "category showcase heading"),
            ('class="popular-searches"', "popular search chips")):
        if banned_home in home_raw:
            errors.append(f"index.html: {label} must be removed "
                          f"(search bar only on top)")
    for needle, label in (
            ('id="search-form"', "search form"),
            ('id="site-search" name="q" type="search"', "search input"),
            ('for="site-search"', "search label"),
            ('id="all-posts-grid"', "all-posts grid"),
            ('id="result-count" aria-live="polite"', "result count"),
            (f'placeholder="Search {len(published_posts)} guides',
             "short mobile search placeholder"),
            ('id="no-results"', "no-results state"),
            ('id="posts-pager"', "posts pager"),
            ('id="prev-page" disabled>Previous</button>', "Previous button"),
            ('id="next-page">Load More</button>', "Load More button"),
            ('id="page-status" aria-live="polite"', "page status"),
            ("var PER_PAGE = 10", "10-per-page pager script"),
            ('"SearchAction"', "SearchAction JSON-LD"),
            ("?q={search_term_string}", "SearchAction target")):
        if needle not in home_raw:
            errors.append(f"index.html: homepage missing {label}")

    banned = re.compile(r"popunder|pop-under|window\.open\s*\(|location\.replace|"
                        r"adsterra.*pop|push-notification|social-?bar|"
                        r"direct-?link", re.IGNORECASE)
    scan_files = html_files + [out / name for name in
                               ("sitemap.xml", "robots.txt", "feed.xml",
                                "_headers", "_redirects", "posts.json")]
    scan_files += sorted((out / "assets").glob("*.css")) \
        if (out / "assets").is_dir() else []
    for path in scan_files:
        if path.is_file():
            # Placeholder comments state the policy ("No popunders/redirects");
            # strip HTML comments before scanning for actual code.
            text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"),
                          flags=re.DOTALL)
            if banned.search(text):
                errors.append(f"{path.relative_to(out)}: banned ad pattern found")
            # No empty placeholder boxes ever; with ads enabled the real
            # A-ADS unit must be present instead (asserted below).
            if "ad-slot--placeholder" in text:
                errors.append(f"{path.relative_to(out)}: visible ad "
                              f"placeholder box")
            # Adsterra banner code sets the atOptions page global:
            # at most one banner unit may run on any single page.
            if text.count("atOptions") > 1:
                errors.append(f"{path.relative_to(out)}: more than one "
                              f"Adsterra atOptions banner on one page")

    # Ads enabled: A-ADS + Adsterra units in their slots, unique ids,
    # exactly one Adsterra atOptions banner per page type.
    ads_cfg = config.get("ads", {})
    if ads_cfg.get("enabled"):
        providers = ads_cfg.get("providers", [])
        unit = str(ads_cfg.get("a_ads", {}).get("unit_id", ""))
        adst = ads_cfg.get("adsterra", {})
        native = adst.get("native_banner", {})
        b300 = adst.get("banner_300x250", {})
        b728 = adst.get("banner_728x90", {})
        if providers != ["a-ads", "adsterra"]:
            errors.append(f"config ads.providers must be "
                          f"['a-ads', 'adsterra'], got {providers}")
        home = (out / "index.html").read_text(encoding="utf-8",
                                              errors="replace")
        if f"data-aa='{unit}'" not in home or \
                f"acceptable.a-ads.com/{unit}/?size=Adaptive" not in home:
            errors.append(f"index.html: A-ADS unit {unit} iframe missing")
        if home.count(f"data-aa='{unit}'") != 2:
            errors.append("index.html: expected A-ADS in header+footer "
                          "slots only")
        if home.count('id="frame"') or 'id="frame-' not in home:
            errors.append("index.html: ad wrapper ids must be unique "
                          "(frame-<slot>), never bare id=frame")
        ids = re.findall(r'id="(frame-[^"]+)"', home)
        if len(ids) != len(set(ids)):
            errors.append(f"index.html: duplicate ad wrapper ids {ids}")
        # Homepage: Adsterra 728x90 below hero, no 300x250, no Native.
        for needle, label in (
                (f"'key': '{b728.get('key', '')}'", "728x90 atOptions key"),
                (str(b728.get("script_src", "")), "728x90 script src"),
                ("'height': 90", "728x90 height"),
                ("'width': 728", "728x90 width")):
            if needle not in home:
                errors.append(f"index.html: Adsterra {label} missing")
        if home.count("atOptions") != 1:
            errors.append("index.html: expected exactly one Adsterra "
                          "atOptions banner (728x90)")
        if str(b300.get("key", "")) in home or \
                str(native.get("container_id", "")) in home:
            errors.append("index.html: 300x250/Native Adsterra units "
                          "must not run on the homepage")
        sample_post = next((p for p in published_posts
                            if post_type(p) == "tool-guide"), None)
        sample_guide = next((p for p in published_posts
                             if post_type(p) == "guide"), None)
        for sample, label in ((sample_post, "sample post"),
                              (sample_guide, "sample guide")):
            if sample is None:
                continue
            raw = (out / post_file(sample)).read_text(
                encoding="utf-8", errors="replace")
            if raw.count(f"data-aa='{unit}'") != 3:
                errors.append(f"{label}: expected A-ADS iframe in "
                              f"header/native/footer slots")
            for needle, what in (
                    (str(native.get("script_src", "")), "Native script src"),
                    (f'id="{native.get("container_id", "")}"',
                     "Native container"),
                    (f"'key': '{b300.get('key', '')}'",
                     "300x250 atOptions key"),
                    (str(b300.get("script_src", "")), "300x250 script src"),
                    ("'height': 250", "300x250 height"),
                    ("'width': 300", "300x250 width")):
                if needle not in raw:
                    errors.append(f"{label}: Adsterra {what} missing")
            if raw.count("atOptions") != 1:
                errors.append(f"{label}: expected exactly one Adsterra "
                              f"atOptions banner (300x250)")
            if str(b728.get("key", "")) in raw:
                errors.append(f"{label}: 728x90 Adsterra unit must not "
                              f"run on post/guide pages")

    authorship = re.compile(
        r"\bAira\b|written by (an? )?AI\b|AI[- ]written|"
        r"content (was |is )?(written|created|generated) by (an? )?AI|"
        r"posts? (were|was) (written|created|generated) by|"
        r"AI[- ]generated (content|posts|articles) on this (site|website)",
        re.IGNORECASE)
    for path in scan_files + [ROOT / "README.md"]:
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if authorship.search(text):
                errors.append(f"{path.name}: AI-authorship credit found; "
                              f"credit belongs to {AUTHOR} / {ORGANIZATION}")

    for warning in warnings:
        print(f"WARN  {warning}")
    for error in errors:
        print(f"ERROR {error}")
    print(f"Checked {len(pages)} HTML page(s), {len(posts)} post(s): "
          f"{len(errors)} error(s), {len(warnings)} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
