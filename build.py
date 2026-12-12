#!/usr/bin/env python3
"""Static site generator for ahyancreations.top — AI & Web Tools.

Stdlib only. Renders content/posts/*.json + config.json into separate
.html files in the repo root by default: index.html, one
<title-slug>.html file for every post (the filename is the slugified
full post title, e.g. "ChatGPT Review: Features and Free Limits
Explained" -> chatgpt-review-features-and-free-limits-explained.html),
category/<category>.html, 404.html, sitemap.xml, robots.txt, feed.xml,
posts.json, _headers and _redirects. The generated .html files are
committed, so the repo root deploys directly as a static site (no build
step required on the host).

Canonical URLs are EXTENSIONLESS: https://ahyancreations.top/
chatgpt-review-features-and-free-limits-explained and
https://ahyancreations.top/category/<category>. The host is Cloudflare
Pages, which 301-redirects /page.html to /page (official Serving Pages
behaviour), so the extensionless form is the URL Pages actually serves
with 200 and is therefore the only correct canonical/internal-link/
sitemap form; the .html file still exists in the repo and Pages serves
it at the clean URL. origin/base_path live in config.json; every
internal link, canonical, OpenGraph URL, robots.txt and sitemap.xml
entry derives from them.

Usage:  python3 build.py [--out .]   (--out preview-dir also works)
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from collections import Counter
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORD_TARGET = (750, 1000)
# All 100 posts were researched/verified and published on this date; it is
# used for datePublished/dateModified, sitemap <lastmod>, RSS pubDate and
# the posts index. Bump per-post in the data if a post is later refreshed.
PUBLISH_DATE = "2026-12-13"
PUBLISH_DATE_HUMAN = "13 December 2026"
ORGANIZATION = "Ahyan Creations LTD"


def esc(value):
    return html.escape(str(value), quote=True)


def slugify(text):
    """'Beautiful.ai Review: Features, Explained (Now X)' ->
    'beautiful-ai-review-features-explained-now-x'. Lowercase, every
    run of non-alphanumerics (punctuation, dots, spaces) becomes one
    hyphen, repeats collapse, edges trimmed."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def title_slug(post):
    """URL slug derived from the FULL post title (Ahyan's instruction:
    the page name comes from the post title). The short content slug
    (post["slug"]) stays as the internal ID for related/alternatives."""
    return post.get("_title_slug") or slugify(post["title"])


def post_file(post):
    """Committed .html filename for a post, e.g.
    chatgpt-review-features-and-free-limits-explained.html"""
    return f"{title_slug(post)}.html"


def post_path(post):
    """Canonical extensionless path, e.g.
    chatgpt-review-features-and-free-limits-explained (no .html:
    Cloudflare Pages redirects .html to this form)."""
    return title_slug(post)


def category_slug(category):
    return slugify(category)


def category_path(category):
    """Canonical extensionless category path, e.g. category/ai-chat-writing."""
    return f"category/{category_slug(category)}"


def category_file(category):
    """Committed category .html filename."""
    return f"category/{category_slug(category)}.html"


class Site:
    def __init__(self, config):
        self.config = config
        self.origin = config["origin"].rstrip("/")
        base = config.get("base_path", "/")
        if not base.startswith("/"):
            base = "/" + base
        if not base.endswith("/"):
            base += "/"
        self.base_path = base
        self.categories = []          # filled in main() before rendering
        self.css_path = "assets/style.css"  # replaced with hashed name in main()

    def url(self, path=""):
        """Site-relative URL including base_path, e.g.
        /chatgpt-review-features-and-free-limits-explained."""
        return self.base_path + path.lstrip("/")

    def absolute(self, path=""):
        return self.origin + self.url(path)


def load_posts():
    posts = []
    for path in sorted((ROOT / "content" / "posts").glob("*.json")):
        post = json.loads(path.read_text(encoding="utf-8"))
        post["_file"] = path.name
        post["_title_slug"] = slugify(post.get("title", ""))
        posts.append(post)
    return posts


def post_type(post):
    """'guide' for listicle/how-to guides, 'tool-guide' (default) for
    single-tool reviews. Existing posts carry no type field."""
    return post.get("type", "tool-guide")


def word_count(post):
    parts = []
    if post_type(post) == "guide":
        for key in ("intro", "quick_picks", "steps", "choosing_tips"):
            value = post.get(key, [])
            parts.extend(value if isinstance(value, list) else [value])
        for tool in post.get("tools", []):
            parts.extend([tool.get("name", ""), tool.get("best_for", ""),
                          tool.get("free_limits", "")])
        for faq in post.get("faqs", []):
            parts.extend([faq.get("q", ""), faq.get("a", "")])
    else:
        for key in ("intro", "features", "how_to_use", "free_limits", "pros", "cons"):
            value = post.get(key, [])
            parts.extend(value if isinstance(value, list) else [value])
        for alt in post.get("alternatives", []):
            parts.append(alt.get("name", ""))
            parts.append(alt.get("note", ""))
    return len(re.findall(r"\S+", " ".join(str(p) for p in parts)))


def validate(posts):
    errors, warnings = [], []
    slugs = [p.get("slug", "") for p in posts]
    if len(slugs) != len(set(slugs)):
        errors.append("Duplicate post slugs found.")
    known = set(slugs)
    title_slugs = [title_slug(p) for p in posts]
    if len(title_slugs) != len(set(title_slugs)):
        dupes = sorted({t for t in title_slugs if title_slugs.count(t) > 1})
        errors.append(f"Duplicate title-derived page names: {dupes}")
    reserved = {"index", "404", "category", "assets", "feed", "sitemap",
                "robots", "posts"}
    for post, tslug in zip(posts, title_slugs):
        if not tslug:
            errors.append(f"{post.get('_file')}: title slugifies to empty")
        if len(tslug) > 100:
            errors.append(f"{post.get('_file')}: title page name is "
                          f"{len(tslug)} chars, over the 100-char sanity cap")
        if tslug in reserved:
            errors.append(f"{post.get('_file')}: title page name "
                          f"'{tslug}' collides with a reserved page")
        if tslug in known and tslug != post.get("slug"):
            errors.append(f"{post.get('_file')}: title page name '{tslug}' "
                          f"collides with another post's old short slug "
                          f"(would hijack its redirect)")
    titles, metas = set(), set()
    types_by_slug = {p.get("slug"): post_type(p) for p in posts}
    for post in posts:
        label = post.get("_file", post.get("slug", "?"))
        is_guide = post_type(post) == "guide"
        if post_type(post) not in ("tool-guide", "guide"):
            errors.append(f"{label}: type must be 'tool-guide' or 'guide'")
        fields = ("slug", "title", "meta_description", "category", "status",
                  "intro", "related") + (
            ("quick_picks", "tools", "steps", "choosing_tips", "faqs")
            if is_guide else
            ("tool_name", "official_url", "features", "how_to_use",
             "free_limits", "pros", "cons", "alternatives"))
        for field in fields:
            if not post.get(field):
                errors.append(f"{label}: missing/empty field '{field}'")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", post.get("slug", "")):
            errors.append(f"{label}: slug must be lowercase-hyphenated")
        if post.get("status") not in ("draft", "published"):
            errors.append(f"{label}: status must be 'draft' or 'published'")
        if is_guide:
            if post.get("category") != "Guides & How-Tos":
                errors.append(f"{label}: guides belong in 'Guides & How-Tos'")
            tools = post.get("tools", [])
            if not (4 <= len(tools) <= 6):
                errors.append(f"{label}: guides need 4-6 tools, found {len(tools)}")
            linked = 0
            for tool in tools:
                for field in ("name", "official_url", "best_for", "free_limits"):
                    if not tool.get(field):
                        errors.append(f"{label}: tool missing '{field}'")
                if not str(tool.get("official_url", "")).startswith("https://"):
                    errors.append(f"{label}: tool official_url must be https://")
                slug = tool.get("slug")
                if slug:
                    linked += 1
                    if slug not in known:
                        errors.append(f"{label}: tool slug '{slug}' has no post")
                    elif types_by_slug.get(slug) != "tool-guide":
                        errors.append(f"{label}: tool slug '{slug}' is not a tool-guide")
            if linked < 3:
                errors.append(f"{label}: at least 3 tools must link to existing "
                              f"tool-guide pages, found {linked}")
            if len(post.get("faqs", [])) != 3:
                errors.append(f"{label}: exactly 3 faqs required")
            for faq in post.get("faqs", []):
                if not faq.get("q") or not faq.get("a"):
                    errors.append(f"{label}: faq needs q and a")
            if len(post.get("steps", [])) < 4:
                errors.append(f"{label}: guides need at least 4 steps")
            if not (3 <= len(post.get("quick_picks", [])) <= 5):
                errors.append(f"{label}: quick_picks must be 3-5 items")
            if not (3 <= len(post.get("choosing_tips", [])) <= 5):
                errors.append(f"{label}: choosing_tips must be 3-5 items")
        else:
            if not str(post.get("official_url", "")).startswith("https://"):
                errors.append(f"{label}: official_url must be https://")
            if len(post.get("alternatives", [])) != 3:
                errors.append(f"{label}: exactly 3 alternatives required, "
                              f"found {len(post.get('alternatives', []))}")
        related = post.get("related", [])
        if len(related) != 3:
            errors.append(f"{label}: exactly 3 related posts required, found {len(related)}")
        for rel in related:
            if rel == post.get("slug"):
                errors.append(f"{label}: related post cannot be itself")
            elif rel not in known:
                errors.append(f"{label}: related slug '{rel}' has no post yet "
                              f"(write it or point to an existing post)")
        if post.get("title") in titles:
            errors.append(f"{label}: duplicate title")
        titles.add(post.get("title"))
        if post.get("meta_description") in metas:
            errors.append(f"{label}: duplicate meta_description")
        metas.add(post.get("meta_description"))
        if not (120 <= len(post.get("meta_description", "")) <= 165):
            warnings.append(f"{label}: meta_description is "
                            f"{len(post.get('meta_description', ''))} chars (aim 120-165)")
        count = word_count(post)
        lo, hi = WORD_TARGET
        if not (lo <= count <= hi):
            msg = f"{label}: {count} words (target {lo}-{hi})"
            (errors if post.get("status") == "published" else warnings).append(
                msg + ("" if post.get("status") == "published" else " [draft]"))
    return errors, warnings


def ad_slot(site, slot_name, code):
    """Display/native banner slot. Inert placeholder unless ads are enabled
    AND Ahyan has pasted real unit code into config.json. No popunder,
    redirect, pop-up or push code is ever generated here."""
    ads = site.config.get("ads", {})
    if ads.get("enabled") and code.strip():
        return f'<aside class="ad-slot" data-ad-slot="{esc(slot_name)}">{code}</aside>'
    return (f'<!-- ad slot "{esc(slot_name)}": disabled placeholder. '
            f'Enable in config.json and paste A-ADS/Adsterra DISPLAY/NATIVE '
            f'banner code only. No popunders/redirects. -->\n'
            f'<aside class="ad-slot ad-slot--placeholder" data-ad-slot="{esc(slot_name)}" '
            f'aria-hidden="true">Advertisement</aside>')


def json_ld(obj):
    """One <script type=application/ld+json> block. Structured data must
    describe visible, true content only — no fake ratings/reviews."""
    payload = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{payload}</script>'


def organization(site):
    return {"@type": "Organization", "name": ORGANIZATION,
            "url": site.absolute(""),
            "logo": site.absolute("assets/favicon.svg")}


def breadcrumb_ld(site, trail):
    """trail: [(name, path), ...] last item is the current page."""
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": name,
                 "item": site.absolute(path)}
                for i, (name, path) in enumerate(trail)]}


def layout(site, *, title, meta_description, path, body, noindex=False,
           og_type="website", structured_data=(), article_section=None):
    canonical = site.absolute(path)
    robots = ("noindex,follow" if noindex else
              "index,follow,max-image-preview:large,max-snippet:-1")
    ads = site.config.get("ads", {})
    header_ad = ad_slot(site, "header-banner",
                        ads.get("a_ads", {}).get("header_banner_html", ""))
    footer_ad = ad_slot(site, "footer-banner",
                        ads.get("adsterra", {}).get("footer_banner_html", ""))
    article_meta = ""
    if og_type == "article":
        article_meta = (
            f'<meta property="article:published_time" '
            f'content="{PUBLISH_DATE}T00:00:00+00:00">\n'
            f'<meta property="article:modified_time" '
            f'content="{PUBLISH_DATE}T00:00:00+00:00">\n'
            f'<meta property="article:section" content="{esc(article_section or "")}">\n')
    ld_blocks = "\n".join(json_ld(obj) for obj in structured_data)
    if ld_blocks:
        ld_blocks += "\n"
    cat_nav = "\n".join(
        f'<li><a href="{esc(site.url(category_path(c)))}">'
        f'{esc(c)}</a></li>' for c in site.categories)
    return f"""<!DOCTYPE html>
<html lang="{esc(site.config.get('language', 'en'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(meta_description)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(site.config['site_name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(meta_description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="en_US">
{article_meta}<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(meta_description)}">
<meta name="theme-color" content="#0b5cad">
<link rel="icon" href="{esc(site.url('assets/favicon.svg'))}" type="image/svg+xml">
<link rel="alternate" type="application/rss+xml" title="{esc(site.config['site_name'])} — latest tool guides" href="{esc(site.url('feed.xml'))}">
<link rel="stylesheet" href="{esc(site.url(site.css_path))}">
{ld_blocks}</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header class="site-header">
<a class="brand" href="{esc(site.url())}">{esc(site.config['site_name'])}</a>
<nav aria-label="Primary"><ul class="nav-list">
<li><a href="{esc(site.url())}">Home</a></li>
{cat_nav}
</ul></nav>
</header>
{header_ad}
<main id="main">
{body}
</main>
{footer_ad}
<footer class="site-footer">
<p>{esc(site.config['site_name'])} — guides to AI &amp; web tools, their free limits and alternatives.</p>
<nav aria-label="Categories"><ul class="nav-list">
{cat_nav}
</ul></nav>
<p><a href="{esc(site.url('sitemap.xml'))}">Sitemap</a> ·
<a href="{esc(site.url('feed.xml'))}">RSS feed</a> ·
<a href="{esc(site.url('posts.json'))}">Posts index (JSON)</a></p>
</footer>
</body>
</html>
"""


def post_card(site, post):
    badge = ' <span class="badge">Draft sample</span>' if post["status"] == "draft" else ""
    return f"""<article class="card">
<h3><a href="{esc(site.url(post_path(post)))}">{esc(post['title'])}</a>{badge}</h3>
<p>{esc(post['meta_description'])}</p>
<p class="meta">{esc(post['category'])}</p>
</article>"""


def render_home(site, posts, categories):
    cards = "\n".join(post_card(site, p) for p in posts)
    cat_links = "\n".join(
        f'<li><a href="{esc(site.url(category_path(c)))}">{esc(c)}</a></li>'
        for c in categories)
    body = f"""<h1>AI &amp; Web Tools, explained plainly</h1>
<p>{esc(site.config['site_description'])}</p>
<section aria-labelledby="categories"><h2 id="categories">Categories</h2>
<ul class="category-list">
{cat_links}
</ul></section>
<section aria-labelledby="latest"><h2 id="latest">Latest guides</h2>
<div class="grid">
{cards}
</div></section>"""
    structured = [
        {"@context": "https://schema.org", "@type": "WebSite",
         "name": site.config["site_name"], "url": site.absolute(""),
         "description": site.config["site_description"], "inLanguage": "en",
         "publisher": organization(site)},
        {"@context": "https://schema.org", **organization(site)},
    ]
    return layout(site, title=f"{site.config['site_name']} | AI & Web Tool Guides",
                  meta_description=site.config["site_description"], path="", body=body,
                  structured_data=structured)


def render_category(site, category, posts):
    cards = "\n".join(post_card(site, p) for p in posts)
    body = f"""<nav aria-label="Breadcrumb"><a href="{esc(site.url())}">Home</a> / {esc(category)}</nav>
<h1>{esc(category)}</h1>
<div class="grid">
{cards}
</div>"""
    cat_path = category_path(category)
    description = (f"Best free tools and how-to guides: honest free limits, "
                   f"step-by-step instructions, comparisons and alternatives."
                   if category == "Guides & How-Tos" else
                   f"Guides to {category.lower()} tools: features, how to use them, "
                   f"free limits, pros and cons, and free alternatives.")
    published = [p for p in posts if p["status"] == "published"]
    structured = [
        {"@context": "https://schema.org", "@type": "CollectionPage",
         "name": f"{category} Tools & Guides", "description": description,
         "url": site.absolute(cat_path), "inLanguage": "en",
         "isPartOf": {"@type": "WebSite", "name": site.config["site_name"],
                      "url": site.absolute("")}},
        breadcrumb_ld(site, [("Home", ""), (category, cat_path)]),
        {"@context": "https://schema.org", "@type": "ItemList",
         "name": f"{category} guides",
         "numberOfItems": len(published),
         "itemListElement": [
             {"@type": "ListItem", "position": i + 1, "name": p["title"],
              "url": site.absolute(post_path(p))}
             for i, p in enumerate(published)]},
    ]
    return layout(site, title=f"{category} Tools & Guides | {site.config['site_name']}",
                  meta_description=description, path=cat_path, body=body,
                  structured_data=structured)


def bullet_list(items):
    return "<ul>\n" + "\n".join(f"<li>{esc(i)}</li>" for i in items) + "\n</ul>"


def post_faqs(post):
    """3 visible Q&As built only from the post's own verified data.
    The same strings are rendered on the page and in FAQPage JSON-LD."""
    if post_type(post) == "guide":
        return [(f["q"], f["a"]) for f in post["faqs"]]
    tool = post["tool_name"]
    steps = post["how_to_use"][:2]
    start_answer = " ".join(s.strip() for s in steps)
    limits_answer = " ".join(s.strip() for s in post["free_limits"][:2])
    alt_names = [a["name"] for a in post["alternatives"]]
    alt_answer = (
        f"The three alternatives compared in this guide are "
        f"{alt_names[0]}, {alt_names[1]} and {alt_names[2]}. " +
        " ".join(f"{a['name']}: {a.get('note', '').strip()}"
                 for a in post["alternatives"]))
    return [
        (f"How do I get started with {tool}?", start_answer),
        (f"What should I check about {tool}'s free limits before paying?",
         limits_answer),
        (f"Which free alternatives to {tool} should I compare?", alt_answer),
    ]


def render_post(site, post, by_slug):
    if post_type(post) == "guide":
        return render_guide(site, post, by_slug)
    ads = site.config.get("ads", {})
    in_content_ad = ad_slot(site, "in-content-banner",
                            ads.get("a_ads", {}).get("in_content_banner_html", ""))
    native_ad = ad_slot(site, "native-banner",
                        ads.get("adsterra", {}).get("native_banner_html", ""))
    intro = "\n".join(f"<p>{esc(p)}</p>" for p in post["intro"])
    steps = "<ol>\n" + "\n".join(f"<li>{esc(s)}</li>" for s in post["how_to_use"]) + "\n</ol>"
    alt_rows = []
    for alt in post["alternatives"]:
        name = esc(alt["name"])
        if alt.get("slug") in by_slug:
            name = f'<a href="{esc(site.url(post_path(by_slug[alt["slug"]])))}">{name}</a>'
        alt_rows.append(f"<tr><th scope=\"row\">{name}</th><td>{esc(alt.get('note', ''))}</td></tr>")
    related_cards = "\n".join(post_card(site, by_slug[slug]) for slug in post["related"])
    draft_note = ('<p class="draft-note"><strong>Draft sample.</strong> Verify every fact, '
                  'price and free limit against the official site before publishing.</p>\n'
                  if post["status"] == "draft" else "")
    faqs = post_faqs(post)
    faq_html = "\n".join(
        f"<h3>{esc(q)}</h3>\n<p>{esc(a)}</p>" for q, a in faqs)
    # Section order is fixed by the blueprint:
    # Intro -> Key Features -> How to Use -> Free Limits -> Pros/Cons ->
    # 3 Free Alternatives table -> Official Link (nofollow) -> Related Posts.
    body = f"""<nav aria-label="Breadcrumb"><a href="{esc(site.url())}">Home</a> /
<a href="{esc(site.url(category_path(post['category'])))}">{esc(post['category'])}</a> /
{esc(post['tool_name'])}</nav>
<article>
<h1>{esc(post['title'])}</h1>
<p class="meta">Published <time datetime="{PUBLISH_DATE}">{PUBLISH_DATE_HUMAN}</time> ·
Updated <time datetime="{PUBLISH_DATE}">{PUBLISH_DATE_HUMAN}</time> ·
<a href="{esc(site.url(category_path(post['category'])))}">{esc(post['category'])}</a></p>
{draft_note}<section aria-labelledby="intro"><h2 id="intro">Introduction</h2>
{intro}
</section>
{in_content_ad}
<section aria-labelledby="features"><h2 id="features">Key Features</h2>
{bullet_list(post['features'])}
</section>
<section aria-labelledby="how-to"><h2 id="how-to">How to Use {esc(post['tool_name'])}</h2>
{steps}
</section>
<section aria-labelledby="free-limits"><h2 id="free-limits">Free Limits</h2>
{bullet_list(post['free_limits'])}
</section>
<section aria-labelledby="pros-cons"><h2 id="pros-cons">Pros and Cons</h2>
<h3>Pros</h3>
{bullet_list(post['pros'])}
<h3>Cons</h3>
{bullet_list(post['cons'])}
</section>
{native_ad}
<section aria-labelledby="alternatives"><h2 id="alternatives">3 Free Alternatives to {esc(post['tool_name'])}</h2>
<div class="table-wrap"><table>
<caption>Three free alternatives to {esc(post['tool_name'])} compared</caption>
<thead><tr><th scope="col">Alternative</th><th scope="col">Why consider it</th></tr></thead>
<tbody>
{chr(10).join(alt_rows)}
</tbody></table></div>
</section>
<section aria-labelledby="official"><h2 id="official">Official Link</h2>
<p><a href="{esc(post['official_url'])}" rel="nofollow noopener" target="_blank">Visit the official {esc(post['tool_name'])} website</a></p>
</section>
<section aria-labelledby="faq"><h2 id="faq">Frequently Asked Questions</h2>
{faq_html}
</section>
<section aria-labelledby="related"><h2 id="related">Related Posts</h2>
<div class="grid">
{related_cards}
</div>
</section>
</article>"""
    canonical = site.absolute(post_path(post))
    structured = [
        {"@context": "https://schema.org", "@type": "Article",
         "headline": post["title"], "description": post["meta_description"],
         "author": organization(site), "publisher": organization(site),
         "datePublished": PUBLISH_DATE, "dateModified": PUBLISH_DATE,
         "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
         "articleSection": post["category"], "inLanguage": "en"},
        breadcrumb_ld(site, [("Home", ""),
                             (post["category"],
                              category_path(post["category"])),
                             (post["tool_name"], post_path(post))]),
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [
             {"@type": "Question", "name": q,
              "acceptedAnswer": {"@type": "Answer", "text": a}}
             for q, a in faqs]},
    ]
    return layout(site, title=post["title"], meta_description=post["meta_description"],
                  path=post_path(post), body=body,
                  noindex=(post["status"] == "draft"), og_type="article",
                  structured_data=structured, article_section=post["category"])



def render_guide(site, post, by_slug):
    """Listicle/how-to guide: intro, quick picks, recommended tools with
    honest free limits + internal review links + nofollow official links,
    steps, comparison table, choosing tips, FAQ, related posts."""
    ads = site.config.get("ads", {})
    in_content_ad = ad_slot(site, "in-content-banner",
                            ads.get("a_ads", {}).get("in_content_banner_html", ""))
    native_ad = ad_slot(site, "native-banner",
                        ads.get("adsterra", {}).get("native_banner_html", ""))
    intro = "\n".join(f"<p>{esc(p)}</p>" for p in post["intro"])
    tool_blocks, rows = [], []
    for tool in post["tools"]:
        links = []
        if tool.get("slug") in by_slug:
            links.append(f'<a href="{esc(site.url(post_path(by_slug[tool["slug"]])))}">'
                         f'Read our {esc(tool["name"])} review</a>')
        links.append(f'<a href="{esc(tool["official_url"])}" rel="nofollow noopener" '
                     f'target="_blank">Official {esc(tool["name"])} website</a>')
        tool_blocks.append(
            f"<h3>{esc(tool['name'])}</h3>\n<p>{esc(tool['best_for'])}</p>\n"
            f"<p><strong>Free limits:</strong> {esc(tool['free_limits'])}</p>\n"
            f"<p>{' · '.join(links)}</p>")
        name = esc(tool["name"])
        if tool.get("slug") in by_slug:
            name = f'<a href="{esc(site.url(post_path(by_slug[tool["slug"]])))}">{name}</a>'
        rows.append(f'<tr><th scope="row">{name}</th><td>{esc(tool["best_for"])}</td>'
                    f'<td>{esc(tool["free_limits"])}</td></tr>')
    steps = "<ol>\n" + "\n".join(f"<li>{esc(x)}</li>" for x in post["steps"]) + "\n</ol>"
    related_cards = "\n".join(post_card(site, by_slug[slug]) for slug in post["related"])
    faqs = post_faqs(post)
    faq_html = "\n".join(f"<h3>{esc(q)}</h3>\n<p>{esc(a)}</p>" for q, a in faqs)
    steps_heading = "Step by Step" if post["title"].startswith("How to") else "How to Choose and Use Them"
    label = post.get("breadcrumb_label") or post["title"]
    body = f"""<nav aria-label="Breadcrumb"><a href="{esc(site.url())}">Home</a> /
<a href="{esc(site.url(category_path(post['category'])))}">{esc(post['category'])}</a> /
{esc(label)}</nav>
<article>
<h1>{esc(post['title'])}</h1>
<p class="meta">Published <time datetime="{PUBLISH_DATE}">{PUBLISH_DATE_HUMAN}</time> ·
Updated <time datetime="{PUBLISH_DATE}">{PUBLISH_DATE_HUMAN}</time> ·
<a href="{esc(site.url(category_path(post['category'])))}">{esc(post['category'])}</a></p>
<section aria-labelledby="intro"><h2 id="intro">Introduction</h2>
{intro}
</section>
<section aria-labelledby="quick-picks"><h2 id="quick-picks">Quick Picks</h2>
{bullet_list(post['quick_picks'])}
</section>
{in_content_ad}
<section aria-labelledby="recommended-tools"><h2 id="recommended-tools">Recommended Tools</h2>
{chr(10).join(tool_blocks)}
</section>
<section aria-labelledby="steps"><h2 id="steps">{steps_heading}</h2>
{steps}
</section>
{native_ad}
<section aria-labelledby="comparison"><h2 id="comparison">Comparison Table</h2>
<div class="table-wrap"><table>
<caption>Recommended tools compared: best use and free limits (verified {PUBLISH_DATE_HUMAN})</caption>
<thead><tr><th scope="col">Tool</th><th scope="col">Best for</th><th scope="col">Free limits</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table></div>
</section>
<section aria-labelledby="choosing-tips"><h2 id="choosing-tips">Choosing Tips</h2>
{bullet_list(post['choosing_tips'])}
</section>
<section aria-labelledby="faq"><h2 id="faq">Frequently Asked Questions</h2>
{faq_html}
</section>
<section aria-labelledby="related"><h2 id="related">Related Posts</h2>
<div class="grid">
{related_cards}
</div>
</section>
</article>"""
    canonical = site.absolute(post_path(post))
    structured = [
        {"@context": "https://schema.org", "@type": "Article",
         "headline": post["title"], "description": post["meta_description"],
         "author": organization(site), "publisher": organization(site),
         "datePublished": PUBLISH_DATE, "dateModified": PUBLISH_DATE,
         "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
         "articleSection": post["category"], "inLanguage": "en"},
        breadcrumb_ld(site, [("Home", ""),
                             (post["category"], category_path(post["category"])),
                             (label, post_path(post))]),
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q,
                         "acceptedAnswer": {"@type": "Answer", "text": a}}
                        for q, a in faqs]},
    ]
    if post["title"].startswith("How to"):
        # HowTo only where the visible steps genuinely are the procedure;
        # step text matches the visible list exactly.
        structured.append(
            {"@context": "https://schema.org", "@type": "HowTo",
             "name": post["title"], "description": post["meta_description"],
             "step": [{"@type": "HowToStep", "position": i + 1, "text": step}
                      for i, step in enumerate(post["steps"])]})
    return layout(site, title=post["title"],
                  meta_description=post["meta_description"],
                  path=post_path(post), body=body,
                  noindex=(post["status"] == "draft"), og_type="article",
                  structured_data=structured, article_section=post["category"])


def render_404(site):
    body = f"""<h1>Page not found</h1>
<p>The page you are looking for does not exist. <a href="{esc(site.url())}">Go to the homepage</a>.</p>"""
    return layout(site, title=f"Page Not Found | {site.config['site_name']}",
                  meta_description="The page you are looking for does not exist.",
                  path="404", body=body, noindex=True)


def posts_index(site, posts, categories):
    """Machine-readable inventory: exactly which posts exist and what type.
    Written to content/posts-index.json (committed) and posts.json in the output root."""
    ordered = sorted(posts, key=lambda p: (p["category"], p["slug"]))
    status_counts = Counter(p["status"] for p in posts)
    cat_entries = []
    for category in categories:
        in_cat = [p for p in posts if p["category"] == category]
        cat_entries.append({
            "name": category, "slug": category_slug(category),
            "count": len(in_cat),
            "published_count": sum(p["status"] == "published" for p in in_cat),
            "draft_count": sum(p["status"] == "draft" for p in in_cat),
            "path": site.url(category_path(category)),
            "canonical_url": site.absolute(category_path(category)),
        })
    return {
        "generated_date": PUBLISH_DATE,
        "site": site.config["site_name"],
        "origin": site.origin,
        "base_path": site.base_path,
        "total_posts": len(posts),
        "published_count": status_counts.get("published", 0),
        "draft_count": status_counts.get("draft", 0),
        "categories": cat_entries,
        "posts": [{
            "slug": p["slug"], "title": p["title"],
            "tool_name": p.get("tool_name"), "category": p["category"],
            "type": post_type(p), "status": p["status"],
            "file": post_file(p),
            "path": site.url(post_path(p)),
            "canonical_url": site.absolute(post_path(p)),
            "meta_description": p["meta_description"],
            "word_count": word_count(p),
            "official_url": p.get("official_url"),
            "related": list(p["related"]),
            "alternatives": [{"name": a["name"], "slug": a.get("slug")}
                             for a in p.get("alternatives", [])],
            "tools": [{"name": t["name"], "slug": t.get("slug"),
                       "official_url": t["official_url"]}
                      for t in p.get("tools", [])],
            "date_published": PUBLISH_DATE,
            "date_modified": PUBLISH_DATE,
        } for p in ordered],
    }


def render_feed(site, posts):
    published = sorted((p for p in posts if p["status"] == "published"),
                       key=lambda p: (p["category"], p["slug"]))
    pub_date = format_datetime(
        datetime(2026, 12, 13, tzinfo=timezone.utc))
    items = []
    for p in published:
        link = site.absolute(post_path(p))
        items.append(
            "  <item>\n"
            f"    <title>{esc(p['title'])}</title>\n"
            f"    <link>{esc(link)}</link>\n"
            f'    <guid isPermaLink="true">{esc(link)}</guid>\n'
            f"    <description>{esc(p['meta_description'])}</description>\n"
            f"    <category>{esc(p['category'])}</category>\n"
            f"    <pubDate>{pub_date}</pubDate>\n"
            "  </item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" '
            'xmlns:atom="http://www.w3.org/2005/Atom">\n'
            "<channel>\n"
            f"  <title>{esc(site.config['site_name'])}</title>\n"
            f"  <link>{esc(site.absolute(''))}</link>\n"
            f"  <description>{esc(site.config['site_description'])}</description>\n"
            "  <language>en</language>\n"
            f"  <lastBuildDate>{pub_date}</lastBuildDate>\n"
            f'  <atom:link href="{esc(site.absolute("feed.xml"))}" '
            'rel="self" type="application/rss+xml"/>\n'
            + "\n".join(items) + "\n</channel>\n</rss>\n")


def render_headers():
    """Cloudflare Pages _headers. Deliberately NO Content-Security-Policy:
    a strict CSP would break future A-ADS/Adsterra banner code. Hashed CSS
    gets a 1-year immutable cache; everything else revalidates normally."""
    return """/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  X-Frame-Options: SAMEORIGIN
  Permissions-Policy: camera=(), microphone=(), geolocation=()

/assets/*.css
  Cache-Control: public, max-age=31536000, immutable

/assets/favicon.svg
  Cache-Control: public, max-age=86400
"""


def render_redirects(site, posts, categories):
    """301s from old short-slug URLs to the title-derived clean URLs.

    Each post used to live at /<short-slug> (and /<short-slug>/); its
    page name now comes from the full title, so both old forms 301 to
    the extensionless title URL that Cloudflare Pages serves with 200
    (Pages itself redirects /<title-slug>.html -> /<title-slug>).
    Category folder forms 301 to the extensionless category URL.
    Explicit lines only (no splats). There is deliberately NO rule
    pointing extensionless -> .html: that would loop against Pages'
    own .html -> extensionless redirect.
    """
    lines = [
        "# Old short-slug URLs -> title-derived clean URLs (301).",
        "# Canonicals are extensionless: Cloudflare Pages redirects",
        "# /page.html to /page, so .html is never the canonical form.",
        "# No extensionless -> .html rules here: they would loop.",
    ]
    for category in categories:
        old = site.url(f"category/{category_slug(category)}/")
        lines.append(f"{old} {site.url(category_path(category))} 301")
    for post in sorted((p for p in posts if post_type(p) != "guide"),
                       key=lambda p: p["slug"]):
        target = site.url(post_path(post))
        lines.append(f"{site.url(post['slug'])} {target} 301")
        lines.append(f"{site.url(post['slug'] + '/')} {target} 301")
    return "\n".join(lines) + "\n"

def clean_managed(out, posts, categories, css_path):
    """Remove only stale files this generator manages.

    The output directory is the repo root by default, so it must NEVER
    be wiped: source files (build.py, config.json, content/, scripts/,
    assets/style.css, README.md ...) live beside the generated .html.
    Previous generated post files are read from the previous
    content/posts-index.json ("file" field; older indexes without it
    fall back to "<slug>.html" from the path/slug, which is how the
    100 short-slug files are cleaned up on the title rename). Any
    previous file not in the current generated set is removed, so
    title changes/renames never leave stale pages behind. Stale
    category pages and hashed CSS are handled the same way.
    """
    current_files = {post_file(p) for p in posts}
    prev_files, prev_categories = set(), set()
    index_file = ROOT / "content" / "posts-index.json"
    if index_file.exists():
        try:
            prev = json.loads(index_file.read_text(encoding="utf-8"))
            for entry in prev.get("posts", []):
                name = entry.get("file")
                if not name:
                    path = str(entry.get("path", "")).strip("/")
                    name = path if path.endswith(".html") else \
                        f"{entry.get('slug', '')}.html"
                if name:
                    prev_files.add(Path(name).name)
            prev_categories = {e.get("slug")
                               for e in prev.get("categories", [])}
        except (json.JSONDecodeError, AttributeError):
            pass
    for name in prev_files - current_files:
        if re.fullmatch(r"[a-z0-9-]+\.html", name) \
                and name not in ("index.html", "404.html"):
            stale = out / name
            if stale.is_file():
                stale.unlink()
    current_categories = {category_slug(c) for c in categories}
    for slug in prev_categories - current_categories:
        if slug and re.fullmatch(r"[a-z0-9-]+", slug):
            stale = out / "category" / f"{slug}.html"
            if stale.is_file():
                stale.unlink()
    assets_dir = out / "assets"
    if assets_dir.is_dir():
        for css in assets_dir.glob("style.*.css"):
            if css.name != Path(css_path).name and re.fullmatch(
                    r"style\.[0-9a-f]{10}\.css", css.name):
                css.unlink()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", default=".",
        help="output directory (default: repo root, so every post is a "
             "committed <title-slug>.html file; use e.g. --out preview for a "
             "throwaway preview)")
    args = parser.parse_args()
    out = (ROOT / args.out).resolve()
    forbidden = {ROOT / "content", ROOT / "scripts", ROOT / "assets"}
    if out in forbidden or (out != ROOT and ROOT.is_relative_to(out)):
        print(f"ERROR refusing to build into {out}: it would overwrite "
              f"source files. Use the repo root (default) or a preview "
              f"directory inside it.", file=sys.stderr)
        return 1
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    site = Site(config)
    posts = load_posts()
    errors, warnings = validate(posts)
    for warning in warnings:
        print(f"WARN  {warning}")
    if errors:
        for error in errors:
            print(f"ERROR {error}", file=sys.stderr)
        print("Build aborted: fix the errors above.", file=sys.stderr)
        return 1

    by_slug = {p["slug"]: p for p in posts}
    categories = sorted({p["category"] for p in posts})
    site.categories = categories

    css_bytes = (ROOT / "assets" / "style.css").read_bytes()
    css_hash = hashlib.sha256(css_bytes).hexdigest()[:10]
    site.css_path = f"assets/style.{css_hash}.css"

    # Managed-files-only cleanup (never rmtree: out is the repo root).
    clean_managed(out, posts, categories, site.css_path)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "category").mkdir(parents=True, exist_ok=True)
    (out / site.css_path).write_bytes(css_bytes)
    for dest in (out / "assets" / "favicon.svg", out / "favicon.svg"):
        src = ROOT / "assets" / "favicon.svg"
        if dest.resolve() != src.resolve():
            shutil.copyfile(src, dest)

    (out / "index.html").write_text(
        render_home(site, posts, categories), encoding="utf-8")
    for category in categories:
        cat_posts = [p for p in posts if p["category"] == category]
        (out / category_file(category)).write_text(
            render_category(site, category, cat_posts), encoding="utf-8")
    for post in posts:
        (out / post_file(post)).write_text(
            render_post(site, post, by_slug), encoding="utf-8")
    (out / "404.html").write_text(render_404(site), encoding="utf-8")

    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {site.absolute('sitemap.xml')}\n", encoding="utf-8")

    # sitemap.xml — home + categories + published posts (extensionless
    # canonical URLs, the form Cloudflare Pages serves with 200),
    # each with <lastmod>. Submit in Search Console only after deploy.
    urls = [site.absolute("")]
    urls += [site.absolute(category_path(c)) for c in categories]
    urls += [site.absolute(post_path(p))
             for p in posts if p["status"] == "published"]
    entries = "\n".join(
        f"  <url><loc>{esc(u)}</loc><lastmod>{PUBLISH_DATE}</lastmod></url>"
        for u in urls)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n</urlset>\n", encoding="utf-8")

    # Posts index: committed copy in content/ (so the repo shows exactly
    # which posts exist and of what type) + public copy at /posts.json.
    index_json = json.dumps(posts_index(site, posts, categories),
                            ensure_ascii=False, indent=2) + "\n"
    (ROOT / "content" / "posts-index.json").write_text(
        index_json, encoding="utf-8")
    (out / "posts.json").write_text(index_json, encoding="utf-8")

    (out / "feed.xml").write_text(render_feed(site, posts), encoding="utf-8")
    (out / "_headers").write_text(render_headers(), encoding="utf-8")
    (out / "_redirects").write_text(
        render_redirects(site, posts, categories), encoding="utf-8")

    print(f"Built {len(posts)} post(s), {len(categories)} categor"
          f"{'y' if len(categories) == 1 else 'ies'} -> {out}")
    print(f"Origin: {site.origin}  Base path: {site.base_path}")
    print("Word-count report (target 750-1000):")
    for post in posts:
        print(f"  {post['slug']:<40} {word_count(post):>5} words  [{post['status']}]")
    print("Reminder: submit sitemap.xml in Search Console only after deploy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
