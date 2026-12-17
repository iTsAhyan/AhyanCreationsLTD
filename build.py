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
import csv
import hashlib
import io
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
LATEST_DATE = "2026-12-15"
LATEST_DATE_HUMAN = "15 December 2026"


def post_date(post):
    return post.get("published_date") or PUBLISH_DATE


def post_date_human(post):
    d = post_date(post)
    return {"2026-12-13": "13 December 2026",
            "2026-12-15": "15 December 2026"}.get(d, d)
ORGANIZATION = "Ahyan Creations LTD"
AUTHOR = "Ahyan"
SUPPORT_EMAIL = "support@ahyancreations.top"
# Linkable dataset page: every tool-guide's free limits in one table.
FREE_LIMITS_SLUG = "free-limits-index"
FREE_LIMITS_TITLE = "Free Limits Index: 100 AI & Web Tools Compared"
FREE_LIMITS_META = ("Free Limits Index by Ahyan Creations LTD: free plans, "
                    "trial-only tools, caps, watermarks and commercial-use "
                    "rules for 100 AI and web tools, checked 13 December 2026.")
# Public visitor statistics page: total / today / now / countries /
# last-30-days, counted from launch by functions/api/visitors.js.
VISITORS_SLUG = "visitors"
VISITORS_TITLE = "Visitors"
VISITORS_META = ("Live visitor statistics for ahyancreations.top: total "
                 "visitors, visitors today and online now, most read "
                 "posts, countries, browsers and apps, and a 30-day chart.")
# Tools whose own review says there is no permanent free plan. Everything
# not listed here has a real free plan/tier per its review. "trial" =
# trial or limited complimentary access only; "none" = no free option
# for a new user (hosted service; local/open-weight notes stay in the
# summary text).
FREE_PLAN_OVERRIDES = {
    "beautiful-ai": "trial", "copy-ai": "none", "flux-ai": "none",
    "frase": "trial", "ideogram": "none", "jasper-ai": "trial",
    "luma-dream-machine": "trial", "midjourney": "none",
    "motion": "trial", "murf-ai": "trial", "notion-ai": "trial",
    "replit": "trial", "sudowrite": "trial", "surfer-seo": "trial",
    "writesonic": "trial",
}
# Flag overrides where pattern matching over mixed paid/free wording
# would mislabel the free plan (verified against the review text).
FLAG_OVERRIDES = {
    "freepik-ai-image-generator": {"commercial_use": "Not on free plan"},
    "recraft": {"commercial_use": "Not on free plan"},
}
FREE_PLAN_LABELS = {"free": "Free plan", "trial": "Trial / limited only",
                    "none": "No free plan"}

# Company pages: title-named .html files in the root, extensionless
# canonicals, linked from every footer, included in the sitemap.
COMPANY_PAGES = [
    {"slug": "about-us", "title": "About Us", "schema_type": "AboutPage",
     "meta_description": "About Ahyan Creations LTD, founded by Ahyan: clear, honest guides to AI and web tools, their free limits, features and free alternatives."},
    {"slug": "contact-us", "title": "Contact Us", "schema_type": "ContactPage",
     "meta_description": "Contact Ahyan Creations LTD: send a message to support@ahyancreations.top with questions, corrections or suggestions about our tool guides."},
    {"slug": "privacy-policy", "title": "Privacy Policy", "schema_type": "WebPage",
     "meta_description": "Privacy Policy for ahyancreations.top by Ahyan Creations LTD: what we collect, cookies, advertising partners, external links and your choices."},
    {"slug": "terms-of-service", "title": "Terms of Service", "schema_type": "WebPage",
     "meta_description": "Terms of Service for ahyancreations.top by Ahyan Creations LTD: informational content, free limits, trademarks, advertising and copyright."},
]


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
        self.category_counts = {}     # category -> published count (menu/footer)
        self.footer_guides = []       # [(title, path)] popular guides (footer)
        self.css_path = "assets/style.css"  # replaced with hashed name in main()
        self.thumbnails = {}  # slug -> external image dict, filled in main()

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
                "robots", "posts", FREE_LIMITS_SLUG, VISITORS_SLUG} | \
        {p["slug"] for p in COMPANY_PAGES}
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
            # Internal linking: related posts (exactly 3, validated below)
            # plus any tool links to existing reviews. New-topic guides may
            # cover tools without a single-tool review yet (slug null).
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


def ad_slot(site, slot_name, provider="a-ads", unit=""):
    """Display/native banner slot driven by config.json.

    Providers (both live, display/native ONLY — never popunder, social
    bar, direct link, redirect, pop-up or push code):
    - "a-ads": Ahyan's A-ADS Adaptive iframe unit 2465380, unique
      wrapper id per slot (header / native / footer).
    - "adsterra-native": Adsterra Native Banner unit 32828572
      (post/guide in-content), issued script + container div verbatim.
    - "adsterra-banner" with unit="banner_728x90" (homepage) or
      unit="banner_300x250" (posts): issued atOptions + script verbatim.
      atOptions is a page global, so at most ONE such banner is ever
      placed on a page — homepage gets 728x90, posts get 300x250.
    Every slot carries a tasteful Advertisement label and reserved
    height (CSS) so layout shift stays away; wrappers cap width at
    100% with overflow hidden so phones never scroll sideways.
    While ads are disabled, visitors see no empty placeholder box."""
    ads = site.config.get("ads", {})
    if ads.get("enabled"):
        inner, extra_cls = "", ""
        if provider == "a-ads" and "a-ads" in ads.get("providers", []):
            cfg = ads.get("a_ads", {})
            unit_id = str(cfg.get("unit_id", "")).strip()
            size = str(cfg.get("size", "Adaptive")).strip()
            if unit_id.isdigit():
                loading = "eager" if slot_name == "header-banner" else "lazy"
                inner = (
                    f'<div id="frame-{esc(slot_name)}" class="a-ads-frame" '
                    f'style="width: 100%;margin: auto;position: relative; '
                    f'z-index: 99998;">'
                    f"<iframe data-aa='{unit_id}' "
                    f"src='//acceptable.a-ads.com/{unit_id}/?size={esc(size)}' "
                    f'title="Advertisement" loading="{loading}" '
                    f"style='border:0; padding:0; width:70%; height:auto; "
                    f"overflow:hidden;display: block;margin: auto'>"
                    f"</iframe></div>")
        elif provider == "adsterra-native" and \
                "adsterra" in ads.get("providers", []):
            cfg = ads.get("adsterra", {}).get("native_banner", {})
            src = str(cfg.get("script_src", "")).strip()
            container = str(cfg.get("container_id", "")).strip()
            if src.startswith("https://") and container:
                extra_cls = " ad-slot--adsterra-native"
                inner = (
                    f'<div class="adsterra-native">'
                    f'<script async fetchpriority="high" '
                    f'data-cfasync="false" src="{esc(src)}"></script>'
                    f'<div id="{esc(container)}"></div></div>')
        elif provider == "adsterra-banner" and \
                "adsterra" in ads.get("providers", []):
            cfg = ads.get("adsterra", {}).get(unit, {})
            key = str(cfg.get("key", "")).strip()
            src = str(cfg.get("script_src", "")).strip()
            width, height = int(cfg.get("width") or 0), int(cfg.get("height") or 0)
            if key and src.startswith("https://") and width and height:
                extra_cls = f" ad-slot--adsterra-{width}x{height}"
                inner = (
                    f'<div class="adsterra-banner '
                    f'adsterra-banner--{width}x{height}">'
                    f"<script>atOptions = {{'key': '{esc(key)}', "
                    f"'format': 'iframe', 'height': {height}, "
                    f"'width': {width}, 'params': {{}}}};</script>"
                    f'<script data-cfasync="false" src="{esc(src)}">'
                    f"</script></div>")
        if inner:
            return (f'<aside class="ad-slot{extra_cls}" '
                    f'data-ad-slot="{esc(slot_name)}" '
                    f'aria-label="Advertisement">'
                    f'<span class="ad-label">Advertisement</span>{inner}</aside>')
    return (f'<!-- ad slot "{esc(slot_name)}": disabled, hidden. '
            f'Enable in config.json with DISPLAY/NATIVE banner code only. '
            f'No popunders/redirects. -->')

def json_ld(obj):
    """One <script type=application/ld+json> block. Structured data must
    describe visible, true content only — no fake ratings/reviews."""
    if isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if v is not None}
    payload = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{payload}</script>'


def person():
    return {"@type": "Person", "name": AUTHOR}


def organization(site):
    return {"@type": "Organization", "name": ORGANIZATION,
            "url": site.absolute(""),
            "logo": site.absolute("assets/favicon.svg"),
            "founder": person(),
            "email": SUPPORT_EMAIL,
            "contactPoint": {"@type": "ContactPoint",
                             "email": SUPPORT_EMAIL,
                             "contactType": "customer support"}}


def breadcrumb_ld(site, trail):
    """trail: [(name, path), ...] last item is the current page."""
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": name,
                 "item": site.absolute(path)}
                for i, (name, path) in enumerate(trail)]}


LOGO_SVG = (
    '<svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true" '
    'focusable="false"><defs><linearGradient id="brand-grad" x1="0" y1="0" '
    'x2="1" y2="1"><stop offset="0" stop-color="#4f46e5"/>'
    '<stop offset=".55" stop-color="#7c3aed"/>'
    '<stop offset="1" stop-color="#0e7490"/></linearGradient></defs>'
    '<rect width="64" height="64" rx="15" fill="url(#brand-grad)"/>'
    '<path d="M32 11 51 53h-9.8l-3.3-7.9H26.1L22.8 53H13Zm0 18.2-3.6 8.4h7.2Z" '
    'fill="#fff"/></svg>')


def brand_lockup(site):
    return (f'<a class="brand" href="{esc(site.url())}" '
            f'aria-label="{esc(site.config["site_name"])} — home">'
            f'{LOGO_SVG}<span class="brand-text">'
            f'<span class="brand-name">Ahyan Creations '
            f'<span class="brand-ltd">LTD</span></span>'
            f'<span class="brand-tag">AI &amp; Web Tools</span>'
            f'</span></a>')


def breadcrumb(site, trail):
    """trail: [(name, path or None for current page), ...]"""
    items = []
    for name, path in trail:
        if path is None:
            items.append(f'<li aria-current="page">{esc(name)}</li>')
        else:
            items.append(f'<li><a href="{esc(site.url(path))}">{esc(name)}</a></li>')
    return ('<nav class="breadcrumb" aria-label="Breadcrumb"><ol>'
            + "".join(items) + "</ol></nav>")


EYE_SVG = (
    '<svg class="view-count-icon" viewBox="0 0 24 24" aria-hidden="true" '
    'focusable="false"><path d="M12 5c5 0 9.3 3 11 7-1.7 4-6 7-11 7S2.7 16 1 12c1.7-4 6-7 11-7Zm0 '
    '2C8.2 7 4.8 9 3.2 12 4.8 15 8.2 17 12 17s7.2-2 8.8-5C19.2 9 15.8 7 12 7Zm0 '
    '1.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7Z" fill="currentColor"/></svg>')


def post_header(site, post):
    # Real-time view counter placeholder: space is reserved in CSS so
    # filling it in causes no layout shift; it stays invisible (and no
    # number is ever hard-coded) unless the /api/views Function answers.
    return f"""<header class="post-header">
<p class="post-kicker"><a class="badge" href="{esc(site.url(category_path(post['category'])))}">{esc(post['category'])}</a></p>
<h1>{esc(post['title'])}</h1>
<div class="byline">
<span class="avatar" aria-hidden="true">A</span>
<div class="byline-text">
<p class="byline-name">By {AUTHOR} · {ORGANIZATION}</p>
<p class="meta">Published <time datetime="{post_date(post)}">{post_date_human(post)}</time> ·
Updated <time datetime="{post_date(post)}">{post_date_human(post)}</time><span class="view-count" data-view-count data-slug="{esc(post['slug'])}" aria-hidden="true">{EYE_SVG}<span data-view-number></span> views</span></p>
</div>
</div>
</header>"""


def view_counter_script(site):
    """Tiny inline counter for article pages only (no per-card fetches).

    Counts once per browser session per post via sessionStorage, then
    displays the aggregate total from the Cloudflare Pages Function at
    /api/views (KV binding VIEWS). If the API is unavailable — local
    preview, binding not set up yet, offline — the placeholder simply
    stays invisible; a number is never invented. See README for the
    one-time KV setup Ahyan does in the Cloudflare dashboard."""
    api = esc(site.url("api/views"))
    return f"""<script>
(function () {{
  var el = document.querySelector("[data-view-count]");
  if (!el || !window.fetch) return;
  var slug = el.getAttribute("data-slug");
  var key = "viewed:" + slug;
  var counted = false;
  try {{ counted = sessionStorage.getItem(key) === "1"; }} catch (e) {{}}
  var request = counted
    ? fetch("{api}?slug=" + encodeURIComponent(slug),
            {{ credentials: "same-origin" }})
    : fetch("{api}", {{ method: "POST", credentials: "same-origin",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ slug: slug }}) }});
  request.then(function (res) {{
    if (!res.ok) throw new Error("views unavailable");
    return res.json();
  }}).then(function (data) {{
    if (!data || typeof data.views !== "number") return;
    try {{ sessionStorage.setItem(key, "1"); }} catch (e) {{}}
    el.querySelector("[data-view-number]").textContent =
      data.views.toLocaleString();
    el.removeAttribute("aria-hidden");
    el.classList.add("is-visible");
  }}).catch(function () {{ /* counter offline: stay hidden, no fake count */ }});
}})();
</script>
"""


def visitor_beacon_script(site):
    """Tiny sitewide visitor beacon (every page, via layout()).

    Counts one visitor per browser session (sessionStorage flag) for
    the public /visitors statistics, then heartbeats every 240s while
    the page is visible so "visitors now" (active in the last
    5 minutes) stays honest. The session id is a random anonymous
    token kept only in sessionStorage; the server stores aggregate
    counters plus a 5-minute active marker — no IP address or other
    personal data (see functions/api/visitors.js and Privacy Policy).
    Failures are silent: statistics must never break a page."""
    api = esc(site.url("api/visitors"))
    return f"""<script>
(function () {{
  if (!window.fetch) return;
  var sid = null, counted = false;
  try {{
    sid = sessionStorage.getItem("visitor-sid");
    counted = sessionStorage.getItem("visitor-counted") === "1";
    if (!sid) {{
      sid = (window.crypto && crypto.randomUUID)
        ? crypto.randomUUID()
        : "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
      sessionStorage.setItem("visitor-sid", sid);
    }}
  }} catch (e) {{}}
  if (!sid) return;
  function ping(visit) {{
    if (!visit) {{
      try {{
        var last = Number(sessionStorage.getItem("visitor-last-ping") || 0);
        if (Date.now() - last < 180000) return Promise.resolve(null);
      }} catch (e) {{}}
    }}
    try {{ sessionStorage.setItem("visitor-last-ping", String(Date.now())); }} catch (e) {{}}
    return fetch("{api}", {{ method: "POST", credentials: "same-origin",
      keepalive: true, headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ sid: sid, visit: visit }}) }})
      .then(function (res) {{
        if (visit && res.ok) {{
          try {{ sessionStorage.setItem("visitor-counted", "1"); }} catch (e) {{}}
        }}
        return res;
      }}).catch(function () {{ /* statistics offline: stay silent */ }});
  }}
  window.__visitorBeacon = ping(!counted);
  setInterval(function () {{
    if (document.visibilityState === "visible") ping(false);
  }}, 240000);
  document.addEventListener("visibilitychange", function () {{
    if (document.visibilityState === "visible") ping(false);
  }});
}})();
</script>
"""


def thumb_for(site, post):
    return site.thumbnails.get(post["slug"]) or {}


def default_thumb(site):
    return site.thumbnails.get("_default") or {}


def hero_image(site, post):
    """Article hero: external free-license image specific to the title
    (content/thumbnails.json). Hides itself gracefully if the remote
    host ever fails; aspect-ratio reserves space (no CLS)."""
    thumb = thumb_for(site, post)
    if not thumb.get("image_url"):
        return ""
    credit = ""
    if thumb.get("credit"):
        label = esc(thumb["credit"])
        if thumb.get("source_page"):
            label = (f'<a href="{esc(thumb["source_page"])}" '
                     f'rel="nofollow noopener" target="_blank">{label}</a>')
        credit = f'<figcaption class="hero-credit">{label}</figcaption>'
    return f"""<figure class="post-hero">
<img src="{esc(thumb['image_url'])}" alt="{esc(thumb.get('alt') or post['title'])}"
width="{int(thumb.get('width') or 1200)}" height="{int(thumb.get('height') or 630)}"
fetchpriority="high" decoding="async" referrerpolicy="no-referrer"
onerror="this.closest('figure').style.display='none'">
{credit}
</figure>
"""


def web_page_ld(site, post, canonical):
    """WebPage node for an article: ties the Article's
    mainEntityOfPage @id to a described page in the WebSite."""
    return {"@context": "https://schema.org", "@type": "WebPage",
            "@id": canonical, "url": canonical, "name": post["title"],
            "description": post["meta_description"], "inLanguage": "en",
            
            "author": person(), "publisher": organization(site),
            "isPartOf": {"@type": "WebSite",
                         "name": site.config["site_name"],
                         "url": site.absolute("")}}


def faq_items(faqs):
    return "\n".join(
        f'<div class="faq-item"><h3>{esc(q)}</h3>\n<p>{esc(a)}</p></div>'
        for q, a in faqs)



MENU_SCRIPT = """<script>
(function () {
  var menu = document.querySelector('.site-menu');
  if (!menu) return;
  var button = menu.querySelector('.menu-button');
  function sync() {
    if (button) button.setAttribute('aria-expanded',
      menu.open ? 'true' : 'false');
  }
  menu.addEventListener('toggle', sync);
  sync();
  document.addEventListener('click', function (ev) {
    if (menu.open && !menu.contains(ev.target)) menu.open = false;
  });
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && menu.open) {
      menu.open = false;
      if (button) button.focus();
    }
  });
  menu.querySelectorAll('a').forEach(function (link) {
    link.addEventListener('click', function () { menu.open = false; });
  });
})();
</script>
"""


def site_menu(site):
    """Header Menu Bar (right): native <details> so every link is
    reachable without JS; the inline script only adds Esc /
    click-outside / aria-expanded polish."""
    counts = site.category_counts or {}
    cat_items = "\n".join(
        f'<li><a class="menu-link" href="{esc(site.url(category_path(c)))}" '
        f'style="--cat:{CATEGORY_STYLE.get(c, ("#4338ca",))[0]}">'
        f'{category_icon(c)}<span class="menu-link-text">{esc(c)}</span>'
        f'<span class="menu-count">{counts.get(c, "")}</span></a></li>'
        for c in site.categories)
    return f"""<details class="site-menu">
<summary class="menu-button" aria-expanded="false" aria-controls="site-menu-panel" aria-label="Open menu"><span class="menu-bars" aria-hidden="true"><span></span><span></span><span></span></span><span class="menu-label">Menu</span></summary>
<nav class="menu-panel" id="site-menu-panel" aria-label="Menu">
<p class="menu-heading">Categories</p>
<ul class="menu-list menu-list--categories">
<li><a class="menu-link menu-link--home" href="{esc(site.url())}"><span class="menu-link-text">Home</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
{cat_items}
</ul>
<hr class="menu-divider">
<p class="menu-heading">Company</p>
<ul class="menu-list menu-list--company">
<li><a class="menu-link" href="{esc(site.url('about-us'))}"><span class="menu-link-text">About Us</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
<li><a class="menu-link" href="{esc(site.url('privacy-policy'))}"><span class="menu-link-text">Privacy Policy</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
<li><a class="menu-link" href="{esc(site.url('terms-of-service'))}"><span class="menu-link-text">Terms and Conditions</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
<li><a class="menu-link" href="{esc(site.url(FREE_LIMITS_SLUG))}"><span class="menu-link-text">Free Limits Index</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
<li><a class="menu-link" href="{esc(site.url(VISITORS_SLUG))}"><span class="menu-link-text">Visitors</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
<li><a class="menu-link menu-link--cta" href="{esc(site.url('contact-us'))}"><span class="menu-link-text">Contact Us</span><span class="menu-count" aria-hidden="true">\u2192</span></a></li>
</ul>
</nav>
</details>"""


def layout(site, *, title, meta_description, path, body, noindex=False,
           og_type="website", structured_data=(), article_section=None,
           body_class="", body_end="", og_image=None, article_date=None):
    canonical = site.absolute(path)
    robots = ("noindex,follow" if noindex else
              "index,follow,max-image-preview:large,max-snippet:-1")
    header_ad = ad_slot(site, "header-banner")
    footer_ad = ad_slot(site, "footer-banner")
    article_meta = ""
    if og_type == "article":
        article_meta = (
            f'<meta property="article:published_time" '
            f'content="{article_date or PUBLISH_DATE}T00:00:00+00:00">\n'
            f'<meta property="article:modified_time" '
            f'content="{article_date or PUBLISH_DATE}T00:00:00+00:00">\n'
            f'<meta property="article:section" content="{esc(article_section or "")}">\n'
            f'<meta property="article:author" content="{AUTHOR}">\n')
    og_image_meta = ""
    twitter_card = "summary"
    if og_image and og_image.get("image_url"):
        twitter_card = "summary_large_image"
        og_image_meta = (
            f'<meta property="og:image" content="{esc(og_image["image_url"])}">\n'
            f'<meta property="og:image:width" content="{int(og_image.get("width") or 1200)}">\n'
            f'<meta property="og:image:height" content="{int(og_image.get("height") or 630)}">\n'
            f'<meta property="og:image:alt" content="{esc(og_image.get("alt") or title)}">\n'
            f'<meta name="twitter:image" content="{esc(og_image["image_url"])}">\n'
            f'<meta name="twitter:image:alt" content="{esc(og_image.get("alt") or title)}">\n')
    ld_blocks = "\n".join(json_ld(obj) for obj in structured_data)
    if ld_blocks:
        ld_blocks += "\n"
    counts = site.category_counts or {}
    cat_nav = "\n".join(
        f'<li><a href="{esc(site.url(category_path(c)))}">'
        f'{esc(c)}<span class="footer-count">{counts.get(c, "")}</span>'
        f'</a></li>' for c in site.categories)
    popular_nav = "\n".join(
        f'<li><a href="{esc(site.url(path))}">{esc(title)}</a></li>'
        for title, path in site.footer_guides)
    return f"""<!DOCTYPE html>
<html lang="{esc(site.config.get('language', 'en'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(meta_description)}">
<meta name="author" content="{AUTHOR}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(site.config['site_name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(meta_description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="en_US">
{og_image_meta}{article_meta}<meta name="twitter:card" content="{twitter_card}">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(meta_description)}">
<meta name="theme-color" content="#0a1633">
<link rel="icon" href="{esc(site.url('assets/favicon.svg'))}" type="image/svg+xml">
<link rel="alternate" type="application/rss+xml" title="{esc(site.config['site_name'])} — latest tool guides" href="{esc(site.url('feed.xml'))}">
<link rel="stylesheet" href="{esc(site.url(site.css_path))}">
{ld_blocks}</head>
<body class="{esc(body_class)}">
<a class="skip-link" href="#main">Skip to content</a>
<header class="site-header">
<div class="header-inner">
{brand_lockup(site)}
{site_menu(site)}
</div>
</header>
<div class="ad-wrap">{header_ad}</div>
<main id="main" class="site-main">
{body}
</main>
<div class="ad-wrap">{footer_ad}</div>
<footer class="site-footer">
<div class="footer-inner">
<div class="footer-grid">
<div class="footer-brand">
{brand_lockup(site)}
<p class="footer-tagline">Clear, honest guides to AI &amp; web tools — what each free plan really includes, checked against official pages before you pay.</p>
<p class="footer-email"><a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a></p>
<ul class="footer-stats">
<li><strong>{sum(counts.values()) or 140}</strong><span>guides</span></li>
<li><strong>{len(site.categories) or 9}</strong><span>categories</span></li>
<li><strong>Free limits</strong><span>verified {PUBLISH_DATE_HUMAN}</span></li>
</ul>
</div>
<nav class="footer-col" aria-label="Categories"><h2>Categories</h2><ul class="footer-list">
{cat_nav}
</ul></nav>
<nav class="footer-col footer-col--popular" aria-label="Popular guides"><h2>Popular guides</h2><ul class="footer-list">
{popular_nav}
</ul></nav>
<nav class="footer-col" aria-label="Company"><h2>Company</h2><ul class="footer-list">
<li><a href="{esc(site.url('about-us'))}">About Us</a></li>
<li><a href="{esc(site.url('privacy-policy'))}">Privacy Policy</a></li>
<li><a href="{esc(site.url('terms-of-service'))}">Terms and Conditions</a></li>
<li><a href="{esc(site.url('contact-us'))}">Contact Us</a></li>
</ul></nav>
<div class="footer-col"><h2>Explore</h2><ul class="footer-list">
<li><a href="{esc(site.url(FREE_LIMITS_SLUG))}">Free Limits Index</a></li>
<li><a href="{esc(site.url(VISITORS_SLUG))}">Visitors</a></li>
<li><a href="{esc(site.url())}#all-posts">Search all guides</a></li>
<li><a href="{esc(site.url('sitemap.xml'))}">Sitemap</a></li>
<li><a href="{esc(site.url('feed.xml'))}">RSS feed</a></li>
<li><a href="{esc(site.url('posts.json'))}">Posts index (JSON)</a></li>
</ul></div>
</div>
<div class="footer-bottom">
<p>© 2026 {ORGANIZATION}. All rights reserved. Founded by {AUTHOR}.</p>
<p class="footer-bottom-mail"><a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a></p>
</div>
</div>
</footer>
{MENU_SCRIPT}{visitor_beacon_script(site)}{body_end}</body>
</html>
"""


# Per-category accent colour + line icon for the homepage showcase.
# Icons are simple inline SVGs (stroke = currentColor), no external assets.
CATEGORY_STYLE = {
    "AI Chat & Writing": ("#6366f1",
        '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>'),
    "AI Image Generation": ("#db2777",
        '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>'),
    "AI Productivity & Research": ("#0e7490",
        '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>'),
    "AI Video & Audio": ("#9333ea",
        '<polygon points="6 3 20 12 6 21 6 3"/>'),
    "Design & Media": ("#ea580c",
        '<path d="M12 19l7-7 3 3-7 7-3-3z"/><path d="m18 13-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/><circle cx="11" cy="11" r="2"/>'),
    "File & Utility Tools": ("#059669",
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 15h6M9 11h2"/>'),
    "Guides & How-Tos": ("#b45309",
        '<circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>'),
    "SEO & Marketing": ("#2563eb",
        '<path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/>'),
    "Web Development Tools": ("#0891b2",
        '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>'),
}


def category_icon(category):
    colour, paths = CATEGORY_STYLE.get(category, ("#4338ca", ""))
    return (f'<span class="category-icon" style="--cat:{colour}" '
            f'aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round" focusable="false">{paths}</svg></span>')


def post_card(site, post, eager=False):
    badge = ' <span class="badge badge--draft">Draft sample</span>' if post["status"] == "draft" else ""
    kind = "Guide" if post_type(post) == "guide" else "Review"
    thumb = thumb_for(site, post)
    media = ""
    if thumb.get("image_url"):
        loading = "eager" if eager else "lazy"
        media = f"""<a class="card-media" href="{esc(site.url(post_path(post)))}" tabindex="-1" aria-hidden="true">
<img src="{esc(thumb['image_url'])}" alt="{esc(thumb.get('alt') or post['title'])}"
width="800" height="420" loading="{loading}" decoding="async"
referrerpolicy="no-referrer" onerror="this.closest('.card-media').style.display='none'">
</a>
"""
    # Search haystack beyond the visible card text: tool name plus the
    # tools/alternatives named inside the post, so "notion" finds the
    # Notion-alternatives guide as well as the Notion review.
    extra = [post.get("tool_name", "")]
    extra += [t.get("name", "") for t in post.get("tools", [])]
    extra += [a.get("name", "") for a in post.get("alternatives", [])]
    search_text = " ".join([post["title"], post["category"], kind] + extra).lower()
    colour = CATEGORY_STYLE.get(post["category"], ("#4338ca",))[0]
    return f"""<article class="card" style="--cat:{colour}" data-category="{esc(post['category'])}" data-kind="{kind.lower()}" data-search="{esc(search_text)}">
{media}<p class="card-kicker"><span class="badge">{esc(post['category'])}</span>{badge}</p>
<h3><a href="{esc(site.url(post_path(post)))}">{esc(post['title'])}</a></h3>
<p class="card-desc">{esc(post['meta_description'])}</p>
<p class="card-meta"><span class="card-kind">{kind}</span><span aria-hidden="true">·</span><time datetime="{post_date(post)}">{post_date_human(post)}</time></p>
</article>"""


def home_search_script(total):
    """Live homepage search + 10-per-page pager.

    Progressive enhancement: without JS every card stays visible and
    the form submits ?q=…, which this script also reads on load
    (SearchAction target). With JS, exactly 10 cards show at a time;
    "Load More" moves to the next 10 and "Previous" back 10 (pager
    style, per Ahyan's instruction). Filtering resets to page 1 and
    pagination applies to the filtered, relevance-ranked results."""
    return """<script>
(function () {
  var input = document.getElementById('site-search');
  var form = document.getElementById('search-form');
  var grid = document.getElementById('all-posts-grid');
  if (!input || !grid) return;
  var cards = Array.prototype.slice.call(grid.querySelectorAll('.card'));
  var count = document.getElementById('result-count');
  var heroCount = document.getElementById('search-count');
  var clearBtn = document.getElementById('clear-filters');
  var empty = document.getElementById('no-results');
  var pager = document.getElementById('posts-pager');
  var prevBtn = document.getElementById('prev-page');
  var nextBtn = document.getElementById('next-page');
  var pageStatus = document.getElementById('page-status');
  var total = cards.length;
  var PER_PAGE = 10;
  var matches = cards.slice();
  var page = 1;
  var reduced = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  cards.forEach(function (card, i) {
    card._index = i;
    card._search = card.getAttribute('data-search') || '';
    var h = card.querySelector('h3');
    card._title = h ? h.textContent.toLowerCase() : '';
    card._haystack = (card._search + ' ' + card.textContent).toLowerCase();
  });
  function renderPage() {
    var pages = Math.max(1, Math.ceil(matches.length / PER_PAGE));
    if (page > pages) page = pages;
    if (page < 1) page = 1;
    var start = (page - 1) * PER_PAGE;
    var slice = matches.slice(start, start + PER_PAGE);
    cards.forEach(function (card) { card.hidden = true; card.style.order = ''; });
    slice.forEach(function (card, i) {
      card.hidden = false;
      card.style.order = String(i);
      card.classList.add('in');
    });
    var label = matches.length === 0 ?
      'Showing 0 of ' + total + ' guides' :
      'Showing ' + (start + 1) + '\u2013' + (start + slice.length) +
      ' of ' + matches.length + ' guides';
    if (count) count.textContent = label;
    var filtering = !!input.value.trim();
    if (heroCount) heroCount.textContent = filtering ?
      matches.length + ' of ' + total + ' guides match' : '';
    if (empty) empty.hidden = matches.length !== 0;
    if (clearBtn) clearBtn.hidden = !filtering;
    if (pager) pager.hidden = matches.length === 0;
    if (pageStatus) {
      pageStatus.textContent = matches.length === 0 ? '' :
        'Page ' + page + ' of ' + pages + ' \u00b7 Showing ' +
        (start + 1) + '\u2013' + (start + slice.length) + ' of ' +
        matches.length + ' guides';
    }
    if (prevBtn) prevBtn.disabled = page <= 1;
    if (nextBtn) nextBtn.disabled = page >= pages;
  }
  function apply() {
    var query = input.value.trim().toLowerCase();
    var terms = query.split(/\\s+/).filter(Boolean);
    matches = cards.filter(function (card) {
      return terms.every(function (t) {
        return card._haystack.indexOf(t) !== -1;
      });
    });
    if (terms.length) {
      /* Relevance: title matches first, then tool/alternative
         mentions, then excerpt-only matches. */
      matches.forEach(function (card) {
        var score = 0;
        if (card._title.indexOf(query) !== -1) score += 50;
        terms.forEach(function (t) {
          if (card._title.indexOf(t) !== -1) score += 10;
          else if (card._search.indexOf(t) !== -1) score += 4;
          else score += 1;
        });
        card._score = score;
      });
      matches.sort(function (a, b) {
        return (b._score - a._score) || (a._index - b._index);
      });
    } else {
      matches.sort(function (a, b) { return a._index - b._index; });
    }
    page = 1;
    renderPage();
    try {
      var url = new URL(window.location.href);
      if (input.value.trim()) url.searchParams.set('q', input.value.trim());
      else url.searchParams.delete('q');
      window.history.replaceState(null, '', url);
    } catch (e) { /* file:// preview */ }
  }
  function scrollToGrid() {
    var section = document.getElementById('all-posts');
    if (section) section.scrollIntoView({
      behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  }
  if (nextBtn) nextBtn.addEventListener('click', function () {
    page += 1; renderPage(); scrollToGrid();
  });
  if (prevBtn) prevBtn.addEventListener('click', function () {
    page -= 1; renderPage(); scrollToGrid();
  });
  input.addEventListener('input', apply);
  if (form) form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    apply();
    scrollToGrid();
  });
  if (clearBtn) clearBtn.addEventListener('click', function () {
    input.value = '';
    apply();
    input.focus();
  });
  var q = '';
  try { q = new URLSearchParams(window.location.search).get('q') || ''; }
  catch (e) { q = ''; }
  if (q) input.value = q;
  apply();
  if (q) scrollToGrid();
  /* Reveal-on-scroll (content is visible without JS; reduced-motion
     users and old browsers simply never get the .reveal class). */
  if (!reduced && 'IntersectionObserver' in window) {
    var targets = document.querySelectorAll(
      '.home-section .section-head, .cta-band');
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('in');
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px' });
    targets.forEach(function (el) {
      el.classList.add('reveal');
      io.observe(el);
    });
  }
})();
</script>
"""

def render_home(site, posts, categories):
    published = [p for p in posts if p["status"] == "published"]
    guides = [p for p in published if post_type(p) == "guide"]
    counts = Counter(p["category"] for p in published)
    total = len(published)
    # Every published post on the homepage: the Best-Free/How-To
    # guides first, then reviews grouped by category, title order inside.
    ordered = sorted(
        published,
        key=lambda p: (0 if post_type(p) == "guide" else 1,
                       p["category"].lower(), p["title"].lower()))
    all_cards = "\n".join(
        post_card(site, p, eager=(i < 10)) for i, p in enumerate(ordered))
    home_ad = ad_slot(site, "home-banner", provider="adsterra-banner",
                      unit="banner_728x90")
    search_icon = ('<svg class="search-icon" viewBox="0 0 24 24" fill="none" '
                   'stroke="currentColor" stroke-width="2.2" '
                   'stroke-linecap="round" aria-hidden="true" '
                   'focusable="false"><circle cx="11" cy="11" r="7"/>'
                   '<path d="m21 21-4.3-4.3"/></svg>')
    body = f"""<section class="hero">
<p class="hero-eyebrow"><span class="badge">AI &amp; Web Tools</span></p>
<h1>AI &amp; Web Tools, <span class="gradient-text">explained plainly</span></h1>
<p class="hero-lede">{esc(site.config['site_description'])}</p>
<form class="search-card" id="search-form" role="search" method="get" action="{esc(site.url())}">
<label class="search-label" for="site-search">Search all {total} guides</label>
<div class="search-row">
{search_icon}
<input id="site-search" name="q" type="search" autocomplete="off"
placeholder="Search {total} guides\u2026"
aria-describedby="search-hint">
<button type="submit" class="btn btn-primary search-submit">Search</button>
</div>
<p class="search-hint" id="search-hint">Try a tool name, a job like \u201cbackground remover\u201d, or a category. <span id="search-count" class="search-count" aria-live="polite"></span>
<button type="button" id="clear-filters" class="clear-filters" hidden>Clear search</button></p>
</form>
<ul class="hero-stats">
<li><strong>{total}</strong><span>published guides</span></li>
<li><strong>{len(guides)}</strong><span>best-free &amp; how-to guides</span></li>
<li><strong>{len(categories)}</strong><span>categories</span></li>
<li><strong>Verified</strong><span>free limits checked December 2026</span></li>
</ul>
</section>
{home_ad}
<section class="home-section all-posts" id="all-posts" aria-labelledby="all-posts-heading">
<div class="section-head"><p class="section-eyebrow">The full library</p>
<h2 id="all-posts-heading">All guides &amp; reviews</h2>
<p>Every one of the {total} published posts \u2014 {len(guides)} best-free and how-to guides first, then tool reviews by category. Use the search bar above to narrow it down.</p></div>
<p class="result-line"><span id="result-count" aria-live="polite">Showing {total} of {total} guides</span></p>
<div class="grid" id="all-posts-grid">
{all_cards}
</div>
<nav class="pager" id="posts-pager" aria-label="Posts pages" hidden>
<button type="button" class="btn btn-ghost pager-btn pager-prev" id="prev-page" disabled>Previous</button>
<p class="pager-status" id="page-status" aria-live="polite">Page 1 of {(total + 9) // 10} \u00b7 Showing 1\u201310 of {total} guides</p>
<button type="button" class="btn btn-primary pager-btn pager-next" id="next-page">Load More</button>
</nav>
<div class="no-results" id="no-results" hidden>
<h3>No guides match that search</h3>
<p>Try a shorter word, a tool name like \u201cCanva\u201d, or clear the search to see all {total} guides again.</p>
</div>
</section>
<section class="cta-band" aria-labelledby="cta-heading">
<h2 id="cta-heading">Honest limits, before you pay</h2>
<p>Every guide states what the free plan really includes \u2014 watermarks, caps and commercial-use rules included \u2014 checked against the tool\u2019s official pages.</p>
<p class="hero-actions">
<a class="btn btn-light" href="{esc(site.url(FREE_LIMITS_SLUG))}">Free Limits Index</a>
<a class="btn btn-outline-light" href="{esc(site.url('about-us'))}">About {ORGANIZATION}</a>
<a class="btn btn-outline-light" href="{esc(site.url('contact-us'))}">Contact Us</a>
</p>
</section>"""
    structured = [
        {"@context": "https://schema.org", "@type": "WebSite",
         "name": site.config["site_name"], "url": site.absolute(""),
         "description": site.config["site_description"], "inLanguage": "en",
         "publisher": organization(site),
         "potentialAction": {
             "@type": "SearchAction",
             "target": {"@type": "EntryPoint",
                        "urlTemplate": site.absolute("") +
                        "?q={search_term_string}"},
             "query-input": "required name=search_term_string"}},
        {"@context": "https://schema.org", **organization(site)},
    ]
    return layout(site, title=f"{site.config['site_name']} | AI & Web Tool Guides",
                  meta_description=site.config["site_description"], path="", body=body,
                  structured_data=structured, body_class="page-home",
                  og_image=default_thumb(site),
                  body_end=home_search_script(total))


def render_category(site, category, posts):
    cards = "\n".join(post_card(site, p) for p in posts)
    count = len([p for p in posts if p["status"] == "published"])
    cat_path = category_path(category)
    description = (f"Best free tools and how-to guides: honest free limits, "
                   f"step-by-step instructions, comparisons and alternatives."
                   if category == "Guides & How-Tos" else
                   f"{category} guides: features, how to use each tool, "
                   f"free limits, pros and cons, and free alternatives.")
    body = f"""{breadcrumb(site, [("Home", ""), (category, None)])}
<header class="page-band">
<p class="post-kicker"><span class="badge">Category</span></p>
<h1>{esc(category)}</h1>
<p class="page-band-lede">{esc(description)}</p>
<p class="page-band-meta">{count} published guides · Free limits verified {PUBLISH_DATE_HUMAN}</p>
</header>
<div class="grid">
{cards}
</div>"""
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
                  structured_data=structured, body_class="page-category",
                  og_image=default_thumb(site))


def bullet_list(items, cls="check-list"):
    return (f'<ul class="{cls}">\n'
            + "\n".join(f"<li>{esc(i)}</li>" for i in items) + "\n</ul>")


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
    in_content_ad = ad_slot(site, "in-content-native",
                            provider="adsterra-native")
    native_ad = ad_slot(site, "native-banner")
    banner_ad = ad_slot(site, "pre-related-banner",
                        provider="adsterra-banner", unit="banner_300x250")
    intro = "\n".join(f"<p>{esc(p)}</p>" for p in post["intro"])
    steps = '<ol class="steps">\n' + "\n".join(f"<li>{esc(s)}</li>" for s in post["how_to_use"]) + "\n</ol>"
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
    faq_html = faq_items(faqs)
    # Section order is fixed by the blueprint:
    # Intro -> Key Features -> How to Use -> Free Limits -> Pros/Cons ->
    # 3 Free Alternatives table -> Official Link (nofollow) -> Related Posts.
    body = f"""{breadcrumb(site, [("Home", ""), (post['category'], category_path(post['category'])), (post['tool_name'], None)])}
<article class="post">
{post_header(site, post)}
{hero_image(site, post)}{draft_note}<section class="article-section" aria-labelledby="intro"><h2 id="intro">Introduction</h2>
{intro}
</section>
{in_content_ad}
<section class="article-section" aria-labelledby="features"><h2 id="features">Key Features</h2>
{bullet_list(post['features'])}
</section>
<section class="article-section" aria-labelledby="how-to"><h2 id="how-to">How to Use {esc(post['tool_name'])}</h2>
{steps}
</section>
<section class="article-section" aria-labelledby="free-limits"><h2 id="free-limits">Free Limits</h2>
{bullet_list(post['free_limits'])}
</section>
<section class="article-section" aria-labelledby="pros-cons"><h2 id="pros-cons">Pros and Cons</h2>
<div class="pros-cons">
<div class="pc-card pc-card--pros"><h3>Pros</h3>
{bullet_list(post['pros'], "pc-list")}
</div>
<div class="pc-card pc-card--cons"><h3>Cons</h3>
{bullet_list(post['cons'], "pc-list")}
</div>
</div>
</section>
{native_ad}
<section class="article-section" aria-labelledby="alternatives"><h2 id="alternatives">3 Free Alternatives to {esc(post['tool_name'])}</h2>
<div class="table-wrap"><table>
<caption>Three free alternatives to {esc(post['tool_name'])} compared</caption>
<thead><tr><th scope="col">Alternative</th><th scope="col">Why consider it</th></tr></thead>
<tbody>
{chr(10).join(alt_rows)}
</tbody></table></div>
</section>
<section class="article-section" aria-labelledby="official"><h2 id="official">Official Link</h2>
<p class="official-action"><a class="btn btn-primary" href="{esc(post['official_url'])}" rel="nofollow noopener" target="_blank">Visit the official {esc(post['tool_name'])} website <span aria-hidden="true">↗</span></a></p>
</section>
<section class="article-section" aria-labelledby="faq"><h2 id="faq">Frequently Asked Questions</h2>
{faq_html}
</section>
{banner_ad}
<section class="article-section" aria-labelledby="related"><h2 id="related">Related Posts</h2>
<div class="grid grid--related">
{related_cards}
</div>
</section>
</article>"""
    canonical = site.absolute(post_path(post))
    structured = [
        web_page_ld(site, post, canonical),
        {"@context": "https://schema.org", "@type": "Article",
         "headline": post["title"], "description": post["meta_description"],
         "author": person(), "publisher": organization(site),
         "datePublished": post_date(post), "dateModified": post_date(post),
         "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
         "image": ({"@type": "ImageObject",
                    "url": thumb_for(site, post)["image_url"],
                    "width": int(thumb_for(site, post).get("width") or 1200),
                    "height": int(thumb_for(site, post).get("height") or 630),
                    "caption": thumb_for(site, post).get("alt") or post["title"]}
                   if thumb_for(site, post).get("image_url") else None),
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
                  structured_data=structured, article_section=post["category"],
                  body_class="page-post",
                  body_end=view_counter_script(site),
                  og_image=thumb_for(site, post), article_date=post_date(post))



def render_guide(site, post, by_slug):
    """Listicle/how-to guide: intro, quick picks, recommended tools with
    honest free limits + internal review links + nofollow official links,
    steps, comparison table, choosing tips, FAQ, related posts."""
    in_content_ad = ad_slot(site, "in-content-native",
                            provider="adsterra-native")
    native_ad = ad_slot(site, "native-banner")
    banner_ad = ad_slot(site, "pre-related-banner",
                        provider="adsterra-banner", unit="banner_300x250")
    intro = "\n".join(f"<p>{esc(p)}</p>" for p in post["intro"])
    tool_blocks, rows = [], []
    for tool in post["tools"]:
        links = []
        if tool.get("slug") in by_slug:
            links.append(f'<a class="btn btn-ghost btn-small" href="{esc(site.url(post_path(by_slug[tool["slug"]])))}">'
                         f'Read our {esc(tool["name"])} review</a>')
        links.append(f'<a class="btn btn-primary btn-small" href="{esc(tool["official_url"])}" rel="nofollow noopener" '
                     f'target="_blank">Official {esc(tool["name"])} website <span aria-hidden="true">↗</span></a>')
        tool_blocks.append(
            f'<article class="tool-card"><h3>{esc(tool["name"])}</h3>\n'
            f"<p>{esc(tool['best_for'])}</p>\n"
            f'<p class="tool-limits"><strong>Free limits:</strong> {esc(tool["free_limits"])}</p>\n'
            f'<p class="tool-actions">{" ".join(links)}</p></article>')
        name = esc(tool["name"])
        if tool.get("slug") in by_slug:
            name = f'<a href="{esc(site.url(post_path(by_slug[tool["slug"]])))}">{name}</a>'
        rows.append(f'<tr><th scope="row">{name}</th><td>{esc(tool["best_for"])}</td>'
                    f'<td>{esc(tool["free_limits"])}</td></tr>')
    steps = '<ol class="steps">\n' + "\n".join(f"<li>{esc(x)}</li>" for x in post["steps"]) + "\n</ol>"
    related_cards = "\n".join(post_card(site, by_slug[slug]) for slug in post["related"])
    faqs = post_faqs(post)
    faq_html = faq_items(faqs)
    steps_heading = "Step by Step" if post["title"].startswith("How to") else "How to Choose and Use Them"
    label = post.get("breadcrumb_label") or post["title"]
    body = f"""{breadcrumb(site, [("Home", ""), (post['category'], category_path(post['category'])), (label, None)])}
<article class="post">
{post_header(site, post)}
{hero_image(site, post)}<section class="article-section" aria-labelledby="intro"><h2 id="intro">Introduction</h2>
{intro}
</section>
<section class="article-section" aria-labelledby="quick-picks"><h2 id="quick-picks">Quick Picks</h2>
{bullet_list(post['quick_picks'])}
</section>
{in_content_ad}
<section class="article-section" aria-labelledby="recommended-tools"><h2 id="recommended-tools">Recommended Tools</h2>
{chr(10).join(tool_blocks)}
</section>
<section class="article-section" aria-labelledby="steps"><h2 id="steps">{steps_heading}</h2>
{steps}
</section>
{native_ad}
<section class="article-section" aria-labelledby="comparison"><h2 id="comparison">Comparison Table</h2>
<div class="table-wrap"><table>
<caption>Recommended tools compared: best use and free limits (verified {post_date_human(post)})</caption>
<thead><tr><th scope="col">Tool</th><th scope="col">Best for</th><th scope="col">Free limits</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table></div>
</section>
<section class="article-section" aria-labelledby="choosing-tips"><h2 id="choosing-tips">Choosing Tips</h2>
{bullet_list(post['choosing_tips'])}
</section>
<section class="article-section" aria-labelledby="faq"><h2 id="faq">Frequently Asked Questions</h2>
{faq_html}
</section>
{banner_ad}
<section class="article-section" aria-labelledby="related"><h2 id="related">Related Posts</h2>
<div class="grid grid--related">
{related_cards}
</div>
</section>
</article>"""
    canonical = site.absolute(post_path(post))
    structured = [
        web_page_ld(site, post, canonical),
        {"@context": "https://schema.org", "@type": "Article",
         "headline": post["title"], "description": post["meta_description"],
         "author": person(), "publisher": organization(site),
         "datePublished": post_date(post), "dateModified": post_date(post),
         "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
         "image": ({"@type": "ImageObject",
                    "url": thumb_for(site, post)["image_url"],
                    "width": int(thumb_for(site, post).get("width") or 1200),
                    "height": int(thumb_for(site, post).get("height") or 630),
                    "caption": thumb_for(site, post).get("alt") or post["title"]}
                   if thumb_for(site, post).get("image_url") else None),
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
                  structured_data=structured, article_section=post["category"],
                  body_class="page-post",
                  body_end=view_counter_script(site),
                  og_image=thumb_for(site, post), article_date=post_date(post))


def _sections_html(sections):
    out = []
    for heading, blocks in sections:
        out.append(f'<section class="article-section" aria-labelledby="{slugify(heading)}">'
                   f'<h2 id="{slugify(heading)}">{esc(heading)}</h2>')
        for block in blocks:
            if isinstance(block, list):
                out.append(bullet_list(block))
            else:
                out.append(f"<p>{block}</p>")
        out.append("</section>")
    return "\n".join(out)


def _mail_link():
    return (f'<a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>')


def company_page_body(site, page):
    slug = page["slug"]
    if slug == "about-us":
        sections = [
            ("Who we are", [
                f"{ORGANIZATION} is an independent publishing company founded "
                f"and run by {AUTHOR}. This website, ahyancreations.top, is "
                "our home for practical guides to AI and web tools: what each "
                "tool does, how to use it, where its free plan ends, and which "
                "free alternatives are worth comparing before you pay for "
                "anything.",
                "We started this site because tool pricing pages are often "
                "hard to read and free limits are frequently buried, vague or "
                "out of date. A reader deciding between two tools should not "
                "have to open ten tabs and read three pricing tables to learn "
                "whether the free plan is actually usable. Our guides put "
                "that answer on one page, in plain language."]),
            ("What we cover", [
                "Our library currently holds 160 published guides across nine "
                "categories: AI chat and writing, AI image generation, AI "
                "video and audio, AI productivity and research, SEO and "
                "marketing, web development tools, design and media, file and "
                "utility tools, and a Guides &amp; How-Tos collection that "
                "compares the best free options for a specific job, such as "
                "removing a photo background, summarising a long PDF or "
                "transcribing audio to text.",
                "Every single-tool review follows the same structure so you "
                "can compare tools quickly: key features, how to use the "
                "tool, its free limits, pros and cons, three free "
                "alternatives, and a link to the official website."]),
            ("How we work", [
                "Free limits, pricing and plan rules are checked against each "
                "tool's official website and the check date is stated in the "
                "guide. Where a tool does not publish an exact cap, we say so "
                "plainly instead of guessing a number. Where a free plan is "
                "really only a trial, carries a watermark, or does not allow "
                "commercial use, we say that too, even when it makes the tool "
                "look less attractive.",
                "Tools change quickly: plans are renamed, free tiers shrink "
                "and services occasionally shut down. We revisit guides when "
                "a tool changes and update the page rather than leaving stale "
                "facts in place. If you spot something that has changed, "
                "telling us helps every reader who comes after you."]),
            ("Get in touch", [
                f"Questions, corrections and suggestions are welcome at "
                f"{_mail_link()}, or through our "
                f'<a href="{esc(site.url("contact-us"))}">Contact Us</a> page. '
                f"Thank you for reading — {AUTHOR}, founder of {ORGANIZATION}."]),
        ]
        return _sections_html(sections)
    if slug == "contact-us":
        return f"""<p>Questions about a guide, a correction to a free limit, or a
tool you would like us to cover? Write to {ORGANIZATION} using the form
below, or email us directly at {_mail_link()}.</p>
<form class="contact-form" action="https://mail.google.com/mail/" method="get" target="_blank" rel="noopener">
<input type="hidden" name="view" value="cm">
<input type="hidden" name="fs" value="1">
<input type="hidden" name="to" value="{SUPPORT_EMAIL}">
<p><label for="contact-subject">Subject</label>
<input id="contact-subject" name="su" type="text" required autocomplete="off"
placeholder="What is your message about?"></p>
<p><label for="contact-message">Message</label>
<textarea id="contact-message" name="body" rows="8" required
placeholder="Write your message here"></textarea></p>
<p><button type="submit">Send Message</button></p>
</form>
<p>Clicking <strong>Send Message</strong> opens Gmail in a new tab with your
subject and message already filled in, addressed to {SUPPORT_EMAIL} — you
just press send in Gmail. Nothing you type here is collected or stored by
this website. If you do not use Gmail, email us at {_mail_link()} from any
mail app instead.</p>"""
    if slug == "privacy-policy":
        sections = [
            ("Overview", [
                f"This Privacy Policy explains how {ORGANIZATION} "
                "(\u201cwe\u201d, \u201cus\u201d) handles information when you visit "
                "ahyancreations.top. It is effective from 13 December 2026. "
                "The short version: this is a static information website. We "
                "do not run user accounts, we do not sell personal "
                "information, and we do not collect or store the messages "
                "you write on our contact page."]),
            ("Information we collect directly", [
                "We collect no personal information directly through this "
                "website. There are no accounts, no comment forms, no "
                "newsletter sign-ups and no third-party analytics trackers "
                "installed by us. Each guide page shows a view count: when "
                "you open a guide, your browser sends that guide's "
                "identifier to our own counting endpoint, which adds one to "
                "an aggregate per-page total stored in Cloudflare KV. Only "
                "the running total per page is stored — no name, email, IP "
                "address or browsing history is recorded by the counter, "
                "and it cannot be used to identify or profile you. We "
                "also publish aggregate visitor statistics on our "
                f'<a href="{esc(site.url(VISITORS_SLUG))}">Visitors</a> '
                "page: total visitors, today's visitors, how many "
                "visitors are on the site now, visitors by country, "
                "visitors by browser or app, device type and operating "
                "system, and a last-30-days chart, counting from "
                "13 December 2026. "
                "Once per browser session your browser sends a random "
                "anonymous session identifier to our own counting "
                "endpoint, which adds one to those aggregate totals; "
                "your country is taken from Cloudflare's request "
                "metadata and stored only as a per-country total "
                "(country-level only, never a city or precise "
                "location). The browser or app, device type and "
                "operating system are worked out from the standard "
                "user-agent string your browser sends and stored only "
                "as aggregate counts per category (for example "
                "\u201cChrome: 12\u201d); no raw user-agent string is stored. "
                "While a page is open, a small heartbeat "
                "keeps that anonymous identifier marked active for "
                "five minutes so the \u201cvisitors now\u201d number is "
                "real; it then expires automatically. No IP address "
                "or other personal data is stored by this counting, "
                "and it cannot be used to identify or profile you. The "
                "contact form does not send anything to our servers: "
                "it opens your own Gmail compose window with the message "
                "pre-filled, and the email reaches us only if you choose to "
                "press send in Gmail. If you email us, we receive your email "
                "address and whatever you write, and we use it only to reply "
                "and to improve our guides."]),
            ("Server and CDN logs", [
                "This site is served through Cloudflare's content delivery "
                "network. Like most hosting and CDN providers, Cloudflare "
                "processes standard technical log data when your browser "
                "requests a page, such as your IP address, browser type, the "
                "page requested and the time of the request. This is used to "
                "deliver the site, keep it secure and prevent abuse, under "
                "Cloudflare's own privacy policy. We do not use these logs "
                "to build profiles of individual readers."]),
            ("Cookies and local storage", [
                "This website itself does not set cookies and does not use "
                "local storage to track you. To avoid counting the same "
                "reading session twice, guide pages store a small "
                "sessionStorage flag in your browser (for example "
                "\u201cviewed:chatgpt\u201d) that disappears when the browser "
                "session ends; it contains no personal information and is "
                "never sent to us. The visitor statistics use two "
                "similar sessionStorage values: a random anonymous "
                "session identifier (sent to our counting endpoint "
                "only to mark the session active for five minutes, "
                "as described above) and a flag that you have been "
                "counted once this session. Both disappear when the "
                "browser session ends. Advertising is enabled on this site (see "
                "below), and the advertising partners (A-ADS and "
                "Adsterra) may set their own cookies inside their ad "
                "frames and scripts. "
                "You can block or delete cookies at any time in your "
                "browser settings; the guides will still work normally."]),
            ("Advertising", [
                "We show display and native banner advertising from "
                "A-ADS and Adsterra to support the site. We do not use "
                "intrusive ad formats that hijack the page or send "
                "visitors elsewhere against their will. When "
                "ads are shown, A-ADS, Adsterra and their "
                "advertisers may "
                "use cookies or similar technologies to serve and measure "
                "ads, including ads based on your visits to this and other "
                "websites, under their own privacy policies: "
                '<a href="https://a-ads.com/" rel="nofollow noopener" '
                'target="_blank">A-ADS</a> and '
                '<a href="https://adsterra.com/privacy-policy-managed/" '
                'rel="nofollow noopener" target="_blank">Adsterra Privacy '
                "Policy</a>. You can limit ad personalisation through your "
                "browser's cookie controls and the choices those partners "
                "offer."]),
            ("External links", [
                "Our guides link to the official websites of the tools we "
                "cover and to other external sites. Once you leave "
                "ahyancreations.top, the privacy policy of the site you "
                "visit applies, not this one. We recommend reading the "
                "privacy policy of any tool before creating an account or "
                "uploading files to it, especially with documents, photos "
                "or recordings."]),
            ("Children's privacy", [
                "This website is written for a general audience and is not "
                "directed at children under 13. We do not knowingly collect "
                "personal information from children. If you believe a child "
                f"has emailed us personal information, contact us at "
                f"{_mail_link()} and we will delete it."]),
            ("Your choices and rights", [
                "Because we hold almost no personal data, there is usually "
                "nothing for us to disclose, correct or delete. If you have "
                "emailed us and want that correspondence deleted, or if you "
                "have any question about this policy, write to "
                f"{_mail_link()} and we will help. You can also control "
                "cookies and ad personalisation in your browser settings "
                "at any time."]),
            ("Changes to this policy", [
                "If our practices change — for example if advertising is "
                "switched on or a new service is added — we will update "
                "this page and change the effective date above. Continued "
                "use of the site after an update means you accept the "
                "revised policy."]),
            ("Contact", [
                f"{ORGANIZATION}, founded by {AUTHOR}. Email: "
                f"{_mail_link()}."]),
        ]
        return _sections_html(sections)
    # terms-of-service
    sections = [
        ("Agreement", [
            f"By using ahyancreations.top you agree to these Terms of "
            f"Service. The site is published by {ORGANIZATION}, founded by "
            f"{AUTHOR}. These terms are effective from 13 December 2026. If "
            "you do not agree with them, please do not use the site."]),
        ("Informational content", [
            "Our guides are provided for general information about AI and "
            "web tools: their features, how to use them, their free limits "
            "and free alternatives. They are not professional, legal, "
            "financial or technical advice for your specific situation, and "
            "decisions you make based on a guide are your own "
            "responsibility."]),
        ("Free limits and pricing change", [
            "Free plans, usage caps, watermarks and prices change often, "
            "and a tool can rename, restrict or withdraw a free tier at any "
            "time. We state the date each guide's facts were checked "
            "against the tool's official website, but we cannot guarantee "
            "that a limit or price is still current when you read it. "
            "Always confirm the current terms on the official website "
            "before paying, uploading important files, or relying on a "
            "tool for commercial work."]),
        ("Trademarks and third-party tools", [
            "Tool names, logos and trademarks mentioned on this site belong "
            "to their respective owners. Mentioning a tool does not imply "
            f"endorsement by its owner, and {ORGANIZATION} is not "
            "affiliated with the tools reviewed unless a guide explicitly "
            "says otherwise. Your use of any third-party tool is governed "
            "by that tool's own terms and privacy policy."]),
        ("External links", [
            "Guides link to official tool websites and other external "
            "pages. We do not control those sites and are not responsible "
            "for their content, availability, pricing or practices. "
            "External links in reviews are marked nofollow."]),
        ("Advertising disclosure", [
            "This site displays advertising from A-ADS and Adsterra "
            "(display and native banners only). Advertisers "
            "are responsible for their own ads and landing pages; seeing "
            "an ad here is not an endorsement of the advertised product."]),
        ("Acceptable use", [
            "You agree not to misuse this site: no attempts to disrupt or "
            "overload it, no scraping that harms its availability, and no "
            "use of our content to mislead others about a tool's pricing "
            "or free limits."]),
        ("Copyright", [
            f"© 2026 {ORGANIZATION}. All rights reserved. The guides, "
            "text and page design on ahyancreations.top are the property "
            f"of {ORGANIZATION}. You may link to our pages and quote short "
            "excerpts with clear attribution and a link back. Republishing "
            "full guides, or copying them into another site or product, "
            f"requires written permission — ask at {_mail_link()}."]),
        ("No warranty and limitation of liability", [
            "The site and its guides are provided \u201cas is\u201d without "
            "warranties of any kind. To the fullest extent allowed by law, "
            f"{ORGANIZATION} is not liable for losses arising from "
            "reliance on a guide, from a third-party tool's changes or "
            "outages, or from files you upload to external services."]),
        ("Changes and contact", [
            "We may update these terms as the site grows; the effective "
            "date above will change when we do. Questions about these "
            f"terms: {_mail_link()}."]),
    ]
    return _sections_html(sections)


# ---------------------------------------------------------------------
# Free Limits Index: linkable dataset page built from the 100 tool
# reviews' own verified free_limits sections. Nothing here invents a
# cap: summaries are condensed from the review text, and watermark /
# commercial-use flags appear only where the review states them.
# ---------------------------------------------------------------------

def _sentences(text):
    return [s.strip() for s in re.split(
        r"(?<=[.!?])\s+(?=[A-Z0-9\u201c\"])", str(text)) if s.strip()]


def _clean_limit_item(text):
    """Drop the 'Verified <date> against ...:' preamble of a review's
    first free-limits item, keeping the factual remainder."""
    text = str(text).strip()
    if re.match(r"(Verified|Checked)\b", text):
        colon = text.find(": ")
        semi = text.find("; ")
        cut = colon if 0 < colon <= 200 else (semi if 0 < semi <= 200 else -1)
        if cut > 0:
            text = text[cut + 2:].strip()
    return text[:1].upper() + text[1:] if text else text


def _limit_summary(post):
    parts = []
    for item in post["free_limits"][:2]:
        parts.extend(_sentences(_clean_limit_item(item)))
    if parts and re.match(r"(Verified|Checked)\b", parts[0]) \
            and "official" in parts[0].lower():
        parts = parts[1:]
    summary = ""
    for sentence in parts:
        candidate = f"{summary} {sentence}".strip()
        if summary and len(candidate) > 300:
            break
        summary = candidate
        if len(summary) >= 180:
            break
    return summary


def _flag(post, keyword, negative, positive, labels):
    sentences = [s for item in post["free_limits"]
                  for s in _sentences(item) if keyword in s.lower()]
    if not sentences:
        return labels["unstated"], ""
    text = " ".join(sentences).lower()
    text = re.sub(r"non[- ]commercial (and|or) commercial", "commercial",
                  text)
    text = re.sub(r"commercial and non[- ]commercial", "commercial", text)
    text = text.replace("without non-commercial restrictions",
                        "for commercial use")
    has_neg = bool(re.search(negative, text))
    has_pos = bool(re.search(positive, text))
    if has_neg and has_pos:
        label = labels["mixed"]
    elif has_neg:
        label = labels["negative"]
    elif has_pos:
        label = labels["positive"]
    else:
        label = labels["mentioned"]
    note = sentences[0]
    if len(note) > 240:
        note = note[:237].rsplit(" ", 1)[0] + "\u2026"
    return label, note


def free_limits_rows(site, posts):
    """One dataset row per published tool-guide, category then tool."""
    tools = [p for p in posts if p["status"] == "published"
             and post_type(p) == "tool-guide"]
    tools.sort(key=lambda p: (p["category"].lower(),
                              p["tool_name"].lower()))
    rows = []
    for post in tools:
        status = FREE_PLAN_OVERRIDES.get(post["slug"], "free")
        watermark, watermark_note = _flag(
            post, "watermark",
            r"no (brand[- ])?watermark|without (a )?watermark|"
            r"exports? (have|has) no watermark|no watermark on",
            r"watermarked|includes? a watermark|carry [^.]*watermark|"
            r"watermark removal[^.]*paid|branding",
            {"unstated": "Not stated", "mixed": "Mixed \u2014 see review",
             "negative": "No watermark", "positive": "Watermarked",
             "mentioned": "Mentioned \u2014 see review"})
        commercial, commercial_note = _flag(
            post, "commercial",
            r"not for commercial|no commercial|non[- ]commercial|"
            r"commercial use (is )?(not|begins with paid|requires|"
            r"listed as)|reserve[^.]*commercial|"
            r"commercial (licen[cs]e|use) for (paid|starter|pro)|"
            r"not publishable|no commercial (licen[cs]e|rights)|"
            r"not (cleared|licensed) for commercial|personal use only|"
            r"does not include [^.]*commercial",
            r"commercial use (is )?(allowed|included|permitted)|"
            r"used commercially|use commercially|for commercial|"
            r"commercial purposes|including commercial|"
            r"commercial projects|sell it|commercial work|"
            r"covering [^.]*commercial|allowing free commercial|"
            r"may be used in [^.]*commercial",
            {"unstated": "Not stated", "mixed": "Mixed \u2014 see review",
             "negative": "Not on free plan", "positive": "Allowed",
             "mentioned": "Mentioned \u2014 see review"})
        commercial = FLAG_OVERRIDES.get(post["slug"], {}).get(
            "commercial_use", commercial)
        rows.append({
            "tool": post["tool_name"], "slug": post["slug"],
            "category": post["category"],
            "free_plan_status": status,
            "free_plan": FREE_PLAN_LABELS[status],
            "key_free_limits": _limit_summary(post),
            "watermark": watermark, "watermark_note": watermark_note,
            "commercial_use": commercial,
            "commercial_note": commercial_note,
            "checked_date": PUBLISH_DATE,
            "review_url": site.absolute(post_path(post)),
            "official_url": post["official_url"],
        })
    return rows


def free_limits_dataset(site, rows):
    counts = Counter(r["free_plan_status"] for r in rows)
    return {
        "name": FREE_LIMITS_TITLE,
        "description": FREE_LIMITS_META,
        "url": site.absolute(FREE_LIMITS_SLUG),
        "author": AUTHOR, "publisher": ORGANIZATION,
        "contact_email": SUPPORT_EMAIL,
        "date_checked": PUBLISH_DATE,
        "tool_count": len(rows),
        "counts": {"free_plan": counts.get("free", 0),
                   "trial_or_limited_only": counts.get("trial", 0),
                   "no_free_plan": counts.get("none", 0)},
        "methodology": ("Each row condenses the free-limits section of "
                        "the linked review, checked against the tool's "
                        "official pages on the checked date. Watermark "
                        "and commercial-use flags appear only where the "
                        "review states them; 'Not stated' means the "
                        "official pages checked did not say."),
        "tools": rows,
    }


def free_limits_csv(rows):
    fields = ["tool", "category", "free_plan", "key_free_limits",
              "watermark", "watermark_note", "commercial_use",
              "commercial_note", "checked_date", "review_url",
              "official_url"]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields,
                            extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


FREE_LIMITS_SCRIPT = """<script>
(function () {
  var search = document.getElementById('index-search');
  var category = document.getElementById('index-category');
  var status = document.getElementById('index-status');
  var count = document.getElementById('index-count');
  var tbody = document.querySelector('#free-limits-table tbody');
  if (!search || !tbody) return;
  var rows = Array.prototype.slice.call(tbody.querySelectorAll('tr'));
  function apply() {
    var q = search.value.trim().toLowerCase();
    var shown = 0;
    rows.forEach(function (row) {
      var ok = (!q || row.getAttribute('data-search').indexOf(q) !== -1)
        && (!category.value
            || row.getAttribute('data-category') === category.value)
        && (!status.value
            || row.getAttribute('data-status') === status.value);
      row.hidden = !ok;
      if (ok) shown += 1;
    });
    count.textContent = 'Showing ' + shown + ' of ' + rows.length + ' tools';
  }
  [search, category, status].forEach(function (el) {
    el.addEventListener('input', apply);
    el.addEventListener('change', apply);
  });
  var sortState = {};
  document.querySelectorAll('[data-sort]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var key = btn.getAttribute('data-sort');
      var dir = sortState[key] === 'asc' ? -1 : 1;
      sortState = {}; sortState[key] = dir === 1 ? 'asc' : 'desc';
      rows.sort(function (a, b) {
        return dir * a.getAttribute('data-' + key)
          .localeCompare(b.getAttribute('data-' + key));
      });
      rows.forEach(function (row) { tbody.appendChild(row); });
    });
  });
  var copyBtn = document.getElementById('copy-snippet');
  var snippet = document.getElementById('cite-snippet');
  if (copyBtn && snippet) {
    copyBtn.addEventListener('click', function () {
      snippet.select();
      function done() { copyBtn.textContent = 'Copied'; }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(snippet.value).then(done, done);
      } else {
        try { document.execCommand('copy'); } catch (e) {}
        done();
      }
    });
  }
  apply();
})();
</script>
"""


def render_free_limits_index(site, posts):
    rows = free_limits_rows(site, posts)
    counts = Counter(r["free_plan_status"] for r in rows)
    categories = sorted({r["category"] for r in rows})
    canonical = site.absolute(FREE_LIMITS_SLUG)
    cat_options = "\n".join(
        f'<option value="{esc(c)}">{esc(c)}</option>' for c in categories)
    body_rows = []
    for r in rows:
        search_text = " ".join([r["tool"], r["category"], r["free_plan"],
                                r["key_free_limits"]]).lower()
        flags = (f'<span class="flag-line">Watermark: '
                 f'<strong>{esc(r["watermark"])}</strong></span>'
                 f'<span class="flag-line">Commercial use: '
                 f'<strong>{esc(r["commercial_use"])}</strong></span>')
        body_rows.append(
            f'<tr data-category="{esc(r["category"])}" '
            f'data-status="{esc(r["free_plan_status"])}" '
            f'data-tool="{esc(r["tool"].lower())}" '
            f'data-search="{esc(search_text)}">'
            f'<th scope="row">{esc(r["tool"])}</th>'
            f'<td>{esc(r["category"])}</td>'
            f'<td><span class="plan-pill plan-pill--{esc(r["free_plan_status"])}">'
            f'{esc(r["free_plan"])}</span></td>'
            f'<td>{esc(r["key_free_limits"])}</td>'
            f'<td>{flags}</td>'
            f'<td><a href="{esc(r["review_url"].replace(site.origin, ""))}">'
            f'Read review</a></td></tr>')
    faqs = [
        ("How many of these tools have a real free plan?",
         f'Of the {len(rows)} tools in this index, '
         f'{counts.get("free", 0)} have a real free plan or free tier, '
         f'{counts.get("trial", 0)} are trial or limited complimentary '
         f'access only, and {counts.get("none", 0)} have no free option '
         f'for a new user. Every row links to the full review.'),
        ("When were these free limits checked?",
         f'All limits were checked against each tool\u2019s official '
         f'pages on {PUBLISH_DATE_HUMAN}. Free plans change often, so '
         f'confirm on the official pricing page before you rely on a cap '
         f'for client or commercial work.'),
        ("What does \u201cNot stated\u201d mean for watermark or "
         "commercial use?",
         "It means the official pages checked for that review did not "
         "state a watermark or commercial-use rule for the free plan. "
         "We do not guess: check the tool\u2019s terms before publishing "
         "free-plan output commercially."),
        ("Can I reuse this data?",
         "Yes \u2014 download the CSV or JSON and cite the Free Limits "
         "Index by Ahyan Creations LTD with a link to this page. The "
         "copyable citation snippet is in the Cite this index section "
         "below the table."),
    ]
    snippet = (f'<p>Free limits data: <a href="{canonical}">'
               f'Free Limits Index</a> by {ORGANIZATION} '
               f'(checked {PUBLISH_DATE_HUMAN}).</p>')
    body = f"""{breadcrumb(site, [("Home", ""), ("Free Limits Index", None)])}
<header class="page-band index-band">
<p class="post-kicker"><span class="badge">Dataset \u00b7 {ORGANIZATION}</span></p>
<h1>Free Limits Index</h1>
<p class="page-band-lede">What {len(rows)} AI &amp; web tools really give you for free \u2014 permanent free plans, trial-only traps, caps, watermarks and commercial-use rules, checked against official pages.</p>
<p class="page-band-meta">By {AUTHOR} \u00b7 {ORGANIZATION} \u00b7 Checked <time datetime="{PUBLISH_DATE}">{PUBLISH_DATE_HUMAN}</time></p>
<ul class="index-stats">
<li><strong>{len(rows)}</strong><span>tools compared</span></li>
<li><strong>{counts.get("free", 0)}</strong><span>with a real free plan</span></li>
<li><strong>{counts.get("trial", 0)}</strong><span>trial / limited only</span></li>
<li><strong>{counts.get("none", 0)}</strong><span>no free plan</span></li>
</ul>
<p class="index-downloads"><a class="btn btn-primary" href="{esc(site.url(FREE_LIMITS_SLUG + ".csv"))}" download>Download CSV</a>
<a class="btn btn-ghost" href="{esc(site.url(FREE_LIMITS_SLUG + ".json"))}" download>Download JSON</a></p>
</header>
<section class="index-controls" aria-label="Filter the index">
<div class="index-control">
<label for="index-search">Search tools</label>
<input id="index-search" type="search" autocomplete="off" placeholder="Search {len(rows)} tools\u2026">
</div>
<div class="index-control">
<label for="index-category">Category</label>
<select id="index-category"><option value="">All categories</option>
{cat_options}
</select>
</div>
<div class="index-control">
<label for="index-status">Free plan</label>
<select id="index-status"><option value="">All</option>
<option value="free">Free plan</option>
<option value="trial">Trial / limited only</option>
<option value="none">No free plan</option>
</select>
</div>
<p class="index-count" id="index-count" aria-live="polite">Showing {len(rows)} of {len(rows)} tools</p>
</section>
<noscript><p class="index-noscript">Filtering needs JavaScript; the full table of {len(rows)} tools is shown below.</p></noscript>
<div class="table-wrap index-table-wrap">
<table id="free-limits-table">
<caption>Free plan limits for {len(rows)} AI &amp; web tools, checked {PUBLISH_DATE_HUMAN}. Click Tool, Category or Free plan to sort.</caption>
<thead><tr>
<th scope="col"><button type="button" class="sort-btn" data-sort="tool">Tool</button></th>
<th scope="col"><button type="button" class="sort-btn" data-sort="category">Category</button></th>
<th scope="col"><button type="button" class="sort-btn" data-sort="status">Free plan</button></th>
<th scope="col">Key free limits</th>
<th scope="col">Watermark / commercial use</th>
<th scope="col">Full review</th>
</tr></thead>
<tbody>
{"".join(body_rows)}
</tbody>
</table>
</div>
<section class="article-section index-section" aria-labelledby="methodology">
<h2 id="methodology">How this index is made</h2>
<p>Every row condenses the free-limits section of our full review of that tool, checked against the tool\u2019s official pricing and help pages on {PUBLISH_DATE_HUMAN}. Where an official page does not publish an exact cap, the summary says so instead of inventing a number. Watermark and commercial-use flags appear only where the review states them; \u201cNot stated\u201d means the official pages checked did not say. Free plans change \u2014 spots a change? Tell us at <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a> and we will re-check the row.</p>
</section>
<section class="article-section index-section" aria-labelledby="cite">
<h2 id="cite">Cite this index</h2>
<p>Writing about free AI or web tools? You are welcome to reuse this data with credit. Copy this snippet into your page:</p>
<label class="cite-label" for="cite-snippet">Citation snippet (HTML)</label>
<textarea id="cite-snippet" class="cite-snippet" rows="3" readonly>{esc(snippet)}</textarea>
<p><button type="button" class="btn btn-primary" id="copy-snippet">Copy snippet</button></p>
<p>Plain text: Free Limits Index by {ORGANIZATION}, checked {PUBLISH_DATE_HUMAN} \u2014 {canonical}</p>
</section>
<section class="article-section index-section" aria-labelledby="index-faq">
<h2 id="index-faq">Frequently Asked Questions</h2>
{faq_items(faqs)}
</section>"""
    structured = [
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": FREE_LIMITS_TITLE, "description": FREE_LIMITS_META,
         "url": canonical, "inLanguage": "en",
         
         "creator": person(), "publisher": organization(site),
         "isPartOf": {"@type": "WebSite",
                      "name": site.config["site_name"],
                      "url": site.absolute("")},
         "variableMeasured": ["free plan availability", "free limits",
                              "watermark", "commercial use"],
         "distribution": [
             {"@type": "DataDownload", "encodingFormat": "text/csv",
              "contentUrl": site.absolute(FREE_LIMITS_SLUG + ".csv")},
             {"@type": "DataDownload", "encodingFormat": "application/json",
              "contentUrl": site.absolute(FREE_LIMITS_SLUG + ".json")}]},
        {"@context": "https://schema.org", "@type": "WebPage",
         "@id": canonical, "url": canonical, "name": FREE_LIMITS_TITLE,
         "description": FREE_LIMITS_META, "inLanguage": "en",
         "datePublished": PUBLISH_DATE, "dateModified": PUBLISH_DATE,
         "author": person(), "publisher": organization(site)},
        breadcrumb_ld(site, [("Home", ""),
                             ("Free Limits Index", FREE_LIMITS_SLUG)]),
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [
             {"@type": "Question", "name": q,
              "acceptedAnswer": {"@type": "Answer", "text": a}}
             for q, a in faqs]},
    ]
    return layout(site, title=f"{FREE_LIMITS_TITLE} | {site.config['site_name']}",
                  meta_description=FREE_LIMITS_META, path=FREE_LIMITS_SLUG,
                  body=body, structured_data=structured,
                  body_class="page-index", og_image=default_thumb(site),
                  body_end=FREE_LIMITS_SCRIPT)


def visitors_script(site, posts):
    """Visitors page: fetch /api/visitors and draw the stat cards,
    most-read-posts list, browser/app/device/OS breakdowns, country
    bars and 30-day SVG chart. Inline
    SVG/CSS only — no external chart library. Numbers are never
    hard-coded: until the API answers the cards show an em dash, and
    on failure an honest error message instead of invented zeros.
    The post list (slug/title/category/path) is embedded at build
    time; the API only supplies the live per-slug view counts."""
    api = esc(site.url("api/visitors"))
    post_rows = [[post["slug"], post["title"], post["category"],
                  site.url(post_path(post))]
                 for post in posts if post["status"] == "published"]
    posts_json = json.dumps(post_rows, ensure_ascii=False,
                            separators=(",", ":")).replace("<", "\\u003c")
    return f"""<script>
(function () {{
  var status = document.getElementById("visitors-status");
  if (!status || !window.fetch) return;
  function fmt(n) {{ return Number(n || 0).toLocaleString(); }}
  function set(id, value) {{
    var el = document.getElementById(id);
    if (el) el.textContent = value;
  }}
  function countryName(code, fallback) {{
    if (code === "ZZ") return "Unknown";
    try {{
      return new Intl.DisplayNames(["en"], {{ type: "region" }}).of(code)
        || fallback || code;
    }} catch (e) {{ return fallback || code; }}
  }}
  var POSTS = {posts_json};
  var postViews = null;
  var showAllPosts = false;
  function renderPosts() {{
    var box = document.getElementById("visitors-posts");
    if (!box || !postViews) return;
    var search = document.getElementById("post-views-search");
    var query = search ? search.value.trim().toLowerCase() : "";
    var rows = POSTS.map(function (p) {{
      return {{ slug: p[0], title: p[1], category: p[2], path: p[3],
               views: postViews[p[0]] || 0 }};
    }}).sort(function (a, b) {{
      return b.views - a.views || a.title.localeCompare(b.title);
    }});
    var totalViews = rows.reduce(function (sum, r) {{
      return sum + r.views;
    }}, 0);
    set("post-views-total", fmt(totalViews) + " total post views across "
      + fmt(rows.length) + " posts");
    var max = rows.length ? rows[0].views : 0;
    var shown = query
      ? rows.filter(function (r) {{
          return (r.title + " " + r.category).toLowerCase()
            .indexOf(query) !== -1;
        }})
      : (showAllPosts ? rows : rows.slice(0, 20));
    box.innerHTML = "";
    if (!shown.length) {{
      box.innerHTML = '<p class="visitors-empty">No posts match your '
        + 'search.</p>';
    }}
    shown.forEach(function (r, i) {{
      var row = document.createElement("div");
      row.className = "post-views-row";
      var pct = max ? Math.max(r.views ? 2 : 0,
        Math.round(r.views / max * 100)) : 0;
      row.innerHTML = '<span class="post-views-rank"></span>'
        + '<span class="post-views-main"><a class="post-views-title"></a>'
        + '<small class="post-views-category"></small>'
        + '<span class="country-bar" aria-hidden="true">'
        + '<span class="country-fill" style="width:' + pct + '%"></span>'
        + '</span></span>'
        + '<span class="country-count"></span>';
      row.querySelector(".post-views-rank").textContent = fmt(i + 1);
      var link = row.querySelector(".post-views-title");
      link.textContent = r.title;
      link.href = r.path;
      row.querySelector(".post-views-category").textContent = r.category;
      row.querySelector(".country-count").textContent = fmt(r.views);
      box.appendChild(row);
    }});
    var toggle = document.getElementById("post-views-toggle");
    if (toggle) {{
      toggle.hidden = !!query || rows.length <= 20;
      toggle.textContent = showAllPosts
        ? "Show top 20 posts"
        : "Show all " + fmt(rows.length) + " posts";
    }}
  }}
  function renderBreakdown(boxId, rows, emptyText) {{
    var box = document.getElementById(boxId);
    if (!box) return;
    box.innerHTML = "";
    var total = (rows || []).reduce(function (sum, r) {{
      return sum + r.count;
    }}, 0);
    if (!rows || !rows.length || !total) {{
      box.innerHTML = '<p class="visitors-empty"></p>';
      box.firstChild.textContent = emptyText;
      return;
    }}
    var max = rows[0].count || 1;
    rows.forEach(function (r) {{
      var row = document.createElement("div");
      row.className = "country-row breakdown-row";
      var pct = Math.max(2, Math.round(r.count / max * 100));
      var share = Math.round(r.count / total * 100);
      row.innerHTML = '<span class="country-name"></span>'
        + '<span class="country-bar" aria-hidden="true">'
        + '<span class="country-fill" style="width:' + pct + '%"></span></span>'
        + '<span class="country-count"></span>';
      row.querySelector(".country-name").textContent = r.name;
      row.querySelector(".country-count").textContent =
        fmt(r.count) + " \u00b7 " + share + "%";
      box.appendChild(row);
    }});
  }}
  function renderCountries(countries) {{
    var box = document.getElementById("visitors-countries");
    if (!box) return;
    box.innerHTML = "";
    if (!countries.length) {{
      box.innerHTML = '<p class="visitors-empty">No visitors counted yet — '
        + 'be the first.</p>';
      return;
    }}
    var top = countries.slice(0, 10);
    var rest = countries.slice(10).reduce(function (sum, c) {{
      return sum + c.count;
    }}, 0);
    if (rest > 0) top.push({{ code: "", name: "Other countries", count: rest }});
    var max = top[0].count || 1;
    top.forEach(function (c) {{
      var row = document.createElement("div");
      row.className = "country-row";
      var pct = Math.max(2, Math.round(c.count / max * 100));
      row.innerHTML = '<span class="country-name"></span>'
        + '<span class="country-bar" aria-hidden="true">'
        + '<span class="country-fill" style="width:' + pct + '%"></span></span>'
        + '<span class="country-count"></span>';
      row.querySelector(".country-name").textContent =
        countryName(c.code, c.name) + (c.code ? " (" + c.code + ")" : "");
      row.querySelector(".country-count").textContent = fmt(c.count);
      box.appendChild(row);
    }});
  }}
  function renderDays(days) {{
    var box = document.getElementById("visitors-days");
    if (!box || !days.length) return;
    var width = 720, height = 240, padBottom = 28, padTop = 18;
    var max = Math.max.apply(null, days.map(function (d) {{
      return d.count;
    }}).concat([1]));
    var slot = width / days.length;
    var barW = Math.max(6, slot * 0.62);
    var chartH = height - padBottom - padTop;
    var svg = '<svg class="days-chart" viewBox="0 0 ' + width + ' ' + height
      + '" role="img" aria-label="Bar chart of visitors per day for the '
      + 'last 30 days, highest day ' + fmt(max) + ' visitors">';
    svg += '<line x1="0" y1="' + (padTop + chartH) + '" x2="' + width
      + '" y2="' + (padTop + chartH) + '" class="days-axis"/>';
    days.forEach(function (d, i) {{
      var h = d.count ? Math.max(3, d.count / max * chartH) : 0;
      var x = i * slot + (slot - barW) / 2;
      var y = padTop + chartH - h;
      svg += '<rect class="days-bar" x="' + x.toFixed(1) + '" y="'
        + y.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="'
        + h.toFixed(1) + '" rx="3"><title>' + d.date + ': '
        + fmt(d.count) + ' visitors</title></rect>';
      if (d.count === max && max > 0) {{
        svg += '<text class="days-max" x="' + (x + barW / 2)
          + '" y="' + (y - 6) + '" text-anchor="middle">'
          + fmt(d.count) + '</text>';
      }}
    }});
    [0, Math.floor(days.length / 2), days.length - 1].forEach(function (i) {{
      var anchor = i === 0 ? "start" : (i === days.length - 1 ? "end" : "middle");
      svg += '<text class="days-label" x="' + (i * slot + slot / 2)
        + '" y="' + (height - 8) + '" text-anchor="' + anchor + '">'
        + days[i].date.slice(5) + '</text>';
    }});
    svg += "</svg>";
    box.innerHTML = svg;
  }}
  function load() {{
    var ready = window.__visitorBeacon || Promise.resolve();
    var timeout = new Promise(function (resolve) {{
      setTimeout(resolve, 1500);
    }});
    Promise.race([ready, timeout]).then(function () {{
      return fetch("{api}", {{ credentials: "same-origin" }});
    }}).then(function (res) {{
      if (!res.ok) throw new Error("statistics unavailable");
      return res.json();
    }}).then(function (data) {{
      set("stat-total", fmt(data.total));
      set("stat-today", fmt(data.today));
      set("stat-now", fmt(data.now));
      set("stat-countries", fmt((data.countries || []).length));
      postViews = {{}};
      (data.posts || []).forEach(function (p) {{
        postViews[p.slug] = p.views;
      }});
      renderPosts();
      renderBreakdown("visitors-browsers", data.browsers || [],
        "No browser or app data counted yet \u2014 counting started "
        + "13 December 2026, so this fills in as new visitors arrive.");
      renderBreakdown("visitors-devices", data.devices || [],
        "No device data counted yet.");
      renderBreakdown("visitors-os", data.os || [],
        "No operating-system data counted yet.");
      renderCountries(data.countries || []);
      renderDays(data.days || []);
      status.textContent = "Live statistics · counting since "
        + "13 December 2026 · today is measured in Asia/Dhaka time · "
        + "updated just now.";
    }}).catch(function () {{
      status.textContent = "Visitor statistics are temporarily "
        + "unavailable. Please try again in a moment — no numbers "
        + "are shown rather than showing invented ones.";
      status.classList.add("visitors-status--error");
    }});
  }}
  var searchBox = document.getElementById("post-views-search");
  if (searchBox) searchBox.addEventListener("input", renderPosts);
  var toggleBtn = document.getElementById("post-views-toggle");
  if (toggleBtn) toggleBtn.addEventListener("click", function () {{
    showAllPosts = !showAllPosts;
    renderPosts();
  }});
  load();
  setInterval(load, 300000);
}})();
</script>
"""


def render_visitors(site, posts):
    """Public /visitors statistics page. A-ADS header/footer only,
    like the company pages (no Adsterra unit, so the one-atOptions
    rule is untouched). All numbers come live from /api/visitors."""
    body = f"""{breadcrumb(site, [("Home", ""), (VISITORS_TITLE, None)])}
<article class="post page-article page-visitors">
<header class="post-header">
<p class="post-kicker"><span class="badge">{ORGANIZATION}</span></p>
<h1>{VISITORS_TITLE}</h1>
<p class="visitors-lede">How many people read ahyancreations.top, where
they visit from, and how the audience grows — counted openly by
{AUTHOR} and {ORGANIZATION}. Counting since 13 December 2026; there is
no historical data before that date.</p>
</header>
<p class="visitors-status" id="visitors-status" aria-live="polite">Loading
live visitor statistics…</p>
<ul class="visitors-cards">
<li class="visitors-card"><strong id="stat-total">—</strong><span>Total Visitors</span><small>since 13 Dec 2026</small></li>
<li class="visitors-card"><strong id="stat-today">—</strong><span>Today Visitors</span><small>Asia/Dhaka day</small></li>
<li class="visitors-card visitors-card--live"><strong id="stat-now">—</strong><span>Now Visitors</span><small>active in the last 5 minutes</small></li>
<li class="visitors-card"><strong id="stat-countries">—</strong><span>Countries</span><small>visitors have come from</small></li>
</ul>
<section class="article-section visitors-section" aria-labelledby="most-read-posts">
<h2 id="most-read-posts">Most Read Posts</h2>
<p class="meta" id="post-views-total">Loading post view counts…</p>
<p class="post-views-search-wrap"><label class="visually-hidden" for="post-views-search">Search posts by title or category</label>
<input type="search" id="post-views-search" placeholder="Search posts…" autocomplete="off"></p>
<div id="visitors-posts"><p class="visitors-empty">Loading most read
posts…</p></div>
<p><button type="button" class="post-views-toggle" id="post-views-toggle" hidden>Show all posts</button></p>
<p class="meta">Reads per post, counted once per browser session per
post since 13 December 2026. Posts with no reads yet show 0 under
\u201cShow all\u201d.</p>
</section>
<section class="article-section visitors-section" aria-labelledby="visitors-by-browser">
<h2 id="visitors-by-browser">Browsers &amp; Apps</h2>
<div id="visitors-browsers"><p class="visitors-empty">Loading browser
and app breakdown\u2026</p></div>
<div class="breakdown-cols">
<div><h3>Devices</h3>
<div id="visitors-devices"><p class="visitors-empty">Loading\u2026</p></div></div>
<div><h3>Operating Systems</h3>
<div id="visitors-os"><p class="visitors-empty">Loading\u2026</p></div></div>
</div>
<p class="meta">Which browser or app visitors read with, counted once
per browser session. Browser/app counting since 13 December 2026;
visitors counted before this breakdown was added are not included, so
percentages are of visitors counted with browser data. Only aggregate
category counts are stored \u2014 never the raw user-agent string.</p>
</section>
<section class="article-section visitors-section" aria-labelledby="visitors-by-country">
<h2 id="visitors-by-country">Visitors by Country</h2>
<div id="visitors-countries"><p class="visitors-empty">Loading country
breakdown…</p></div>
</section>
<section class="article-section visitors-section" aria-labelledby="visitors-last-30-days">
<h2 id="visitors-last-30-days">Last 30 Days</h2>
<div id="visitors-days"><p class="visitors-empty">Loading daily chart…</p></div>
<p class="meta">Daily visitors for the last 30 days (Asia/Dhaka dates).
Hover or tap a bar for its exact count.</p>
</section>
<section class="article-section visitors-section" aria-labelledby="how-counting-works">
<h2 id="how-counting-works">How Counting Works</h2>
<p>Each browser session counts as one visitor, once, no matter how many
guides it reads. While a page stays open, an anonymous heartbeat keeps
that session in the \u201cNow Visitors\u201d number for five minutes.
Country is recorded at country level only, from Cloudflare's request
metadata, and the browser/app, device and operating-system breakdowns
are aggregate category counts worked out from the user-agent string
(the raw string itself is never stored). No IP address, name, email or
browsing history is stored, and
the statistics cannot identify any reader — see our
<a href="{esc(site.url('privacy-policy'))}">Privacy Policy</a> for the
details. Numbers update about every five minutes on this page.</p>
</section>
<noscript><p class="visitors-empty">Visitor statistics need JavaScript
to load the live numbers.</p></noscript>
</article>"""
    canonical = site.absolute(VISITORS_SLUG)
    web_page = {"@context": "https://schema.org", "@type": "WebPage",
                "name": VISITORS_TITLE, "description": VISITORS_META,
                "url": canonical, "inLanguage": "en",
                "author": person(), "publisher": organization(site),
                "isPartOf": {"@type": "WebSite",
                             "name": site.config["site_name"],
                             "url": site.absolute("")}}
    structured = [web_page,
                  breadcrumb_ld(site, [("Home", ""),
                                       (VISITORS_TITLE, VISITORS_SLUG)])]
    return layout(site, title=f"{VISITORS_TITLE} | {site.config['site_name']}",
                  meta_description=VISITORS_META, path=VISITORS_SLUG,
                  body=body, structured_data=structured,
                  body_class="page-company page-visitors-page",
                  body_end=visitors_script(site, posts),
                  og_image=default_thumb(site))


def render_company_page(site, page):
    path = page["slug"]
    body = f"""{breadcrumb(site, [("Home", ""), (page['title'], None)])}
<article class="post page-article">
<header class="post-header">
<p class="post-kicker"><span class="badge">{ORGANIZATION}</span></p>
<h1>{esc(page['title'])}</h1>
</header>
{company_page_body(site, page)}
</article>"""
    canonical = site.absolute(path)
    web_page = {"@context": "https://schema.org",
                "@type": page["schema_type"],
                "name": page["title"],
                "description": page["meta_description"],
                "url": canonical, "inLanguage": "en",
                "author": person(), "publisher": organization(site),
                "isPartOf": {"@type": "WebSite",
                             "name": site.config["site_name"],
                             "url": site.absolute("")}}
    if page["schema_type"] == "ContactPage":
        web_page["mainEntity"] = organization(site)
    structured = [web_page,
                  breadcrumb_ld(site, [("Home", ""),
                                       (page["title"], path)])]
    return layout(site, title=f"{page['title']} | {site.config['site_name']}",
                  meta_description=page["meta_description"], path=path,
                  body=body, structured_data=structured,
                  body_class="page-company", og_image=default_thumb(site))


def render_404(site):
    body = f"""<section class="not-found">
<p class="hero-eyebrow"><span class="badge">404</span></p>
<h1>Page not found</h1>
<p>The page you are looking for does not exist.</p>
<p><a class="btn btn-primary" href="{esc(site.url())}">Go to the homepage</a></p>
</section>"""
    return layout(site, title=f"Page Not Found | {site.config['site_name']}",
                  meta_description="The page you are looking for does not exist.",
                  path="404", body=body, noindex=True,
                  body_class="page-404", og_image=default_thumb(site))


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
        "generated_date": LATEST_DATE,
        "author": AUTHOR,
        "publisher": ORGANIZATION,
        "contact_email": SUPPORT_EMAIL,
        "site": site.config["site_name"],
        "origin": site.origin,
        "base_path": site.base_path,
        "free_limits_index": {
            "title": FREE_LIMITS_TITLE,
            "path": site.url(FREE_LIMITS_SLUG),
            "canonical_url": site.absolute(FREE_LIMITS_SLUG),
            "csv_url": site.absolute(FREE_LIMITS_SLUG + ".csv"),
            "json_url": site.absolute(FREE_LIMITS_SLUG + ".json"),
            "tool_count": len(free_limits_rows(site, posts)),
            "date_checked": PUBLISH_DATE,
        },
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
            "thumbnail": (site.thumbnails.get(p["slug"]) or {}).get("image_url"),
            "thumbnail_alt": (site.thumbnails.get(p["slug"]) or {}).get("alt"),
            "thumbnail_credit": (site.thumbnails.get(p["slug"]) or {}).get("credit"),
            "date_published": post_date(p),
            "date_modified": post_date(p),
        } for p in ordered],
    }


def render_feed(site, posts):
    published = sorted((p for p in posts if p["status"] == "published"),
                       key=lambda p: (p["category"], p["slug"]))
    pub_date = format_datetime(
        datetime(2026, 12, 15, tzinfo=timezone.utc))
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
            f"    <pubDate>{format_datetime(datetime.fromisoformat(post_date(p)).replace(tzinfo=timezone.utc))}</pubDate>\n"
            + (f'    <media:content url="{esc(thumb_for(site, p)["image_url"])}" '
               f'medium="image" width="{int(thumb_for(site, p).get("width") or 1200)}" '
               f'height="{int(thumb_for(site, p).get("height") or 630)}"/>\n'
               if thumb_for(site, p).get("image_url") else "")
            + "  </item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" '
            'xmlns:atom="http://www.w3.org/2005/Atom" '
            'xmlns:media="http://search.yahoo.com/mrss/">\n'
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

/api/*
  Cache-Control: no-store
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

    thumbs_file = ROOT / "content" / "thumbnails.json"
    if thumbs_file.exists():
        site.thumbnails = json.loads(
            thumbs_file.read_text(encoding="utf-8"))
    missing_thumbs = [p["slug"] for p in posts
                      if p["status"] == "published"
                      and not (site.thumbnails.get(p["slug"]) or {})
                      .get("image_url")]
    if missing_thumbs:
        print(f"ERROR thumbnails.json missing image_url for "
              f"{len(missing_thumbs)} post(s): {missing_thumbs[:5]}",
              file=sys.stderr)
        return 1
    by_slug = {p["slug"]: p for p in posts}
    categories = sorted({p["category"] for p in posts})
    site.categories = categories
    site.category_counts = dict(Counter(
        p["category"] for p in posts if p["status"] == "published"))
    popular_slugs = ("guide-background-removers", "guide-summarize-pdfs",
                     "guide-chatgpt-plus-alternatives",
                     "guide-ai-image-generators",
                     "guide-transcribe-audio-video")
    site.footer_guides = [(by_slug[slug]["title"], post_path(by_slug[slug]))
                          for slug in popular_slugs if slug in by_slug]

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
    for page in COMPANY_PAGES:
        (out / f"{page['slug']}.html").write_text(
            render_company_page(site, page), encoding="utf-8")
    index_rows = free_limits_rows(site, posts)
    (out / f"{FREE_LIMITS_SLUG}.html").write_text(
        render_free_limits_index(site, posts), encoding="utf-8")
    (out / f"{FREE_LIMITS_SLUG}.csv").write_text(
        free_limits_csv(index_rows), encoding="utf-8")
    (out / f"{FREE_LIMITS_SLUG}.json").write_text(
        json.dumps(free_limits_dataset(site, index_rows),
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / f"{VISITORS_SLUG}.html").write_text(
        render_visitors(site, posts), encoding="utf-8")
    (out / "404.html").write_text(render_404(site), encoding="utf-8")

    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {site.absolute('sitemap.xml')}\n", encoding="utf-8")

    # sitemap.xml — home + categories + published posts + company pages
    # (extensionless
    # canonical URLs, the form Cloudflare Pages serves with 200),
    # each with <lastmod>. Submit in Search Console only after deploy.
    plain_urls = [site.absolute("")]
    plain_urls += [site.absolute(category_path(c)) for c in categories]
    plain_urls += [site.absolute(page["slug"]) for page in COMPANY_PAGES]
    plain_urls.append(site.absolute(FREE_LIMITS_SLUG))
    plain_urls.append(site.absolute(VISITORS_SLUG))
    entries = [
        f"  <url><loc>{esc(u)}</loc><lastmod>{PUBLISH_DATE}</lastmod></url>"
        for u in plain_urls]
    for p in posts:
        if p["status"] != "published":
            continue
        thumb = thumb_for(site, p)
        image = ""
        if thumb.get("image_url"):
            image = (f"<image:image><image:loc>{esc(thumb['image_url'])}"
                     f"</image:loc><image:title>"
                     f"{esc(thumb.get('alt') or p['title'])}</image:title>"
                     f"</image:image>")
        entries.append(
            f"  <url><loc>{esc(site.absolute(post_path(p)))}</loc>"
            f"<lastmod>{post_date(p)}</lastmod>{image}</url>")
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        + "\n".join(entries) + "\n</urlset>\n", encoding="utf-8")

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
