#!/usr/bin/env python3
"""Generate content-plan.md and content-plan.csv: 100 AI & Web Tools topics.

Each topic gets a target keyword, a slug, and 3 planned internal-link
targets (the next three topics in its subcategory, wrapping around), so
every finished post can link to exactly 3 related posts as the blueprint
requires. Run: python3 scripts/make_content_plan.py
"""
import csv
import io
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (subcategory, [(tool name, slug override or None), ...])
TOPICS = [
    ("AI Chat & Writing", [
        "ChatGPT", "Claude", "Google Gemini", "Microsoft Copilot",
        "Perplexity AI", "DeepSeek", "Grok", "Poe", "Grammarly", "QuillBot",
        "Jasper AI", "Copy.ai", "Writesonic", "Rytr", "Sudowrite",
    ]),
    ("AI Image Generation", [
        "Midjourney", "Leonardo AI", "Ideogram", "Adobe Firefly",
        "Stable Diffusion", "Recraft", "Freepik AI Image Generator",
        "Canva Magic Media", "Microsoft Designer Image Creator",
        "Playground AI", "Krea AI", "Flux AI",
    ]),
    ("AI Video & Audio", [
        "Runway", "Pika", "Luma Dream Machine", "Kling AI", "Hailuo AI",
        "CapCut", "Descript", "ElevenLabs", "Murf AI", "Suno", "Udio",
        "HeyGen",
    ]),
    ("AI Productivity & Research", [
        "Notion AI", "Google NotebookLM", "Otter.ai", "Fireflies.ai",
        "Gamma", "Beautiful.ai", "Elicit", "Consensus", "Motion",
        "Reclaim.ai", "Capacities", "Napkin AI",
    ]),
    ("SEO & Marketing", [
        "Ahrefs", "Semrush", "Ubersuggest", "Mangools",
        "Google Keyword Planner", "AnswerThePublic", "AlsoAsked",
        "Screaming Frog", "Surfer SEO", "Frase", "Mailchimp", "Buffer",
    ]),
    ("Web Development Tools", [
        "Muse", "Cursor", "Replit", "Windsurf", "v0 by Vercel",
        "Bolt.new", "Lovable", "CodePen", "JSFiddle", "Regex101",
        "PageSpeed Insights", "GTmetrix", "Cloudflare Pages", "Netlify",
        "Vercel",
    ]),
    ("Design & Media", [
        "Canva", "Figma", "Photopea", "Adobe Express", "remove.bg",
        "TinyPNG", "Squoosh", "Unsplash", "Pexels", "Coolors",
        "Google Fonts", "Iconify",
    ]),
    ("File & Utility Tools", [
        "iLovePDF", "Smallpdf", "Sejda", "CloudConvert", "Convertio",
        "PDF24 Tools", "VirusTotal", "WolframAlpha", "Speedtest by Ookla",
        "Have I Been Pwned",
    ]),
]

SLUG_OVERRIDES = {
    "remove.bg": "remove-bg",
    "Otter.ai": "otter-ai",
    "Fireflies.ai": "fireflies-ai",
    "Beautiful.ai": "beautiful-ai",
    "Reclaim.ai": "reclaim-ai",
    "Copy.ai": "copy-ai",
    "Bolt.new": "bolt-new",
    "v0 by Vercel": "v0-by-vercel",
    "Muse": "github-copilot",
}


def slugify(name):
    if name in SLUG_OVERRIDES:
        return SLUG_OVERRIDES[name]
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def rows():
    result = []
    number = 0
    for category, tools in TOPICS:
        slugs = [slugify(t) for t in tools]
        for i, tool in enumerate(tools):
            number += 1
            related = [slugs[(i + step) % len(slugs)] for step in (1, 2, 3)]
            result.append({
                "number": number,
                "category": category,
                "tool": tool,
                "target_keyword": f"{tool.lower()} review: features and free limits",
                "slug": slugs[i],
                "internal_link_1": related[0],
                "internal_link_2": related[1],
                "internal_link_3": related[2],
            })
    return result


def main():
    data = rows()
    assert len(data) == 100, f"expected 100 topics, got {len(data)}"
    assert len({r['slug'] for r in data}) == 100, "duplicate slugs in plan"

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(data[0].keys()))
    writer.writeheader()
    writer.writerows(data)
    (ROOT / "content-plan.csv").write_text(buffer.getvalue(), encoding="utf-8")

    lines = [
        "# Content Plan — 100 AI & Web Tools Posts",
        "",
        "Goal: 100 SEO posts (750–1000 words each) before submitting "
        "sitemap.xml. Every post follows the fixed structure: Intro → Key "
        "Features → How to Use → Free Limits → Pros/Cons → 3 Free "
        "Alternatives table → Official Link (nofollow) → Related Posts "
        "(exactly the 3 internal links listed here).",
        "",
        "Before writing each post, verify the tool still exists, its current "
        "free limits and pricing on the official site — never copy limits "
        "from memory or other blogs. Mark the verification date in the post "
        "data. If a tool has shut down, swap in a replacement topic in the "
        "same subcategory and update this plan.",
        "",
    ]
    current = None
    for row in data:
        if row["category"] != current:
            current = row["category"]
            lines += [f"## {current}", "",
                      "| # | Tool / Topic | Target keyword | Slug | Internal links (3) |",
                      "|---|--------------|----------------|------|--------------------|"]
        links = ", ".join(f"`{row[f'internal_link_{i}']}`" for i in (1, 2, 3))
        lines.append(f"| {row['number']} | {row['tool']} | {row['target_keyword']} "
                     f"| `{row['slug']}` | {links} |")
    lines.append("")
    (ROOT / "content-plan.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote content-plan.md and content-plan.csv ({len(data)} topics)")


if __name__ == "__main__":
    main()
