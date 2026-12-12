#!/usr/bin/env python3
"""Static site generator for ahyancreations.top — AI & Web Tools.

Stdlib only. Renders content/posts/*.json + config.json into dist/.

Placement (resolved by Ahyan: fresh root site) lives in ONE place
(config.json): origin=https://ahyancreations.top, base_path=/.
It stays configurable only so a future move is a one-line change.
Every internal link, canonical, OpenGraph URL, robots.txt and sitemap.xml
entry is derived from those two values.

Usage:  python3 build.py [--out dist]
"""
import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORD_TARGET = (750, 1000)


def esc(value):
    return html.escape(str(value), quote=True)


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

    def url(self, path=""):
        """Site-relative URL including base_path, e.g. /ai-tools/chatgpt/."""
        return self.base_path + path.lstrip("/")

    def absolute(self, path=""):
        return self.origin + self.url(path)


def load_posts():
    posts = []
    for path in sorted((ROOT / "content" / "posts").glob("*.json")):
        post = json.loads(path.read_text(encoding="utf-8"))
        post["_file"] = path.name
        posts.append(post)
    return posts


def word_count(post):
    parts = []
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
    titles, metas = set(), set()
    for post in posts:
        label = post.get("_file", post.get("slug", "?"))
        for field in ("slug", "title", "meta_description", "category", "tool_name",
                      "official_url", "status", "intro", "features", "how_to_use",
                      "free_limits", "pros", "cons", "alternatives", "related"):
            if not post.get(field):
                errors.append(f"{label}: missing/empty field '{field}'")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", post.get("slug", "")):
            errors.append(f"{label}: slug must be lowercase-hyphenated")
        if post.get("status") not in ("draft", "published"):
            errors.append(f"{label}: status must be 'draft' or 'published'")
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


def layout(site, *, title, meta_description, path, body, noindex=False, og_type="website"):
    canonical = site.absolute(path)
    robots = '<meta name="robots" content="noindex,follow">\n' if noindex else ""
    ads = site.config.get("ads", {})
    header_ad = ad_slot(site, "header-banner",
                        ads.get("a_ads", {}).get("header_banner_html", ""))
    footer_ad = ad_slot(site, "footer-banner",
                        ads.get("adsterra", {}).get("footer_banner_html", ""))
    return f"""<!DOCTYPE html>
<html lang="{esc(site.config.get('language', 'en'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(meta_description)}">
{robots}<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(site.config['site_name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(meta_description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta name="twitter:card" content="summary">
<link rel="stylesheet" href="{esc(site.url('assets/style.css'))}">
</head>
<body>
<header class="site-header">
<a class="brand" href="{esc(site.url())}">{esc(site.config['site_name'])}</a>
<nav aria-label="Primary"><a href="{esc(site.url())}">Home</a></nav>
</header>
{header_ad}
<main>
{body}
</main>
{footer_ad}
<footer class="site-footer">
<p>{esc(site.config['site_name'])} — guides to AI &amp; web tools, their free limits and alternatives.</p>
</footer>
</body>
</html>
"""


def post_card(site, post):
    badge = ' <span class="badge">Draft sample</span>' if post["status"] == "draft" else ""
    return f"""<article class="card">
<h3><a href="{esc(site.url(post['slug'] + '/'))}">{esc(post['title'])}</a>{badge}</h3>
<p>{esc(post['meta_description'])}</p>
<p class="meta">{esc(post['category'])}</p>
</article>"""


def category_slug(category):
    return re.sub(r"[^a-z0-9]+", "-", category.lower()).strip("-")


def render_home(site, posts, categories):
    cards = "\n".join(post_card(site, p) for p in posts)
    cat_links = "\n".join(
        f'<li><a href="{esc(site.url("category/" + category_slug(c) + "/"))}">{esc(c)}</a></li>'
        for c in categories)
    body = f"""<h1>AI &amp; Web Tools, explained plainly</h1>
<p>{esc(site.config['site_description'])}</p>
<section aria-labelledby="categories"><h2 id="categories">Categories</h2>
<ul class="category-list">
{cat_links}
</ul></section>
<section aria-labelledby="latest"><h2 id="latest">Tool guides</h2>
<div class="grid">
{cards}
</div></section>"""
    return layout(site, title=f"{site.config['site_name']} | AI & Web Tool Guides",
                  meta_description=site.config["site_description"], path="", body=body)


def render_category(site, category, posts):
    cards = "\n".join(post_card(site, p) for p in posts)
    body = f"""<nav aria-label="Breadcrumb"><a href="{esc(site.url())}">Home</a> / {esc(category)}</nav>
<h1>{esc(category)}</h1>
<div class="grid">
{cards}
</div>"""
    return layout(site, title=f"{category} Tools & Guides | {site.config['site_name']}",
                  meta_description=f"Guides to {category.lower()} tools: features, how to use them, "
                                   f"free limits, pros and cons, and free alternatives.",
                  path=f"category/{category_slug(category)}/", body=body)


def bullet_list(items):
    return "<ul>\n" + "\n".join(f"<li>{esc(i)}</li>" for i in items) + "\n</ul>"


def render_post(site, post, by_slug):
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
            name = f'<a href="{esc(site.url(alt["slug"] + "/"))}">{name}</a>'
        alt_rows.append(f"<tr><th scope=\"row\">{name}</th><td>{esc(alt.get('note', ''))}</td></tr>")
    related_cards = "\n".join(post_card(site, by_slug[slug]) for slug in post["related"])
    draft_note = ('<p class="draft-note"><strong>Draft sample.</strong> Verify every fact, '
                  'price and free limit against the official site before publishing.</p>\n'
                  if post["status"] == "draft" else "")
    # Section order is fixed by the blueprint:
    # Intro -> Key Features -> How to Use -> Free Limits -> Pros/Cons ->
    # 3 Free Alternatives table -> Official Link (nofollow) -> Related Posts.
    body = f"""<nav aria-label="Breadcrumb"><a href="{esc(site.url())}">Home</a> /
<a href="{esc(site.url('category/' + category_slug(post['category']) + '/'))}">{esc(post['category'])}</a> /
{esc(post['tool_name'])}</nav>
<article>
<h1>{esc(post['title'])}</h1>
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
<thead><tr><th scope="col">Alternative</th><th scope="col">Why consider it</th></tr></thead>
<tbody>
{chr(10).join(alt_rows)}
</tbody></table></div>
</section>
<section aria-labelledby="official"><h2 id="official">Official Link</h2>
<p><a href="{esc(post['official_url'])}" rel="nofollow noopener" target="_blank">Visit the official {esc(post['tool_name'])} website</a></p>
</section>
<section aria-labelledby="related"><h2 id="related">Related Posts</h2>
<div class="grid">
{related_cards}
</div>
</section>
</article>"""
    return layout(site, title=post["title"], meta_description=post["meta_description"],
                  path=post["slug"] + "/", body=body,
                  noindex=(post["status"] == "draft"), og_type="article")


def render_404(site):
    body = f"""<h1>Page not found</h1>
<p>The page you are looking for does not exist. <a href="{esc(site.url())}">Go to the homepage</a>.</p>"""
    return layout(site, title=f"Page Not Found | {site.config['site_name']}",
                  meta_description="The page you are looking for does not exist.",
                  path="404.html", body=body, noindex=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist", help="output directory (default: dist)")
    args = parser.parse_args()
    out = (ROOT / args.out).resolve()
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

    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    shutil.copyfile(ROOT / "assets" / "style.css", out / "assets" / "style.css")

    by_slug = {p["slug"]: p for p in posts}
    categories = sorted({p["category"] for p in posts})

    (out / "index.html").write_text(render_home(site, posts, categories), encoding="utf-8")
    for category in categories:
        page_dir = out / "category" / category_slug(category)
        page_dir.mkdir(parents=True)
        cat_posts = [p for p in posts if p["category"] == category]
        (page_dir / "index.html").write_text(
            render_category(site, category, cat_posts), encoding="utf-8")
    for post in posts:
        page_dir = out / post["slug"]
        page_dir.mkdir(parents=True)
        (page_dir / "index.html").write_text(
            render_post(site, post, by_slug), encoding="utf-8")
    (out / "404.html").write_text(render_404(site), encoding="utf-8")

    # robots.txt — note: only honoured at a domain root. If base_path is a
    # sub-path (e.g. /ai-tools/), the root robots.txt must carry the Sitemap
    # line instead; see README.
    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {site.absolute('sitemap.xml')}\n", encoding="utf-8")

    # sitemap.xml — published posts only; drafts/samples are excluded.
    # Do NOT submit to Search Console until 100 posts are live (see README).
    urls = [site.absolute("")]
    urls += [site.absolute(f"category/{category_slug(c)}/") for c in categories]
    urls += [site.absolute(p["slug"] + "/") for p in posts if p["status"] == "published"]
    entries = "\n".join(f"  <url><loc>{esc(u)}</loc></url>" for u in urls)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n</urlset>\n", encoding="utf-8")

    print(f"Built {len(posts)} post(s), {len(categories)} categor"
          f"{'y' if len(categories) == 1 else 'ies'} -> {out}")
    print(f"Origin: {site.origin}  Base path: {site.base_path}")
    print("Word-count report (target 750-1000):")
    for post in posts:
        print(f"  {post['slug']:<40} {word_count(post):>5} words  [{post['status']}]")
    print("Reminder: do not submit sitemap.xml until 100 posts are live.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
