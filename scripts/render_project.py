#!/usr/bin/env python3
"""Render a project's GitHub README into <name>/index.html (stdlib only).

usage: render_project.py NAME OWNER/REPO --tagline T --subtitle S --description D --keywords K

The README comes from the repo's main branch and is rendered by GitHub's Markdown API, so it looks
like on github.com. Files are written, and the page's <lastmod> in sitemap.xml is set, only when
the content changed.
"""
import argparse
import datetime
import html
import json
import os
import re
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://konnek.tech"
USER_AGENT = "konnekde-render-project"


def fetch(url, data=None, headers=None):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def render_markdown(text, repo):
    headers = {"Accept": "application/vnd.github+json", "Content-Type": "application/json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    body = json.dumps({"text": text, "mode": "gfm", "context": repo}).encode()
    return fetch("https://api.github.com/markdown", body, headers).decode()


def drop_title(page):
    """The page header already carries the project name, so the README's own <h1> goes."""
    return re.sub(r"<h1\b.*?</h1>\s*", "", page, count=1, flags=re.S)


def add_heading_ids(page):
    """The Markdown API emits headings without ids; give them GitHub's slug, prefixed user-content-."""
    seen = {}

    def add_id(match):
        level, attrs, inner = match.groups()
        text = html.unescape(re.sub(r"<[^>]+>", "", inner)).lower()
        slug = re.sub(r"[^\w\- ]", "", text).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        suffix = f"-{count}" if count else ""
        return f'<h{level}{attrs} id="user-content-{slug}{suffix}">{inner}</h{level}>'

    return re.sub(r"<h([1-6])\b([^>]*)>(.*?)</h\1>", add_id, page, flags=re.S)


def fix_anchors(page):
    """Point in-page #links at the user-content- prefixed heading ids (the prefix keeps clear of the page's own ids)."""
    ids = set(re.findall(r'\bid="user-content-([^"]+)"', page))
    return re.sub(
        r'(<a\b[^>]*?\shref=")#([^"]+)"',
        lambda m: f'{m.group(1)}#user-content-{m.group(2)}"' if m.group(2) in ids else m.group(0),
        page)


def is_relative(url):
    parts = urlparse(url)
    return bool(url) and not (parts.scheme or parts.netloc or url.startswith("#"))


def rewrite_links(page, repo):
    """Relative images become local files; other relative links point at the repo on github.com."""
    raw_base = f"https://raw.githubusercontent.com/{repo}/main/"
    blob_base = f"https://github.com/{repo}/blob/main/"
    local_for = {}
    for src in re.findall(r'<img\b[^>]*?\ssrc="([^"]*)"', page):
        if is_relative(src):
            local_for[urljoin(raw_base, src)] = Path(unquote(urlparse(src).path)).name

    def rewrite(match):
        head, attr, url = match.groups()
        if not is_relative(url):
            return match.group(0)
        remote = urljoin(raw_base, url)
        target = local_for.get(remote) or urljoin(blob_base, url)
        return f'{head}{attr}="{target}"'

    rewritten = re.sub(r'(<(?:a|img)\b[^>]*?\s)(href|src)="([^"]*)"', rewrite, page)
    return rewritten, {local: remote for remote, local in local_for.items()}


def fill_template(template, values):
    """{{key}} is HTML-escaped, {{key|json}} a JSON string, {{key|raw}} inserted as is; one pass."""
    def substitute(match):
        value = values[match.group(1)]
        if match.group(2) == "raw":
            return value
        if match.group(2) == "json":
            return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")
        return html.escape(value)
    return re.sub(r"\{\{(\w+)(?:\|(raw|json))?\}\}", substitute, template)


def update_sitemap(xml, name, today):
    loc = f"{SITE}/{name}/"
    pattern = rf"(<loc>{re.escape(loc)}</loc>\s*<lastmod>)[^<]*(</lastmod>)"
    if re.search(pattern, xml):
        return re.sub(pattern, rf"\g<1>{today}\g<2>", xml)
    entry = f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{today}</lastmod>\n  </url>\n"
    return xml.replace("</urlset>", entry + "</urlset>")


def write_if_changed(path, data):
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="folder and URL path of the page, e.g. fast-crap")
    parser.add_argument("repo", help="GitHub repository, e.g. konnekde/fast-crap")
    parser.add_argument("--tagline", required=True, help="after the name in the page title")
    parser.add_argument("--subtitle", required=True, help="line under the page heading")
    parser.add_argument("--description", required=True, help="meta and structured-data description")
    parser.add_argument("--keywords", required=True, help="comma-separated meta and structured-data keywords")
    args = parser.parse_args(argv)

    readme = fetch(f"https://raw.githubusercontent.com/{args.repo}/main/README.md").decode()
    body, images = rewrite_links(fix_anchors(add_heading_ids(drop_title(render_markdown(readme, args.repo)))), args.repo)
    template = (ROOT / "templates" / "project.html").read_text(encoding="utf-8")
    page = fill_template(template, {
        "name": args.name, "repo": args.repo, "tagline": args.tagline,
        "subtitle": args.subtitle, "description": args.description, "keywords": args.keywords,
        "content": body,
    })

    changed = write_if_changed(ROOT / args.name / "index.html", page.encode())
    for local, url in images.items():
        changed |= write_if_changed(ROOT / args.name / local, fetch(url))

    if changed:
        sitemap = ROOT / "sitemap.xml"
        today = datetime.date.today().isoformat()
        sitemap.write_text(update_sitemap(sitemap.read_text(encoding="utf-8"), args.name, today), encoding="utf-8")
    print(f"{args.name}: {'updated' if changed else 'unchanged'}")


if __name__ == "__main__":
    main()
