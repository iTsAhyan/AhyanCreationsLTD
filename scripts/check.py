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
from build import load_posts, post_file, post_type, title_slug, word_count, WORD_TARGET  # noqa: E402


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.metas = {}
        self.canonical = None
        self.links = []          # (href, rel)
        self.related_links = 0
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
                self.related_links += 1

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
            if len(linked) < 3:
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
        if page.related_links != 3:
            errors.append(f"{post['slug']}: {page.related_links} related-post "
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

    banned = re.compile(r"popunder|pop-under|window\.open\s*\(|location\.replace|"
                        r"adsterra.*pop|push-notification", re.IGNORECASE)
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

    for warning in warnings:
        print(f"WARN  {warning}")
    for error in errors:
        print(f"ERROR {error}")
    print(f"Checked {len(pages)} HTML page(s), {len(posts)} post(s): "
          f"{len(errors)} error(s), {len(warnings)} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
