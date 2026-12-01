#!/usr/bin/env python3
"""Checks the built site in public/ for problems the Hugo build lets through.

Run after `hugo build --gc --minify`. Prints every problem found and exits 1
if there are any. Uses only the Python standard library.

1. Every objective and list path in front matter points at an existing page.
   A typo there does not fail the build: the link just silently disappears.
2. Every content page was actually built. Hugo silently skips pages that are
   future-dated, drafts or expired.
3. Every internal link and asset in the built HTML resolves to a file in
   public/, and every #fragment on an internal link exists on the target page.
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
PUBLIC = ROOT / "public"
SITE = "https://smalakys.com/"

problems = []

if not PUBLIC.is_dir():
    print("public/ not found: run `hugo build --gc --minify` first.")
    sys.exit(1)


def problem(msg):
    problems.append(msg)


def rel(path):
    return path.relative_to(ROOT).as_posix()


# 1. Front-matter paths --------------------------------------------------------

FRONT_PATH = re.compile(r'"(/docs/(?:objectives|lists)/[^"]+/)"')
NOT_RENDERED = re.compile(r"^\s*(render:\s*(never|false)|headless:\s*true)\s*$", re.M)


def front_matter(md):
    text = md.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    return parts[1] if text.startswith("---") and len(parts) == 3 else ""


for md in sorted((CONTENT / "docs").rglob("*.md")):
    for path in FRONT_PATH.findall(front_matter(md)):
        target = CONTENT / (path.strip("/") + ".md")
        index = CONTENT / path.strip("/") / "_index.md"
        if not target.is_file() and not index.is_file():
            problem(f"{rel(md)}: front matter points at missing page {path}")


# 2. Every content page was built -----------------------------------------------

for md in sorted(CONTENT.rglob("*.md")):
    path = md.relative_to(CONTENT).with_suffix("")
    if NOT_RENDERED.search(front_matter(md)):
        continue  # deliberately not rendered
    if path.name in ("_index", "index"):
        path = path.parent
    out = PUBLIC / path.as_posix().lower() / "index.html"
    if not out.is_file():
        problem(
            f"{rel(md)}: not built (no {rel(out)}). "
            "Is it future-dated, a draft or expired?"
        )


# 3. Internal links in the built HTML -------------------------------------------


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value is None:
                continue
            if name in ("id", "name"):
                self.ids.add(value)
            elif name in ("href", "src"):
                self.links.append(value)
            elif name == "srcset":
                self.links.extend(p.split()[0] for p in value.split(",") if p.strip())


def resolve(url_path):
    """Map a site path such as /docs/x/ to a file in public/, or None."""
    p = PUBLIC / unquote(url_path).lstrip("/")
    if p.is_file():
        return p
    if (p / "index.html").is_file():
        return p / "index.html"
    return None


pages = {}


def parse(html_file):
    if html_file not in pages:
        c = Collector()
        c.feed(html_file.read_text(encoding="utf-8", errors="replace"))
        pages[html_file] = c
    return pages[html_file]


for html in sorted(PUBLIC.rglob("*.html")):
    page_url = SITE + html.relative_to(PUBLIC).as_posix()
    for link in parse(html).links:
        absolute = urljoin(page_url, link.strip())
        if not absolute.startswith(SITE):
            continue  # external, mailto:, data:, javascript: and so on
        parts = urlsplit(absolute)
        target = resolve(parts.path)
        if target is None:
            problem(f"{rel(html)}: broken link {link}")
        elif parts.fragment and target.suffix == ".html":
            if unquote(parts.fragment) not in parse(target).ids:
                problem(f"{rel(html)}: missing anchor {link}")


for p in problems:
    print(p)
print(f"{len(problems)} problem(s) found." if problems else "Site checks passed.")
sys.exit(1 if problems else 0)
