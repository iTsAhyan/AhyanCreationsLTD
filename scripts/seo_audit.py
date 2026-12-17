#!/usr/bin/env python3
"""SEO audit for the built .html site in the repo root (stdlib only).

Every post is a separate committed .html file named from its full title
(<title-slug>.html); canonical/internal URLs are extensionless because
Cloudflare Pages redirects /page.html to /page.

Per published post: title-named page exists, exactly one H1 equal to the
title, self-referencing extensionless canonical,
meta description 100-170 chars, OpenGraph + Twitter meta, meta robots
index/follow, JSON-LD with Article + BreadcrumbList + FAQPage, the FAQ
visible in the HTML (heading + the 3 schema questions, before Related
Posts), exactly 3 related internal links that resolve, alternatives table
with caption and 3 data rows, official link with rel=nofollow, visible
<time datetime="2026-12-13">, word count 750-1000. Title/meta/canonical
must be unique across the indexable pages (home, categories, posts).

Site-level: home JSON-LD (WebSite + Organization), category JSON-LD
(CollectionPage + BreadcrumbList + ItemList), sitemap.xml containing
exactly home + category pages + published posts, each with <lastmod>,
robots.txt Sitemap line, posts.json, content/posts-index.json, _redirects,
feed.xml with one <item> per published post, _headers, assets/favicon.svg,
and no popunder/redirect ad patterns in any generated file.

Writes SEO-AUDIT.md at the project root on every run (pass or fail).
Exit code is nonzero if any check fails.

Run after build.py:  python3 scripts/seo_audit.py [--out .]
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build import (AUTHOR, COMPANY_PAGES, FREE_LIMITS_SLUG, ORGANIZATION,
                   VISITORS_SLUG,  # noqa: E402
                   SUPPORT_EMAIL, load_posts, post_file, post_type,
                   title_slug, word_count)

try:
    from build import WORD_TARGET
except ImportError:  # pragma: no cover - build.py defines it
    WORD_TARGET = (750, 1000)

AUDIT_DATE = "2026-12-17"
EXPECTED_TOTAL_POSTS = 160
META_MIN, META_MAX = 100, 170
OG_REQUIRED = ("og:title", "og:description", "og:url", "og:type")
TWITTER_REQUIRED = ("twitter:card", "twitter:title", "twitter:description")
POST_SCHEMA_TYPES = ("WebPage", "Article", "BreadcrumbList", "FAQPage")
HOME_SCHEMA_TYPES = ("WebSite", "Organization")
CATEGORY_SCHEMA_TYPES = ("CollectionPage", "BreadcrumbList", "ItemList")
# Same banned-pattern approach as scripts/check.py.
BANNED = re.compile(r"popunder|pop-under|window\.open\s*\(|location\.replace|"
                    r"adsterra.*pop|push-notification|social-?bar|"
                    r"direct-?link", re.IGNORECASE)
BANNED_SUFFIXES = (".html", ".css", ".js", ".txt", ".xml", ".json")
# No AI-authorship credit anywhere: all credit belongs to Ahyan and
# Ahyan Creations LTD. (Tool-topic mentions of AI stay; the Muse
# code-editor review is a product name, not a credit.)
AUTHORSHIP_BANNED = re.compile(
    r"\bAira\b|written by (an? )?AI\b|AI[- ]written|"
    r"content (was |is )?(written|created|generated) by (an? )?AI|"
    r"posts? (were|was) (written|created|generated) by|"
    r"AI[- ]generated (content|posts|articles) on this (site|website)",
    re.IGNORECASE)
CONTAINER_TAGS = {"section", "div", "article", "main", "aside", "nav",
                  "header", "footer", "ul", "ol", "li", "figure"}
CONTEXT_IDS = {"related", "alternatives", "faq", "official", "comparison", "recommended-tools"}


def category_slug(category):
    """'AI Chat & Writing' -> 'ai-chat-writing'."""
    return re.sub(r"[^a-z0-9]+", "-", category.lower()).strip("-")


def normalize_text(text):
    return " ".join(str(text).split())


class Page(HTMLParser):
    """Collect everything the audit needs from one HTML file."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.metas = {}
        self.canonicals = []
        self.h1_count = 0
        self.h1_texts = []
        self._in_h1 = False
        self._h1_chunks = []
        self.headings = []        # (level, text, context, heading_id)
        self._heading = None      # [level, chunks, context, id]
        self.links = []           # (href, rel, context)
        self.json_ld_raw = []
        self._in_json_ld = False
        self._json_ld_chunks = []
        self._skip_depth = 0      # inside <script>/<style>
        self.text_chunks = []     # visible text only
        self.times = []           # datetime attributes of <time>
        self.tables = []          # {context, caption, data_rows}
        self._table = None
        self._in_caption = False
        self._caption_chunks = []
        self._row = None          # {in_thead, in_tbody, cells}
        self._table_section = None
        self._stack = []          # (tag, context-or-None)

    @property
    def context(self):
        for _tag, ctx in reversed(self._stack):
            if ctx:
                return ctx
        return None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in CONTAINER_TAGS:
            label = a.get("aria-labelledby") or a.get("id") or ""
            ctx = label if label in CONTEXT_IDS else None
            self._stack.append((tag, ctx))
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.metas[key] = a.get("content", "")
        elif tag == "link" and "canonical" in (a.get("rel") or "").split():
            self.canonicals.append(a.get("href", ""))
        elif tag == "h1":
            self.h1_count += 1
            self._in_h1 = True
            self._h1_chunks = []
        elif tag in ("h2", "h3"):
            self._heading = [int(tag[1]), [], self.context, a.get("id", "")]
        elif tag == "a" and a.get("href"):
            self.links.append((a["href"], a.get("rel", ""), self.context))
        elif tag == "script":
            self._skip_depth += 1
            if (a.get("type") or "").strip().lower() == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_chunks = []
        elif tag == "style":
            self._skip_depth += 1
        elif tag == "time" and a.get("datetime"):
            self.times.append(a["datetime"])
        elif tag == "table":
            self._table = {"context": self.context, "caption": "",
                           "rows": []}
            self._table_section = None
        elif tag in ("thead", "tbody", "tfoot") and self._table is not None:
            self._table_section = tag
        elif tag == "caption" and self._table is not None:
            self._in_caption = True
            self._caption_chunks = []
        elif tag == "tr" and self._table is not None:
            self._row = {"section": self._table_section, "cells": []}
        elif tag in ("th", "td") and self._row is not None:
            self._row["cells"].append(tag)

    def handle_endtag(self, tag):
        if tag in CONTAINER_TAGS:
            for i in range(len(self._stack) - 1, -1, -1):
                if self._stack[i][0] == tag:
                    del self._stack[i:]
                    break
        if tag == "title":
            self._in_title = False
        elif tag == "h1" and self._in_h1:
            self.h1_texts.append(normalize_text("".join(self._h1_chunks)))
            self._in_h1 = False
        elif tag in ("h2", "h3") and self._heading is not None:
            level, chunks, ctx, hid = self._heading
            self.headings.append((level, normalize_text("".join(chunks)),
                                  ctx, hid))
            self._heading = None
        elif tag == "script":
            self._skip_depth = max(0, self._skip_depth - 1)
            if self._in_json_ld:
                self.json_ld_raw.append("".join(self._json_ld_chunks))
                self._in_json_ld = False
        elif tag == "style":
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "caption" and self._table is not None:
            self._table["caption"] = normalize_text(
                "".join(self._caption_chunks))
            self._in_caption = False
        elif tag in ("thead", "tbody", "tfoot"):
            self._table_section = None
        elif tag == "tr" and self._table is not None and self._row is not None:
            self._table["rows"].append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            rows = self._table["rows"]
            body_rows = [r for r in rows if r["section"] == "tbody"]
            if body_rows:
                data_rows = len(body_rows)
            else:  # no <tbody>: every row except a header-only first row
                data_rows = len(rows)
                if rows and rows[0]["cells"] and \
                        all(c == "th" for c in rows[0]["cells"]):
                    data_rows -= 1
            self.tables.append({"context": self._table["context"],
                                "caption": self._table["caption"],
                                "data_rows": data_rows})
            self._table = None
            self._row = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_h1:
            self._h1_chunks.append(data)
        if self._in_json_ld:
            self._json_ld_chunks.append(data)
        if self._heading is not None:
            self._heading[1].append(data)
        if self._in_caption:
            self._caption_chunks.append(data)
        if not self._skip_depth and not self._in_title:
            self.text_chunks.append(data)

    @property
    def visible_text(self):
        return normalize_text(" ".join(self.text_chunks))

    def json_ld(self):
        """(parsed blocks, list of parse-error strings)."""
        blocks, errors = [], []
        for raw in self.json_ld_raw:
            try:
                blocks.append(json.loads(raw))
            except json.JSONDecodeError as exc:
                errors.append(str(exc))
        return blocks, errors


def schema_types(node, found=None):
    """All @type values anywhere in a JSON-LD structure (incl. @graph)."""
    if found is None:
        found = set()
    if isinstance(node, dict):
        types = node.get("@type")
        if isinstance(types, str):
            found.add(types)
        elif isinstance(types, list):
            found.update(t for t in types if isinstance(t, str))
        for value in node.values():
            schema_types(value, found)
    elif isinstance(node, list):
        for item in node:
            schema_types(item, found)
    return found


def faq_questions(blocks):
    """Question texts from any FAQPage node in the JSON-LD blocks."""
    questions = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("@type") == "FAQPage":
                main = node.get("mainEntity") or []
                if isinstance(main, dict):
                    main = [main]
                for entry in main if isinstance(main, list) else []:
                    if isinstance(entry, dict) and entry.get("name"):
                        questions.append(normalize_text(entry["name"]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for block in blocks:
        walk(block)
    return questions


class Audit:
    """Records named checks; each check tracks pass count and failures."""

    def __init__(self):
        self.checks = {}   # name -> {"passed": int, "total": int, "failures": []}
        self.warnings = []

    def record(self, name, ok, failure=None):
        check = self.checks.setdefault(
            name, {"passed": 0, "total": 0, "failures": []})
        check["total"] += 1
        if ok:
            check["passed"] += 1
        elif failure:
            check["failures"].append(failure)

    @property
    def errors(self):
        return [f for c in self.checks.values() for f in c["failures"]]

    def failed_checks(self):
        return {n: c for n, c in self.checks.items()
                if c["passed"] < c["total"]}


def resolve(out, base_path, href):
    """Map an internal href to a file inside out/, or None if external."""
    if href.startswith(("http://", "https://", "mailto:", "#", "tel:")):
        return None
    path = href.split("#")[0].split("?")[0]
    if base_path != "/" and path.startswith(base_path):
        path = "/" + path[len(base_path):]
    rel = path.lstrip("/")
    if rel == "":
        return out / "index.html"
    if "." not in rel.rsplit("/", 1)[-1]:
        # Extensionless clean URL -> committed .html file Pages serves.
        return out / (rel + ".html")
    return out / rel


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def parse_page(path):
    page = Page()
    page.feed(path.read_text(encoding="utf-8", errors="replace"))
    page.close()
    return page


def check_schema(audit, name, label, page, required_types):
    blocks, errors = page.json_ld()
    if errors:
        audit.record(name, False,
                     f"{label}: JSON-LD does not parse ({errors[0]})")
        return blocks
    if not blocks:
        audit.record(name, False, f"{label}: no JSON-LD blocks found")
        return blocks
    found = set()
    for block in blocks:
        found |= schema_types(block)
    missing = [t for t in required_types if t not in found]
    audit.record(name, not missing,
                 f"{label}: JSON-LD missing type(s) {', '.join(missing)} "
                 f"(found: {', '.join(sorted(found)) or 'none'})")
    return blocks


def audit_post(audit, post, page, page_file, out, base_path, canonical_url,
               by_slug=None):
    slug = post["slug"]
    exists = page is not None
    audit.record("Post page exists (title-named file)", exists,
                 f"{slug}: {page_file} missing")
    audit.record("Page filename from full title",
                 page_file.name == post_file(post),
                 f"{slug}: file {page_file.name} != {post_file(post)}")
    if not exists:
        for name in ("Exactly one H1 (= title)",
                     "Canonical self-referencing (extensionless)",
                     "JSON-LD URLs extensionless",
                     "Internal links extensionless, no old slugs",
                     "Meta description 100-170 chars", "OpenGraph meta",
                     "Twitter meta", "Meta robots index,follow",
                     "JSON-LD WebPage+Article+BreadcrumbList+FAQPage",
                     "FAQ visible in HTML",
                     "Exactly 3 related links resolving",
                     "Alternatives/comparison table (caption + rows)",
                     "Official link rel=nofollow", "Visible publish date"):
            audit.record(name, False, f"{slug}: page missing")
    else:
        audit.record("Exactly one H1 (= title)",
                     page.h1_count == 1
                     and page.h1_texts == [normalize_text(post["title"])],
                     f"{slug}: H1s {page.h1_texts}, expected exactly "
                     f"[{post['title']!r}]")

        canonical_ok = page.canonicals == [canonical_url]
        audit.record(
            "Canonical self-referencing (extensionless)",
            canonical_ok and not canonical_url.endswith(".html"),
            f"{slug}: canonical {page.canonicals or 'missing'}, "
            f"expected [{canonical_url}]")

        description = page.metas.get("description", "")
        audit.record(
            "Meta description 100-170 chars",
            META_MIN <= len(description) <= META_MAX,
            f"{slug}: meta description is {len(description)} chars, "
            f"expected {META_MIN}-{META_MAX}")

        for name, required in (("OpenGraph meta", OG_REQUIRED),
                               ("Twitter meta", TWITTER_REQUIRED)):
            missing = [k for k in required if not page.metas.get(k)]
            audit.record(name, not missing,
                         f"{slug}: missing {', '.join(missing)}")

        robots = page.metas.get("robots", "").lower()
        audit.record(
            "Meta robots index,follow",
            "index" in robots and "follow" in robots
            and "noindex" not in robots and "nofollow" not in robots,
            f"{slug}: meta robots is {robots!r}, expected index,follow...")

        blocks = check_schema(
            audit, "JSON-LD WebPage+Article+BreadcrumbList+FAQPage", slug, page,
            POST_SCHEMA_TYPES)

        def ld_urls(node):
            if isinstance(node, dict):
                for v in node.values():
                    yield from ld_urls(v)
            elif isinstance(node, list):
                for v in node:
                    yield from ld_urls(v)
            elif isinstance(node, str) and node.startswith("http"):
                yield node
        bad_ld = [u for b in blocks for u in ld_urls(b)
                  if u.split("?")[0].endswith(".html")]
        audit.record("JSON-LD URLs extensionless", not bad_ld,
                     f"{slug}: JSON-LD .html URL(s) {bad_ld[:3]}")
        old_slugs = [o for o, p in (by_slug or {}).items()
                     if post_type(p) != "guide"]
        old_hrefs = {f"{base_path}{old}" for old in old_slugs}
        old_hrefs |= {f"{base_path}{old}/" for old in old_slugs}
        bad_links = [href for href, _r, _c in page.links
                     if href.startswith("/")
                     and (href.split("#")[0].endswith(".html")
                          or href in old_hrefs)]
        audit.record("Internal links extensionless, no old slugs",
                     not bad_links,
                     f"{slug}: bad internal link(s) {bad_links[:5]}")

        # FAQ must be visible, not only in schema, and before Related Posts.
        questions = faq_questions(blocks)
        faq_idx = next(
            (i for i, (_lvl, text, ctx, hid) in enumerate(page.headings)
             if ctx == "faq" or hid == "faq"
             or re.search(r"\bfaq\b|frequently asked questions",
                          text, re.IGNORECASE)),
            None)
        related_idx = next(
            (i for i, (_lvl, text, ctx, hid) in enumerate(page.headings)
             if ctx == "related" or hid == "related"
             or text.lower() == "related posts"),
            None)
        visible = page.visible_text
        missing_q = [q for q in questions
                     if q not in visible and q.rstrip("?.") not in visible]
        faq_problems = []
        if faq_idx is None:
            faq_problems.append("no FAQ heading")
        if len(questions) != 3:
            faq_problems.append(
                f"{len(questions)} FAQPage question(s) in schema, expected 3")
        if missing_q:
            faq_problems.append(
                f"{len(missing_q)} schema question(s) not visible in page "
                f"text (e.g. {missing_q[0]!r})")
        if faq_idx is not None and related_idx is not None \
                and faq_idx > related_idx:
            faq_problems.append("FAQ section is after Related Posts")
        audit.record("FAQ visible in HTML", not faq_problems,
                     f"{slug}: " + "; ".join(faq_problems))

        # Card image link + title link point to the same post: count
        # distinct related destinations, not raw anchors.
        related = list(dict.fromkeys(
            href for href, _rel, ctx in page.links
            if ctx == "related" and "/category/" not in href
            and resolve(out, base_path, href) is not None))
        unresolved = [href for href in related
                      if not resolve(out, base_path, href).exists()]
        expected_related = {
            f"{base_path}{title_slug(by_slug[r])}"
            for r in post["related"]} if by_slug else set()
        audit.record(
            "Exactly 3 related links resolving",
            len(related) == 3 and not unresolved
            and len(set(related)) == len(related)
            and set(related) == expected_related,
            f"{slug}: {len(related)} related internal link(s) "
            f"{related}, unresolved: {unresolved or 'none'}")

        is_guide = post_type(post) == "guide"
        table_ctx = "comparison" if is_guide else "alternatives"
        expected_rows = len(post.get("tools", [])) if is_guide else 3
        table = next((t for t in page.tables
                      if t["context"] == table_ctx), None)
        if table is None and page.tables:
            table = page.tables[0]
        audit.record(
            "Alternatives/comparison table (caption + rows)",
            table is not None and bool(table["caption"])
            and table["data_rows"] == expected_rows,
            f"{slug}: table "
            + ("missing" if table is None else
               f"caption={table['caption']!r}, "
               f"data rows={table['data_rows']}, expected caption + "
               f"{expected_rows} rows"))

        if is_guide:
            bad_official = []
            for tool in post.get("tools", []):
                rels = [rel for href, rel, _ctx in page.links
                        if href == tool["official_url"]]
                if not rels or not any("nofollow" in r.split() for r in rels):
                    bad_official.append(tool["name"])
            audit.record(
                "Official link rel=nofollow", not bad_official,
                f"{slug}: official link(s) missing/nofollow for "
                f"{bad_official}")
            hrefs_all = {href for href, _r, _c in page.links}
            linked = [t for t in post.get("tools", []) if t.get("slug")
                      and by_slug and t["slug"] in by_slug
                      and f"{base_path}{title_slug(by_slug[t['slug']])}"
                      in hrefs_all]
            audit.record(
                "Guide internal links >= 3 (tools + related)",
                len(linked) + len(post.get("related", [])) >= 3,
                f"{slug}: {len(linked)} tool links + "
                f"{len(post.get('related', []))} related")
            if post["title"].startswith("How to"):
                types_found = set()
                for b in blocks:
                    types_found |= schema_types(b)
                audit.record(
                    "HowTo schema on How-to guides",
                    "HowTo" in types_found,
                    f"{slug}: HowTo JSON-LD missing")
        else:
            official = [rel for href, rel, _ctx in page.links
                        if href == post.get("official_url")]
            audit.record(
                "Official link rel=nofollow",
                bool(official)
                and any("nofollow" in rel.split() for rel in official),
                f"{slug}: official link {post.get('official_url')} "
                f"missing or without rel=nofollow (found rels: {official})")

        audit.record(
            "Visible publish date",
            any(t.startswith(post.get("published_date") or "2026-12-13") for t in page.times),
            f"{slug}: no visible publish <time> "
            f"(found: {page.times or 'none'})")

        raw = page_file.read_text(encoding="utf-8", errors="replace")
        audit.record(
            "Byline + author credit (Ahyan / Ahyan Creations LTD)",
            f"By {AUTHOR} · {ORGANIZATION}" in raw
            and f'"author": {{"@type": "Person", "name": "{AUTHOR}"}}' in raw
            and page.metas.get("author") == AUTHOR,
            f"{slug}: byline, Article Person author or meta author "
            f"credit missing")
        href_set = {href for href, _r, _c in page.links}
        audit.record(
            "Header menu (9 categories + About/Privacy/Terms/Contact)",
            'class="site-menu"' in raw
            and 'id="site-menu-panel"' in raw
            and raw.count('class="menu-link" href="'
                          f'{base_path}category/') == 9
            and ">Terms and Conditions</span>" in raw
            and ">Privacy Policy</span>" in raw,
            f"{slug}: header menu or its category/company links missing")
        audit.record(
            "Footer company links + copyright credit",
            all(f"{base_path}{c['slug']}" in href_set
                for c in COMPANY_PAGES)
            and all(f"{base_path}{x}" in href_set for x in
                    ("sitemap.xml", "feed.xml", "posts.json"))
            and f"© 2026 {ORGANIZATION}. All rights reserved." in raw
            and f"Founded by {AUTHOR}" in raw,
            f"{slug}: footer company links or copyright credit missing")
        audit.record(
            "Real-time view counter (placeholder + script, no fake count)",
            f'data-view-count data-slug="{slug}"' in raw
            and "<span data-view-number></span> views" in raw
            and f"{base_path}api/views" in raw
            and "sessionStorage" in raw,
            f"{slug}: view-counter placeholder/script missing or a "
            f"count is hard-coded")
        audit.record(
            "Thumbnail hero image + og:image/twitter:image",
            'class="post-hero"' in raw
            and bool(page.metas.get("og:image"))
            and page.metas.get("twitter:image") == page.metas.get("og:image")
            and page.metas.get("twitter:card") == "summary_large_image"
            and '"@type": "ImageObject"' in raw,
            f"{slug}: hero image, og:image, twitter:image or Article "
            f"ImageObject missing")

    lo, hi = WORD_TARGET
    count = word_count(post)
    audit.record(f"Word count {lo}-{hi}", lo <= count <= hi,
                 f"{slug}: {count} words, target {lo}-{hi}")


def audit_site(audit, out, base_path, origin, published, categories,
               indexable_pages, content_file_count):
    """Site-level checks. Returns (sitemap_url_count, feed_item_count)."""
    prefix = origin + base_path

    # Uniqueness across indexable pages (home, categories, posts; not 404).
    for name, values in (
            ("Titles unique across site",
             [p.title.strip() for p in indexable_pages.values()]),
            ("Meta descriptions unique across site",
             [p.metas.get("description", "")
              for p in indexable_pages.values()]),
            ("Canonicals unique across site",
             [p.canonicals[0] if p.canonicals else ""
              for p in indexable_pages.values()])):
        seen, dupes = set(), set()
        for value in values:
            if value and value in seen:
                dupes.add(value)
            seen.add(value)
        audit.record(name, not dupes,
                     f"duplicate value(s): {sorted(dupes)[:3]}")

    home_file = out / "index.html"
    if home_file.exists():
        check_schema(audit, "Home JSON-LD WebSite+Organization", "home",
                     parse_page(home_file), HOME_SCHEMA_TYPES)
    else:
        audit.record("Home JSON-LD WebSite+Organization", False,
                     "home: index.html missing")

    if home_file.exists():
        home_raw = home_file.read_text(encoding="utf-8", errors="replace")
        audit.record(
            "Organization founder + contact email",
            f'"founder": {{"@type": "Person", "name": "{AUTHOR}"}}'
            in home_raw and SUPPORT_EMAIL in home_raw,
            "home: Organization founder Ahyan / support email missing")
        # Homepage carries ALL published posts + live search only:
        # every post linked once as a card, one search bar on top,
        # NO category showcase/filter pills (categories are in the
        # header Menu and Footer), SearchAction schema whose ?q=
        # target the page script actually honours.
        home_problems = []
        card_count = home_raw.count('class="card"')
        if card_count != len(published):
            home_problems.append(
                f"{card_count} post cards, expected {len(published)}")
        missing = [p["slug"] for p in published
                   if f'href="{base_path}{title_slug(p)}"' not in home_raw]
        if missing:
            home_problems.append(
                f"{len(missing)} post(s) not linked: {missing[:3]}")
        for banned_home, label in (
                ('data-filter="', "category filter pills present"),
                ('class="category-grid"', "category showcase present"),
                ('class="category-card"', "category cards present"),
                ("Browse by job", "category showcase heading present"),
                ('class="popular-searches"', "popular chips present")):
            if banned_home in home_raw:
                home_problems.append(label)
        for needle, label in (
                ('id="site-search" name="q" type="search"', "search input"),
                ('id="all-posts-grid"', "all-posts grid"),
                ('id="result-count" aria-live="polite"', "result count"),
                ('id="posts-pager"', "posts pager"),
                ('id="prev-page" disabled>Previous</button>',
                 "Previous button"),
                ('id="next-page">Load More</button>', "Load More button"),
                ('id="page-status" aria-live="polite"', "page status"),
                ("var PER_PAGE = 10", "10-per-page pager script"),
                ('"SearchAction"', "SearchAction"),
                ("?q={search_term_string}", "SearchAction target")):
            if needle not in home_raw:
                home_problems.append(f"missing {label}")
        audit.record(
            "Homepage all posts + search/pager (no category filter) + SearchAction",
            not home_problems,
            "home: " + "; ".join(home_problems))
    for company in COMPANY_PAGES:
        company_file = out / f"{company['slug']}.html"
        if not company_file.exists():
            audit.record("Company pages (About/Contact/Privacy/Terms)",
                         False, f"{company['slug']}.html missing")
            continue
        cpage = parse_page(company_file)
        craw = company_file.read_text(encoding="utf-8", errors="replace")
        problems = []
        if cpage.h1_texts != [company["title"]]:
            problems.append(f"H1 {cpage.h1_texts}")
        if cpage.canonicals != [f"{prefix}{company['slug']}"]:
            problems.append(f"canonical {cpage.canonicals}")
        if not (100 <= len(cpage.metas.get("description", "")) <= 170):
            problems.append("meta description length")
        if any(not cpage.metas.get(k)
               for k in OG_REQUIRED + TWITTER_REQUIRED):
            problems.append("OG/Twitter meta")
        if "index" not in cpage.metas.get("robots", ""):
            problems.append("robots not index")
        if f'"{company["schema_type"]}"' not in craw \
                or '"BreadcrumbList"' not in craw:
            problems.append("JSON-LD type/breadcrumb")
        audit.record("Company pages (About/Contact/Privacy/Terms)",
                     not problems,
                     f"{company['slug']}: " + "; ".join(problems))
    contact_file = out / "contact-us.html"
    contact_raw = contact_file.read_text(
        encoding="utf-8", errors="replace") if contact_file.exists() else ""
    audit.record(
        "Contact form opens Gmail compose (Subject/Message/Send)",
        all(needle in contact_raw for needle in (
            'action="https://mail.google.com/mail/"', 'method="get"',
            'name="view" value="cm"', 'name="fs" value="1"',
            f'name="to" value="{SUPPORT_EMAIL}"',
            'for="contact-subject">Subject</label>',
            'id="contact-subject" name="su" type="text" required',
            'for="contact-message">Message</label>',
            'id="contact-message" name="body"',
            ">Send Message</button>",
            f'href="mailto:{SUPPORT_EMAIL}"')),
        "contact-us: Gmail compose form fields/action incomplete")

    for category in categories:
        slug = category_slug(category)
        cat_file = out / "category" / f"{slug}.html"
        if cat_file.exists():
            check_schema(audit, "Category JSON-LD CollectionPage+"
                         "BreadcrumbList+ItemList", f"category/{slug}",
                         parse_page(cat_file), CATEGORY_SCHEMA_TYPES)
        else:
            audit.record("Category JSON-LD CollectionPage+BreadcrumbList+"
                         "ItemList", False,
                         f"category/{slug}: page missing")

    # --- Free Limits Index dataset page --------------------------------
    index_file = out / f"{FREE_LIMITS_SLUG}.html"
    if not index_file.exists():
        audit.record("Free Limits Index page + dataset", False,
                     f"{FREE_LIMITS_SLUG}.html missing")
    else:
        ipage = parse_page(index_file)
        iraw = index_file.read_text(encoding="utf-8", errors="replace")
        tool_count = len([p for p in published
                          if post_type(p) == "tool-guide"])
        problems = []
        if ipage.h1_texts != ["Free Limits Index"]:
            problems.append(f"H1 {ipage.h1_texts}")
        if ipage.canonicals != [f"{prefix}{FREE_LIMITS_SLUG}"]:
            problems.append(f"canonical {ipage.canonicals}")
        if not (100 <= len(ipage.metas.get("description", "")) <= 170):
            problems.append("meta description length")
        if any(not ipage.metas.get(k)
               for k in OG_REQUIRED + TWITTER_REQUIRED):
            problems.append("OG/Twitter meta")
        if "index" not in ipage.metas.get("robots", ""):
            problems.append("robots not index")
        for needle in ('"Dataset"', '"WebPage"', '"BreadcrumbList"',
                       '"FAQPage"', 'id="index-search"',
                       'id="index-category"', 'id="cite-snippet"',
                       f'href="{base_path}{FREE_LIMITS_SLUG}.csv"',
                       f'href="{base_path}{FREE_LIMITS_SLUG}.json"'):
            if needle not in iraw:
                problems.append(f"missing {needle}")
        if iraw.count('data-status="') != tool_count:
            problems.append(f"table rows {iraw.count('data-status=')} "
                            f"!= {tool_count} tools")
        for ext in ("csv", "json"):
            if not (out / f"{FREE_LIMITS_SLUG}.{ext}").exists():
                problems.append(f"{FREE_LIMITS_SLUG}.{ext} missing")
        audit.record("Free Limits Index page + dataset", not problems,
                     f"{FREE_LIMITS_SLUG}: " + "; ".join(problems))

    # --- Visitors statistics page ---------------------------------------
    visitors_file = out / f"{VISITORS_SLUG}.html"
    if not visitors_file.exists():
        audit.record("Visitors statistics page + API", False,
                     f"{VISITORS_SLUG}.html missing")
    else:
        vpage = parse_page(visitors_file)
        vraw = visitors_file.read_text(encoding="utf-8", errors="replace")
        problems = []
        if vpage.h1_texts != ["Visitors"]:
            problems.append(f"H1 {vpage.h1_texts}")
        if vpage.canonicals != [f"{prefix}{VISITORS_SLUG}"]:
            problems.append(f"canonical {vpage.canonicals}")
        if not (100 <= len(vpage.metas.get("description", "")) <= 170):
            problems.append("meta description length")
        if any(not vpage.metas.get(k)
               for k in OG_REQUIRED + TWITTER_REQUIRED):
            problems.append("OG/Twitter meta")
        if "index" not in vpage.metas.get("robots", ""):
            problems.append("robots not index")
        for needle in ('"WebPage"', '"BreadcrumbList"',
                       'id="stat-total"', 'id="stat-today"',
                       'id="stat-now"', 'id="visitors-posts"',
                       "Most Read Posts", 'id="post-views-toggle"',
                       'id="visitors-countries"',
                       'id="visitors-days"',
                       "Counting since 13 December 2026",
                       f"{base_path}api/visitors",
                       f'href="{base_path}{VISITORS_SLUG}"'):
            if needle not in vraw:
                problems.append(f"missing {needle}")
        if vraw.count("atOptions") != 0:
            problems.append("Adsterra banner on visitors page "
                            "(A-ADS header/footer only)")
        visitors_fn = ROOT / "functions" / "api" / "visitors.js"
        if not visitors_fn.exists() or "stats:agg" not in \
                visitors_fn.read_text(encoding="utf-8", errors="replace") \
                or "totalPostViews" not in \
                visitors_fn.read_text(encoding="utf-8", errors="replace") \
                or "stats:browser:" not in \
                visitors_fn.read_text(encoding="utf-8", errors="replace"):
            problems.append("functions/api/visitors.js missing")
        home_raw = (out / "index.html").read_text(
            encoding="utf-8", errors="replace") \
            if (out / "index.html").exists() else ""
        if f"{base_path}api/visitors" not in home_raw or \
                "visitor-counted" not in home_raw:
            problems.append("visitor beacon missing from homepage")
        audit.record("Visitors statistics page + API", not problems,
                     f"{VISITORS_SLUG}: " + "; ".join(problems))

    # --- sitemap.xml -----------------------------------------------------
    expected_urls = {prefix}
    expected_urls |= {f"{prefix}category/{category_slug(c)}"
                      for c in categories}
    expected_urls |= {f"{prefix}{title_slug(p)}" for p in published}
    expected_urls |= {f"{prefix}{c['slug']}" for c in COMPANY_PAGES}
    expected_urls.add(f"{prefix}{FREE_LIMITS_SLUG}")
    expected_urls.add(f"{prefix}{VISITORS_SLUG}")
    sitemap_urls = {}
    sitemap_file = out / "sitemap.xml"
    if not sitemap_file.exists():
        audit.record("Sitemap exact URL set", False, "sitemap.xml missing")
        audit.record("Sitemap lastmod on every URL", False,
                     "sitemap.xml missing")
    else:
        try:
            root_el = ET.parse(sitemap_file).getroot()
            for url_el in root_el.iter():
                if local_name(url_el.tag) != "url":
                    continue
                loc = lastmod = None
                for child in url_el:
                    if local_name(child.tag) == "loc":
                        loc = (child.text or "").strip()
                    elif local_name(child.tag) == "lastmod":
                        lastmod = (child.text or "").strip()
                if loc:
                    sitemap_urls[loc] = lastmod
        except ET.ParseError as exc:
            audit.record("Sitemap exact URL set", False,
                         f"sitemap.xml does not parse: {exc}")
            audit.record("Sitemap lastmod on every URL", False,
                         "sitemap.xml does not parse")
        else:
            missing = sorted(expected_urls - set(sitemap_urls))
            extra = sorted(set(sitemap_urls) - expected_urls)
            audit.record(
                "Sitemap exact URL set", not missing and not extra,
                f"sitemap.xml has {len(sitemap_urls)} URLs, expected "
                f"{len(expected_urls)}; missing: {missing[:5]}"
                f"{'...' if len(missing) > 5 else ''}; extra: {extra[:5]}"
                f"{'...' if len(extra) > 5 else ''}")
            for loc in sorted(expected_urls):
                audit.record("Sitemap lastmod on every URL",
                             bool(sitemap_urls.get(loc)),
                             f"sitemap.xml: {loc} has no <lastmod>")
            odd = sorted({v for v in sitemap_urls.values()
                          if v and v not in ("2026-12-13", "2026-12-15")})
            if odd:
                audit.warnings.append(
                    f"sitemap.xml: lastmod value(s) {odd} differ from "
                    f"{AUDIT_DATE}")

    # --- robots.txt ------------------------------------------------------
    robots_file = out / "robots.txt"
    sitemap_line = f"Sitemap: {prefix}sitemap.xml"
    robots_ok = False
    if robots_file.exists():
        robots_ok = any(
            line.strip().lower() == sitemap_line.lower()
            for line in robots_file.read_text(
                encoding="utf-8", errors="replace").splitlines())
    audit.record("robots.txt Sitemap line", robots_ok,
                 f"robots.txt missing line {sitemap_line!r}"
                 if robots_file.exists() else "robots.txt missing")

    # --- posts.json (repo root) ------------------------------------------
    posts_json_file = out / "posts.json"
    entries = None
    if not posts_json_file.exists():
        audit.record("posts.json counts", False, "posts.json missing")
        audit.record("posts.json entries match content", False,
                     "posts.json missing")
    else:
        try:
            data = json.loads(posts_json_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            audit.record("posts.json counts", False,
                         f"posts.json does not parse: {exc}")
            audit.record("posts.json entries match content", False,
                         "posts.json does not parse")
        else:
            entries = data.get("posts") if isinstance(data, dict) else None
            total = data.get("total_posts") if isinstance(data, dict) else None
            counts_ok = (isinstance(entries, list)
                         and total == EXPECTED_TOTAL_POSTS
                         and len(entries) == content_file_count
                         and len(entries) == len(published))
            audit.record(
                "posts.json counts", counts_ok,
                f"posts.json: total_posts={total!r} (expected "
                f"{EXPECTED_TOTAL_POSTS}), posts list length="
                f"{len(entries) if isinstance(entries, list) else 'n/a'} "
                f"(content files: {content_file_count}, published: "
                f"{len(published)})")
            if isinstance(entries, list):
                by_slug = {p["slug"]: p for p in published}
                entry_slugs = [e.get("slug") if isinstance(e, dict) else None
                               for e in entries]
                if set(entry_slugs) != set(by_slug) \
                        or len(entry_slugs) != len(set(entry_slugs)):
                    audit.record(
                        "posts.json entries match content", False,
                        "posts.json slug set does not match the "
                        "published posts exactly")
                for entry in entries:
                    if not isinstance(entry, dict) \
                            or entry.get("slug") not in by_slug:
                        continue
                    post = by_slug[entry["slug"]]
                    problems = []
                    if entry.get("title") != post["title"]:
                        problems.append(
                            f"title {entry.get('title')!r} != content "
                            f"{post['title']!r}")
                    expected_canonical = f"{prefix}{title_slug(post)}"
                    if entry.get("canonical_url") != expected_canonical:
                        problems.append(
                            f"canonical_url {entry.get('canonical_url')!r} "
                            f"!= {expected_canonical!r}")
                    if entry.get("file") != post_file(post):
                        problems.append(
                            f"file {entry.get('file')!r} "
                            f"!= {post_file(post)!r}")
                    if entry.get("path") != f"{base_path}{title_slug(post)}":
                        problems.append(
                            f"path {entry.get('path')!r} != "
                            f"{base_path}{title_slug(post)!r}")
                    if "status" in entry and entry["status"] != "published":
                        problems.append(f"status {entry['status']!r}")
                    if entry.get("type") != post_type(post):
                        problems.append(
                            f"type {entry.get('type')!r} != {post_type(post)!r}")
                    audit.record("posts.json entries match content",
                                 not problems,
                                 f"posts.json {post['slug']}: "
                                 + "; ".join(problems))
            else:
                audit.record("posts.json entries match content", False,
                             "posts.json has no posts list")

    # --- content/posts-index.json ---------------------------------------
    index_file = ROOT / "content" / "posts-index.json"
    index_count = None
    if index_file.exists():
        try:
            index_data = json.loads(index_file.read_text(encoding="utf-8"))
            if isinstance(index_data, list):
                index_count = len(index_data)
            elif isinstance(index_data, dict):
                if isinstance(index_data.get("posts"), list):
                    index_count = len(index_data["posts"])
                elif isinstance(index_data.get("total_posts"), int):
                    index_count = index_data["total_posts"]
        except json.JSONDecodeError:
            index_count = None
    root_count = len(entries) if isinstance(entries, list) else None
    audit.record(
        "content/posts-index.json matches posts.json",
        index_count is not None and root_count is not None
        and index_count == root_count,
        "content/posts-index.json missing or unparseable"
        if not index_file.exists() or index_count is None else
        f"content/posts-index.json count {index_count} != "
        f"posts.json count {root_count}")

    # --- feed.xml ---------------------------------------------------------
    feed_file = out / "feed.xml"
    feed_items = 0
    if not feed_file.exists():
        audit.record("feed.xml items", False, "feed.xml missing")
        audit.record("feed.xml links extensionless title URLs", False,
                     "feed.xml missing")
    else:
        try:
            feed_root = ET.parse(feed_file).getroot()
            feed_items = sum(1 for el in feed_root.iter()
                             if local_name(el.tag) == "item")
            feed_links = {(el.text or "").strip()
                          for el in feed_root.iter()
                          if local_name(el.tag) == "link"
                          and (el.text or "").strip().startswith(prefix)
                          and (el.text or "").strip() != prefix}
            expected_feed = {f"{prefix}{title_slug(p)}"
                             for p in published}
            audit.record("feed.xml links extensionless title URLs",
                         feed_links == expected_feed,
                         f"feed.xml links differ: missing "
                         f"{sorted(expected_feed - feed_links)[:3]}, extra "
                         f"{sorted(feed_links - expected_feed)[:3]}")
        except ET.ParseError as exc:
            audit.record("feed.xml items", False,
                         f"feed.xml does not parse: {exc}")
            audit.record("feed.xml links extensionless title URLs", False,
                         "feed.xml does not parse")
        else:
            audit.record("feed.xml items", feed_items == len(published),
                         f"feed.xml has {feed_items} <item>s, expected "
                         f"{len(published)}")

    # --- _headers / favicon ----------------------------------------------
    headers_file = out / "_headers"
    audit.record("_headers exists", headers_file.exists(),
                 "_headers missing")
    if headers_file.exists() and not headers_file.read_text(
            encoding="utf-8", errors="replace").strip():
        audit.warnings.append("_headers exists but is empty")
    redirects_file = out / "_redirects"
    redirect_lines = []
    if redirects_file.exists():
        redirect_lines = [line.split() for line in
                          redirects_file.read_text(
                              encoding="utf-8", errors="replace").splitlines()
                          if line.strip() and not line.strip().startswith("#")]
    tool_posts = [p for p in published if post_type(p) != "guide"]
    expected_redirects = (
        {(f"{base_path}{p['slug']}", f"{base_path}{title_slug(p)}")
         for p in tool_posts} |
        {(f"{base_path}{p['slug']}/", f"{base_path}{title_slug(p)}")
         for p in tool_posts} |
        {(f"{base_path}category/{category_slug(c)}/",
          f"{base_path}category/{category_slug(c)}")
         for c in categories})
    actual_redirects = {(parts[0], parts[1]) for parts in redirect_lines
                        if len(parts) >= 2}
    # No rule may point extensionless -> .html (loops against Pages'
    # own .html -> extensionless redirect) or at itself.
    loop_rules = [parts for parts in redirect_lines
                  if len(parts) >= 2
                  and (parts[1].endswith(".html")
                       or parts[0] == parts[1])]
    audit.record(
        "_redirects old short slugs -> title URLs (no loop rules)",
        actual_redirects == expected_redirects and not loop_rules
        and all(len(parts) == 3 and parts[2] == "301"
                for parts in redirect_lines),
        "_redirects missing" if not redirects_file.exists() else
        f"_redirects has {len(redirect_lines)} rules, expected "
        f"{len(expected_redirects)} 301s (tool-guide posts x bare+slash, "
        f"category folder forms); loop rules: {loop_rules or 'none'}; "
        f"missing: {sorted(expected_redirects - actual_redirects)[:3]}; "
        f"extra: {sorted(actual_redirects - expected_redirects)[:3]}")
    audit.record("assets/favicon.svg exists",
                 (out / "assets" / "favicon.svg").exists(),
                 "assets/favicon.svg missing")

    # --- view counter function + privacy + internal linking --------------
    views_fn = ROOT / "functions" / "api" / "views.js"
    views_src = views_fn.read_text(encoding="utf-8", errors="replace") \
        if views_fn.exists() else ""
    audit.record(
        "View counter Pages Function (KV binding VIEWS)",
        views_fn.exists() and "VIEWS" in views_src
        and "onRequestGet" in views_src and "onRequestPost" in views_src,
        "functions/api/views.js missing or lacks VIEWS binding/handlers")
    privacy_file = out / "privacy-policy.html"
    privacy_raw = privacy_file.read_text(encoding="utf-8", errors="replace") \
        if privacy_file.exists() else ""
    audit.record(
        "Privacy Policy discloses aggregate view counting",
        "view count" in privacy_raw and "sessionStorage" in privacy_raw
        and "aggregate" in privacy_raw,
        "privacy-policy.html does not disclose view counting")
    thumbs_file = ROOT / "content" / "thumbnails.json"
    thumbs = {}
    if thumbs_file.exists():
        try:
            thumbs = json.loads(thumbs_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            thumbs = {}
    allowed_hosts = ("images.pexels.com", "images.unsplash.com",
                     "cdn.pixabay.com", "upload.wikimedia.org")
    thumb_urls = [(thumbs.get(p["slug"]) or {}).get("image_url", "")
                  for p in published]
    audit.record(
        "thumbnails.json covers all posts (free-license hosts, unique)",
        len(published) == EXPECTED_TOTAL_POSTS
        and all(u.startswith("https://") and
                u.split("/")[2] in allowed_hosts for u in thumb_urls)
        and len(set(thumb_urls)) == len(thumb_urls)
        and bool((thumbs.get("_default") or {}).get("image_url")),
        f"thumbnails.json: {sum(bool(u) for u in thumb_urls)}/"
        f"{len(published)} URLs, {len(set(thumb_urls))} unique, "
        f"hosts must be {allowed_hosts}")
    sitemap_raw = (out / "sitemap.xml").read_text(
        encoding="utf-8", errors="replace") \
        if (out / "sitemap.xml").exists() else ""
    audit.record(
        "Sitemap image:image entries (one per post)",
        sitemap_raw.count("<image:image>") == len(published),
        f"sitemap.xml has {sitemap_raw.count('<image:image>')} "
        f"image entries, expected {len(published)}")
    feed_raw = (out / "feed.xml").read_text(
        encoding="utf-8", errors="replace") \
        if (out / "feed.xml").exists() else ""
    audit.record(
        "feed.xml media:content thumbnails",
        feed_raw.count("<media:content") == len(published),
        f"feed.xml has {feed_raw.count('<media:content')} "
        f"media:content entries, expected {len(published)}")
    # No orphan posts: every published post is linked from its category
    # page (in addition to related/alternative/guide internal links).
    for post in published:
        cat_page = indexable_pages.get(
            f"category/{category_slug(post['category'])}")
        cat_hrefs = {href for href, _r, _c in cat_page.links} \
            if cat_page is not None else set()
        audit.record(
            "No orphan posts (linked from category page)",
            f"{base_path}{title_slug(post)}" in cat_hrefs,
            f"{post['slug']}: not linked from its category page")

    # --- A-ADS + Adsterra units present (ads enabled) ------------------
    import json as _json
    _cfg = _json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    _ads = _cfg.get("ads", {})
    if _ads.get("enabled"):
        _unit = str(_ads.get("a_ads", {}).get("unit_id", ""))
        _adst = _ads.get("adsterra", {})
        _native = _adst.get("native_banner", {})
        _b300 = _adst.get("banner_300x250", {})
        _b728 = _adst.get("banner_728x90", {})
        _home = (out / "index.html").read_text(encoding="utf-8",
                                              errors="replace")
        audit.record(
            "A-ADS unit iframe on homepage (no placeholder boxes)",
            f"data-aa='{_unit}'" in _home
            and f"acceptable.a-ads.com/{_unit}/?size=Adaptive" in _home
            and _home.count(f"data-aa='{_unit}'") == 2
            and "ad-slot--placeholder" not in _home
            and 'id="frame"' not in _home,
            f"homepage missing A-ADS unit {_unit} or has placeholder/"
            f"duplicate frame id")
        audit.record(
            "Adsterra 728x90 banner on homepage (only atOptions unit)",
            f"'key': '{_b728.get('key', '')}'" in _home
            and str(_b728.get("script_src", "")) in _home
            and _home.count("atOptions") == 1
            and str(_b300.get("key", "")) not in _home
            and str(_native.get("container_id", "")) not in _home,
            "homepage must carry exactly the Adsterra 728x90 banner "
            "and no 300x250/Native unit")
        _sample = next((p for p in published
                        if post_type(p) == "tool-guide"), None)
        if _sample is not None:
            _raw = (out / post_file(_sample)).read_text(
                encoding="utf-8", errors="replace")
            audit.record(
                "A-ADS header/native/footer + Adsterra Native/300x250 "
                "on sample post",
                _raw.count(f"data-aa='{_unit}'") == 3
                and str(_native.get("script_src", "")) in _raw
                and f'id="{_native.get("container_id", "")}"' in _raw
                and f"'key': '{_b300.get('key', '')}'" in _raw
                and str(_b300.get("script_src", "")) in _raw
                and _raw.count("atOptions") == 1
                and str(_b728.get("key", "")) not in _raw,
                "sample post must carry A-ADS x3, Adsterra Native and "
                "exactly one atOptions banner (300x250, never 728x90)")

    # --- banned ad patterns ----------------------------------------------
    scanned = 0
    if out.exists():
        scan_files = (sorted(out.glob("*.html")) +
                      sorted((out / "category").glob("*.html"))
                      if (out / "category").is_dir()
                      else sorted(out.glob("*.html")))
        scan_files += [out / name for name in
                       ("sitemap.xml", "robots.txt", "feed.xml",
                        "_headers", "_redirects", "posts.json")]
        if (out / "assets").is_dir():
            scan_files += sorted((out / "assets").glob("*.css"))
        for path in scan_files:
            if path.is_file() and path.suffix in BANNED_SUFFIXES:
                scanned += 1
                # Placeholder comments state the policy ("No popunders/
                # redirects"); strip HTML comments before scanning.
                text = re.sub(r"<!--.*?-->",
                              "",
                              path.read_text(encoding="utf-8",
                                             errors="replace"),
                              flags=re.DOTALL)
                audit.record(
                    "No popunder/redirect patterns",
                    not BANNED.search(text),
                    f"{path.relative_to(out)}: banned ad pattern found")
                audit.record(
                    "No AI-authorship credit (Ahyan / Ahyan Creations LTD)",
                    not AUTHORSHIP_BANNED.search(text),
                    f"{path.relative_to(out)}: AI-authorship credit found")
                audit.record(
                    "At most one Adsterra atOptions banner per page",
                    text.count("atOptions") <= 1,
                    f"{path.relative_to(out)}: multiple atOptions "
                    f"banners would collide on the page global")
    readme = ROOT / "README.md"
    if readme.exists():
        audit.record(
            "No AI-authorship credit (Ahyan / Ahyan Creations LTD)",
            not AUTHORSHIP_BANNED.search(
                readme.read_text(encoding="utf-8", errors="replace")),
            "README.md: AI-authorship credit found")
    if not scanned:
        audit.record("No popunder/redirect patterns", False,
                     "no generated files scanned (site not built?)")

    return len(sitemap_urls), feed_items


def write_report(audit, stats, origin):
    passed = not audit.errors
    lines = [
        "# SEO Audit — Ahyan Creations (ahyancreations.top)",
        "",
        f"- **Date:** {AUDIT_DATE}",
        f"- **Origin:** {origin}",
        f"- **Result:** {'PASS' if passed else 'FAIL'} — "
        f"{stats['errors']} error(s), {stats['warnings']} warning(s)",
        f"- **Posts checked:** {stats['posts']} published",
        f"- **HTML pages in repo root:** {stats['pages']}",
        f"- **Sitemap URLs:** {stats['sitemap_urls']}",
        f"- **Feed items:** {stats['feed_items']}",
        "- **Structure:** every post is a separate committed .html file "
        "in the repo root named from its full title "
        "(`<title-slug>.html`, e.g. "
        "`chatgpt-review-features-and-free-limits-explained.html`), "
        "served by Cloudflare Pages at the extensionless canonical "
        "`https://ahyancreations.top/<title-slug>` (100 tool-guide "
        "reviews + 40 Guides & How-Tos listicle/how-to guides, "
        "HowTo schema on the How-to guides); categories are "
        "`category/<category>.html` files at `/category/<category>`; "
        "home is `index.html` at `/`; company pages `about-us.html`, "
        "`contact-us.html` (Gmail compose form to "
        "support@ahyancreations.top), `privacy-policy.html` and "
        "`terms-of-service.html` are linked from every footer and in "
        "the sitemap (156 URLs, including the /visitors statistics "
        "page). All content is credited to Ahyan / "
        "Ahyan Creations LTD (byline, Article Person author, footer "
        "copyright).",
        "",
        "## Check summary",
        "",
        "| Check | Passed | Total | Result |",
        "| --- | ---: | ---: | --- |",
    ]
    for name, check in audit.checks.items():
        ok = check["passed"] == check["total"]
        lines.append(f"| {name} | {check['passed']} | {check['total']} | "
                     f"{'PASS' if ok else 'FAIL'} |")
    lines += ["", "## Failures", ""]
    failed = audit.failed_checks()
    if not failed:
        lines.append("None. Every check passed.")
    else:
        for name, check in failed.items():
            lines.append(f"### {name} "
                         f"({check['passed']}/{check['total']} passed)")
            lines.append("")
            lines += [f"- {failure}" for failure in check["failures"]]
            lines.append("")
    lines += ["## Warnings", ""]
    lines += [f"- {w}" for w in audit.warnings] or ["None."]
    lines += [
        "",
        "## Honest note on rankings",
        "",
        "No one can guarantee a #1 ranking on Google or any other search "
        "engine. What is implemented here is the legitimate on-page and "
        "technical SEO within the site owner's control: unique titles and "
        "meta descriptions, self-referencing canonicals, OpenGraph/Twitter "
        "cards, Article/BreadcrumbList/FAQPage structured data with the "
        "FAQ visible on the page, internal linking, a sitemap with "
        "lastmod dates, robots.txt, an RSS feed, fast static pages and "
        "clean URLs. Actual ranking also depends on factors outside this "
        "codebase: the strength of competing pages, backlinks from other "
        "sites, whether Search Console has indexed the pages, how fresh "
        "and accurate the content stays (especially free-limit facts), "
        "and user signals such as click-through rate and engagement. "
        "Treat a passing audit as \"the technical foundation is correct\", "
        "not as a promise of position.",
        "",
        "## Post-deploy checklist",
        "",
        "- [ ] Verify the domain in Google Search Console (and Bing "
        "Webmaster Tools) and submit `https://ahyancreations.top/"
        "sitemap.xml`.",
        "- [ ] Run PageSpeed Insights on the home page and a few post "
        "pages; fix any Core Web Vitals regressions.",
        "- [ ] Earn backlinks: share guides where they genuinely help "
        "(communities, directories, guest posts) — no link schemes.",
        "- [ ] Update/refresh free-limit facts periodically; tool pricing "
        "and free tiers change often, and stale facts hurt trust and "
        "rankings.",
        "- [ ] Monitor impressions, CTR and queries in Search Console; "
        "rewrite titles/meta descriptions that get impressions but few "
        "clicks.",
        "- [x] A-ADS + Adsterra display/native banners enabled with "
        "reserved slot space; keep watching ad placement for layout "
        "shift (CLS) and never add popunder/social-bar/direct-link "
        "formats.",
        "- [ ] Cloudflare Pages settings: no build command needed "
        "(generated .html files are committed in the repo root), "
        "build output directory `/` (repo root). Pages redirects "
        "`/page.html` to the extensionless `/page` by default "
        "(official Serving Pages behaviour), which is exactly why "
        "canonicals, sitemap, feed and internal links here are "
        "extensionless while the files on disk keep their .html "
        "names. After deploy, spot-check that a title URL returns "
        "200 and its .html form 301s to it, and that an old short "
        "slug (e.g. `/chatgpt`) 301s to the title URL.",
        "- [ ] Check the canonical/domain redirect: www vs apex must "
        "resolve to one host (`https://ahyancreations.top`) with a "
        "permanent redirect, matching the canonical tags.",
        "- [ ] `feed.xml` and `posts.json` are informational only — "
        "submit them nowhere; the sitemap is the one file search engines "
        "need.",
        "",
    ]
    (ROOT / "SEO-AUDIT.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    out = (ROOT / args.out).resolve()
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    origin = config["origin"].rstrip("/")
    base_path = config.get("base_path", "/")
    if not base_path.startswith("/"):
        base_path = "/" + base_path
    if not base_path.endswith("/"):
        base_path += "/"

    posts = load_posts()
    published = [p for p in posts if p.get("status") == "published"]
    categories = sorted({p["category"] for p in published})
    content_file_count = len(list((ROOT / "content" / "posts").glob("*.json")))

    audit = Audit()
    html_files = (sorted(out.glob("*.html")) +
                  sorted((out / "category").glob("*.html"))
                  if out.exists() and (out / "category").is_dir()
                  else sorted(out.glob("*.html")) if out.exists() else [])
    indexable_pages = {}

    home_file = out / "index.html"
    if home_file.exists():
        indexable_pages["home"] = parse_page(home_file)
    for category in categories:
        cat_file = out / "category" / f"{category_slug(category)}.html"
        if cat_file.exists():
            indexable_pages[f"category/{category_slug(category)}"] = \
                parse_page(cat_file)

    for company in COMPANY_PAGES:
        company_file = out / f"{company['slug']}.html"
        if company_file.exists():
            indexable_pages[company["slug"]] = parse_page(company_file)
    visitors_file = out / f"{VISITORS_SLUG}.html"
    if visitors_file.exists():
        indexable_pages[VISITORS_SLUG] = parse_page(visitors_file)

    by_slug = {p["slug"]: p for p in posts}
    for post in published:
        page_file = out / post_file(post)
        page = parse_page(page_file) if page_file.exists() else None
        if page is not None:
            indexable_pages[title_slug(post)] = page
        audit_post(audit, post, page, page_file, out, base_path,
                   f"{origin}{base_path}{title_slug(post)}",
                   by_slug=by_slug)

    sitemap_urls, feed_items = audit_site(
        audit, out, base_path, origin, published, categories,
        indexable_pages, content_file_count)

    stats = {"posts": len(published), "pages": len(html_files),
             "sitemap_urls": sitemap_urls, "feed_items": feed_items,
             "errors": len(audit.errors), "warnings": len(audit.warnings)}
    write_report(audit, stats, origin)

    print(f"SEO audit {AUDIT_DATE} — {origin}{base_path} "
          f"(site root: {out})")
    for name, check in audit.checks.items():
        status = "PASS" if check["passed"] == check["total"] else "FAIL"
        print(f"  [{status}] {name}: {check['passed']}/{check['total']}")
        for failure in check["failures"][:5]:
            print(f"         - {failure}")
        if len(check["failures"]) > 5:
            print(f"         - ... and {len(check['failures']) - 5} more "
                  f"(see SEO-AUDIT.md)")
    for warning in audit.warnings:
        print(f"WARN  {warning}")
    print(f"Posts checked: {stats['posts']} | HTML pages: {stats['pages']} "
          f"| sitemap URLs: {stats['sitemap_urls']} | feed items: "
          f"{stats['feed_items']} | errors: {stats['errors']} | "
          f"warnings: {stats['warnings']}")
    print(f"{'PASS' if not audit.errors else 'FAIL'} — report written to "
          f"{ROOT / 'SEO-AUDIT.md'}")
    return 1 if audit.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
