#!/usr/bin/env python3
"""Validate the built site in dist/.

Checks: generated HTML exists; every internal link resolves to a file in
the output; title/meta description/canonical/OpenGraph present and unique;
post pages carry the required sections, a 3-row alternatives table, a
nofollow official link and exactly 3 related-post links; drafts are
noindex and absent from sitemap.xml; word counts against the 750-1000
target (published posts must be in range, drafts only warn); no popunder
or redirect ad code anywhere.

Run after build.py:  python3 scripts/check.py [--out dist]
"""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build import load_posts, word_count, WORD_TARGET  # noqa: E402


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
        elif tag == "section" and a.get("aria-labelledby") == "alternatives":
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
    candidate = out / rel
    if path.endswith("/") or rel == "":
        candidate = candidate / "index.html"
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist")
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
    for html_file in sorted(out.rglob("*.html")):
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
        for prop in ("og:title", "og:description", "og:url"):
            if not page.metas.get(prop):
                errors.append(f"{label}: missing {prop}")
        for href, _rel in page.links:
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

    lo, hi = WORD_TARGET
    print("Word-count report (target 750-1000):")
    for post in posts:
        count = word_count(post)
        flag = "OK " if lo <= count <= hi else "OUT"
        print(f"  [{flag}] {post['slug']:<40} {count:>5} words  [{post['status']}]")
        if not (lo <= count <= hi):
            msg = f"{post['slug']}: {count} words, target {lo}-{hi}"
            (errors if post["status"] == "published" else warnings).append(msg)

        page_file = out / post["slug"] / "index.html"
        if not page_file.exists():
            errors.append(f"{post['slug']}: generated page missing")
            continue
        page = pages[page_file]
        raw = page_file.read_text(encoding="utf-8")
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
        in_sitemap = f"/{post['slug']}/" in sitemap
        if post["status"] == "draft":
            if in_sitemap:
                errors.append(f"{post['slug']}: draft must not be in sitemap.xml")
            if "noindex" not in page.metas.get("robots", ""):
                errors.append(f"{post['slug']}: draft page must be noindex")
        elif not in_sitemap:
            errors.append(f"{post['slug']}: published post missing from sitemap.xml")

    banned = re.compile(r"popunder|pop-under|window\.open\s*\(|location\.replace|"
                        r"adsterra.*pop|push-notification", re.IGNORECASE)
    for path in out.rglob("*"):
        if path.is_file() and path.suffix in (".html", ".css", ".js", ".txt", ".xml"):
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
