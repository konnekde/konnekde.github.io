#!/usr/bin/env python3
"""Render a project's GitHub README into <name>/index.html (stdlib only).

usage: render_project.py NAME OWNER/REPO --tagline T --subtitle S --description D --keywords K
           --category C --subcategory C --platform P --requirements R --language L --runtime R
           --get-started ID --closing-heading H [--registry NAME URL]

The README comes from the repo's main branch and is rendered by GitHub's Markdown API, so it looks
like on github.com. Files are written only when their bytes changed; the page's <lastmod> in
sitemap.xml (shown on the page as "Updated") is set only when the README body, its images, the latest
release or projects/<name>.intro.html changed (a digest of them is kept in a comment in the page), not when
just the template did. The latest release comes from one unauthenticated GitHub API call; when it fails the
version of the current page stays, or is left out. An intro file is inserted above the README.
"""
import argparse
import base64
import datetime
import hashlib
import html
import json
import os
import re
import struct
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

from footer_version import footer_html, site_commit

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://konnek.tech"
RELEASE_TAG = re.compile(r"v?\d+(?:\.\d+){1,3}(?:[-+][0-9A-Za-z.-]+)?")
USER_AGENT = "konnekde-render-project"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
SAFE_NAME = re.compile(r"[A-Za-z0-9._-]+")
ENCODED_PATH_CHARS = re.compile(r"%(?:2e|2f|5c)", re.I)  # an encoded . / \ could climb out of the repo server-side


def fetch(url, data=None, headers=None):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def render_markdown(text, repo):
    headers = {"Accept": "application/vnd.github+json", "Content-Type": "application/json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    body = json.dumps({"text": text, "mode": "markdown", "context": repo}).encode()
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


def mirror_name(remote, raw_base, taken):
    """Local file name for an image below this repo's raw base, or None when it must not be mirrored."""
    name = urlparse(remote).path.rsplit("/", 1)[-1]
    extension = os.path.splitext(name)[1].lower()
    if not remote.startswith(raw_base) or extension not in IMAGE_EXTENSIONS or ENCODED_PATH_CHARS.search(remote):
        return None
    if SAFE_NAME.fullmatch(name) and name not in taken:
        return name
    return hashlib.sha256(remote.encode()).hexdigest()[:12] + extension


def unwrap_image_links(page):
    """GitHub wraps an image in a link to the image itself; that link goes, so no image file (an SVG above all)
    is ever opened as a page of its own. A link to anywhere else stays."""
    def unwrap(match):
        src = re.search(r'\ssrc="([^"]*)"', match.group(2))
        return match.group(2) if src and src.group(1) == match.group(1) else match.group(0)
    return re.sub(r'<a\b[^>]*?\shref="([^"]*)"[^>]*>\s*(<img\b[^>]*>)\s*</a>', unwrap, page)


def replace_images_with_alt_text(page, is_dropped):
    """Every <img> whose src satisfies is_dropped becomes its alt text."""
    def drop(match):
        tag = match.group(0)
        src = re.search(r'\ssrc="([^"]*)"', tag)
        if src and is_dropped(src.group(1)):
            alt = re.search(r'\salt="([^"]*)"', tag)
            return alt.group(1) if alt else ""
        return tag
    return re.sub(r"<img\b[^>]*>", drop, page)


def rewrite_links(page, repo):
    """Relative images become local files; other relative links point at the repo on github.com.

    Only png/jpg/jpeg/gif/webp/svg images below the repo's raw base are mirrored (an SVG must also pass
    svg_is_safe once downloaded); any other relative image (a path escaping the repo, ...) is replaced by its
    alt text, so nothing foreign is fetched or linked. No link points at a mirrored SVG.
    """
    raw_base = f"https://raw.githubusercontent.com/{repo}/main/"
    blob_base = f"https://github.com/{repo}/blob/main/"
    page = unwrap_image_links(page)
    local_for = {}
    for src in re.findall(r'<img\b[^>]*?\ssrc="([^"]*)"', page):
        remote = urljoin(raw_base, html.unescape(src))
        if is_relative(src) and remote not in local_for:
            local_for[remote] = mirror_name(remote, raw_base, set(local_for.values()))

    def unmirrored(src):
        return is_relative(src) and local_for[urljoin(raw_base, html.unescape(src))] is None

    def rewrite(match):
        head, attr, url = match.groups()
        if not is_relative(url):
            return match.group(0)
        local = local_for.get(urljoin(raw_base, html.unescape(url)))
        if attr == "href" and local and local.endswith(".svg"):
            local = None
        target = local or urljoin(blob_base, html.unescape(url))
        return f'{head}{attr}="{html.escape(target, quote=True)}"'

    rewritten = re.sub(r'(<(?:a|img)\b[^>]*?\s)(href|src)="([^"]*)"', rewrite, replace_images_with_alt_text(page, unmirrored))
    return rewritten, {local: remote for remote, local in local_for.items() if local}


SVG_FORBIDDEN = re.compile(
    r"<script|[\s/\"']on\w+\s*=|<foreignObject|javascript:|href\s*=\s*[\"']\s*(?:https?:|//)|<!ENTITY", re.I)


def svg_is_safe(data):
    """No script, event handler, foreignObject, javascript: URL, external href or entity declaration (after
    decoding character references, so &#106;avascript: does not slip through)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not (SVG_FORBIDDEN.search(text) or SVG_FORBIDDEN.search(html.unescape(text)))


def drop_unsafe_svgs(page, files):
    """A mirrored SVG that fails svg_is_safe becomes its alt text and is not written."""
    unsafe = {name for name, data in files.items() if name.endswith(".svg") and not svg_is_safe(data)}
    return replace_images_with_alt_text(page, lambda src: html.unescape(src) in unsafe), \
        {name: data for name, data in files.items() if name not in unsafe}


def is_external(url):
    return bool(urlparse(url).netloc)


def drop_external_images(page):
    """The page's policy blocks images from other hosts: a paragraph of nothing but badges goes, any other
    external image becomes its alt text."""
    def drop_badges(match):
        sources = re.findall(r'<img\b[^>]*?\ssrc="([^"]*)"', match.group(0))
        only_images = not re.sub(r"</?(?:p|a|img)\b[^>]*>", "", match.group(0)).strip()
        return "" if sources and only_images and all(map(is_external, sources)) else match.group(0)
    return replace_images_with_alt_text(re.sub(r"<p\b[^>]*>.*?</p>\s*", drop_badges, page, flags=re.S), is_external)


def draw_diagrams(page, folder, repo):
    """GitHub's API returns a Mermaid diagram as source code. The site shows the SVG drawn from it by hand,
    <folder>/<first 12 digits of the source's SHA-256>.svg, with the SVG's <title> as alt text: (page, files).
    A changed or new diagram has no drawing yet; it becomes a link to GitHub until somebody draws it."""
    files = {}

    def draw(match):
        source = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
        drawing = folder / (hashlib.sha256(source.encode()).hexdigest()[:12] + ".svg")
        if not drawing.exists():
            print(f"warning: no drawing for a diagram of {repo}, expected {drawing}", file=sys.stderr)
            return f'<p><a href="https://github.com/{html.escape(repo, quote=True)}#readme">See the diagram on GitHub</a></p>'
        data = drawing.read_bytes()
        title = re.search(r"<title\b[^>]*>([^<]*)</title>", data.decode("utf-8"))
        name = f"diagram-{drawing.name}"
        files[name] = data
        return f'<p><img src="{name}" alt="{html.escape(html.unescape(title.group(1)), quote=True) if title else ""}"></p>'

    pattern = r'<div class="highlight highlight-source-mermaid"><pre\b[^>]*>(.*?)</pre></div>'
    return re.sub(pattern, draw, page, flags=re.S), files


def tidy_markup(page):
    """Scrollable <pre> and tables (plus GitHub's wrapper element, absent from the Markdown API output) get
    tabindex for keyboard scrolling in Safari; image links stay in the same tab."""
    page = re.sub(r"<(pre|table|markdown-accessiblity-table)\b", r'<\1 tabindex="0"', page)
    return re.sub(r'(<a\b[^>]*?)\s+target="_blank"([^>]*>\s*<img\b)', r"\1\2", page)


def wrap_toc(page):
    """The first list made only of in-page links is the README's table of contents: give it a labelled <nav>."""
    for start in re.finditer(r"<ul\b[^>]*>", page):
        depth = 0
        for tag in re.finditer(r"</?ul\b[^>]*>", page[start.start():]):
            depth += -1 if tag.group().startswith("</") else 1
            if depth == 0:
                break
        end = start.start() + tag.end()
        links = re.findall(r'<a\b[^>]*?\shref="([^"]*)"', page[start.start():end])
        if links and all(link.startswith("#") for link in links):
            toc = f'<nav class="toc" aria-label="Contents"><span class="section-label">Contents</span>{page[start.start():end]}</nav>'
            return page[:start.start()] + toc + page[end:]
    return page


def svg_size(data):
    """(width, height) from the root element's width/height (plain numbers or px), else from its viewBox."""
    root = re.search(rb"<svg\b[^>]*>", data)
    if not root:
        return None
    tag = root.group(0).decode("utf-8", "replace")
    sizes = [re.search(rf'\s{name}="(\d+(?:\.\d+)?)(?:px)?"', tag) for name in ("width", "height")]
    if all(sizes):
        return tuple(round(float(size.group(1))) for size in sizes)
    box = re.search(r'\sviewBox="[\d.\-]+[\s,]+[\d.\-]+[\s,]+(\d+(?:\.\d+)?)[\s,]+(\d+(?:\.\d+)?)"', tag)
    return (round(float(box.group(1))), round(float(box.group(2)))) if box else None


def image_size(data):
    """(width, height) from a PNG or GIF header or an SVG's root element; None for anything else (JPEG/WEBP are not parsed)."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", data[6:10])
    return svg_size(data)


def add_image_attributes(page, sizes):
    """Every <img> loads lazily; those with a known size also carry width and height (no layout shift)."""
    def add(match):
        tag = match.group(0)
        src = re.search(r'\ssrc="([^"]*)"', tag)
        size = sizes.get(html.unescape(src.group(1))) if src else None
        dims = f'width="{size[0]}" height="{size[1]}" ' if size and not re.search(r"\s(?:width|height)=", tag) else ""
        return f'<img {dims}loading="lazy" decoding="async"' + tag[4:]
    return re.sub(r"<img\b[^>]*>", add, page)


def content_digest(body, files):
    """Digest of what the README contributes: the rendered body plus the mirrored image bytes."""
    digest = hashlib.sha256(body.encode())
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + files[name])
    return digest.hexdigest()


def previous_digest(path):
    match = re.search(r"<!-- content-digest: ([0-9a-f]{64}) -->", path.read_text(encoding="utf-8")) if path.exists() else None
    return match.group(1) if match else None


def select_blocks(template, names):
    """Lines between {{#name}} and {{/name}} (each on a line of its own, not nested) stay only when `names` has the name."""
    return re.sub(r"[ \t]*\{\{#(\w+)\}\}\n(.*?)[ \t]*\{\{/\1\}\}\n",
                  lambda m: m.group(2) if m.group(1) in names else "", template, flags=re.S)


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


def latest_release(repo, previous):
    """Tag of the repo's latest GitHub release (one unauthenticated API call); `previous` when that fails."""
    try:
        tag = json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest",
                               headers={"Accept": "application/vnd.github+json"}))["tag_name"]
    except (OSError, ValueError, KeyError, TypeError):
        return previous
    return tag if isinstance(tag, str) and RELEASE_TAG.fullmatch(tag) else previous


def previous_release(path):
    match = re.search(r"<!-- release: (\S*) -->", path.read_text(encoding="utf-8")) if path.exists() else None
    return match.group(1) or None if match else None


def registry_fragments(registry):
    """Template values for the optional package registry (name, url): the JSON-LD sameAs entry and the fact-box suffix."""
    if not registry:
        return {"registry_same_as": "", "registry_fact": ""}
    name, url = registry
    return {"registry_same_as": f',\n          {json.dumps(url)}',
            "registry_fact": f' (<a href="{html.escape(url, quote=True)}">{html.escape(name)}</a>)'}


def release_fragments(repo, tag, registry_fact):
    """Template values that depend on the release: its comment, the fact-box item and the JSON-LD version and download."""
    if not tag:
        return {"release": "", "release_fact": "", "software_version": ""}
    link = f"https://github.com/{html.escape(repo, quote=True)}/releases/tag/{html.escape(tag, quote=True)}"
    return {
        "release": tag,
        "release_fact": f'<li><span class="facts-label">Latest release</span> <a href="{link}">{html.escape(tag)}</a>'
                        f'{registry_fact}</li>',
        "software_version": f'"softwareVersion": {json.dumps(tag.removeprefix("v"))},\n        '
                            f'"downloadUrl": {json.dumps(f"https://github.com/{repo}/releases/latest")},\n        ',
    }


def script_hash(script):
    return "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"


def read_intro(name):
    """projects/<name>.intro.html, the project's own introduction above its README; empty when there is none."""
    path = ROOT / "projects" / f"{name}.intro.html"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def sitemap_lastmod(xml, name):
    match = re.search(rf"<loc>{re.escape(f'{SITE}/{name}/')}</loc>\s*<lastmod>([^<]*)</lastmod>", xml)
    return match.group(1) if match else None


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


def page_parser(description):
    """The arguments that every kind of page needs."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("name", help="folder and URL path of the page, e.g. fast-crap")
    parser.add_argument("repo", help="GitHub repository, e.g. konnekde/fast-crap")
    parser.add_argument("--tagline", required=True, help="after the name in the page title")
    parser.add_argument("--subtitle", required=True, help="line under the page heading")
    parser.add_argument("--description", required=True, help="meta and structured-data description")
    parser.add_argument("--keywords", required=True, help="comma-separated meta and structured-data keywords")
    parser.add_argument("--get-started", required=True, help="id of the element the first button jumps to")
    parser.add_argument("--closing-heading", required=True, help="heading of the closing band; {name} is the project name")
    return parser


def publish(args, kind, content, files, intro="", registry=None, script="", **values):
    """Fill templates/project.html and write <name>/index.html, its files and the sitemap entry.

    `kind` names the template blocks to keep: "tool" (a README) or "guide" (an embedded page). `script` is an inline
    script within `content`; the page's policy allows it by its hash.
    """
    page_path = ROOT / args.name / "index.html"
    sitemap = ROOT / "sitemap.xml"
    release = latest_release(args.repo, previous_release(page_path))
    digest = content_digest("\0".join((intro, release or "", content)), files)

    content_changed = digest != previous_digest(page_path)
    today = datetime.date.today().isoformat()
    lastmod = today if content_changed else sitemap_lastmod(sitemap.read_text(encoding="utf-8"), args.name) or today
    commit = site_commit(ROOT)
    template = (ROOT / "templates" / "project.html").read_text(encoding="utf-8")
    registry = registry_fragments(registry)
    if script:
        template = template.replace("script-src ", f"script-src {script_hash(script)} ", 1)
    page = fill_template(select_blocks(template, {kind, "release" if release else "no_release"}), {
        "name": args.name, "repo": args.repo, "tagline": args.tagline,
        "subtitle": args.subtitle, "description": args.description, "keywords": args.keywords,
        "content": content, "digest": digest, "intro": intro, "lastmod": lastmod,
        "get_started": args.get_started, "closing_heading": args.closing_heading.replace("{name}", args.name),
        "footer_version": footer_html(*commit) if commit else "",
        **values, **registry, **release_fragments(args.repo, release, registry["registry_fact"]),
    })

    changed = write_if_changed(page_path, page.encode())
    for local, data in files.items():
        changed |= write_if_changed(ROOT / args.name / local, data)

    if content_changed:
        sitemap.write_text(update_sitemap(sitemap.read_text(encoding="utf-8"), args.name, today), encoding="utf-8")
    print(f"{args.name}: {'updated' if changed else 'unchanged'}")


def main(argv=None):
    parser = page_parser(__doc__.splitlines()[0])
    parser.add_argument("--category", required=True, help="schema.org applicationCategory, e.g. DeveloperApplication")
    parser.add_argument("--subcategory", required=True, help="schema.org applicationSubCategory")
    parser.add_argument("--platform", required=True, help="schema.org operatingSystem")
    parser.add_argument("--requirements", required=True, help="schema.org softwareRequirements")
    parser.add_argument("--language", required=True, help="programming language of the source")
    parser.add_argument("--runtime", required=True, help="schema.org runtimePlatform")
    parser.add_argument("--registry", nargs=2, metavar=("NAME", "URL"), help="package registry page, linked from the facts and the structured data")
    args = parser.parse_args(argv)

    readme = fetch(f"https://raw.githubusercontent.com/{args.repo}/main/README.md").decode()
    body = drop_external_images(drop_title(render_markdown(readme, args.repo)))
    body, images = rewrite_links(fix_anchors(add_heading_ids(body)), args.repo)
    body, diagrams = draw_diagrams(body, ROOT / "projects" / f"{args.name}.diagrams", args.repo)
    files = {local: fetch(url) for local, url in images.items()} | diagrams
    body, files = drop_unsafe_svgs(body, files)
    body = wrap_toc(tidy_markup(add_image_attributes(body, {local: image_size(data) for local, data in files.items()})))
    publish(args, "tool", body, files, read_intro(args.name), args.registry,
            category=args.category, subcategory=args.subcategory, platform=args.platform,
            requirements=args.requirements, language=args.language, runtime=args.runtime)


if __name__ == "__main__":
    main()
