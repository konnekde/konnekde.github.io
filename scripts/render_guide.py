#!/usr/bin/env python3
"""Embed a page that another repository renders itself into <name>/index.html (stdlib only).

usage: render_guide.py NAME OWNER/REPO PAGE --tagline T --subtitle S --description D --keywords K
           --get-started ID --closing-heading H

PAGE is the finished HTML file, e.g. target/index.html of konnekde/api-guidelines after render/render.py ran there.
Its body goes between the site's own header and footer. Its styles go to <name>/guide.css, nested below .embedded so
they touch nothing else, with the fonts this site hosts. Its links to other hosts' styles and fonts are left out, and
its script runs because the page's policy names its hash. The page is shown in its light colours, like the site.
"""
import re
from pathlib import Path

import render_project as rp

FONT, SITE_FONT = "Inter", "Outfit"
# What style.css of this site sets for p, .logo and pre, and the page to embed does not set itself.
UNDO_SITE = "p{max-width:none}.logo{display:inline;gap:normal}.logo svg{display:inline}pre{margin-block:1em}"
WHOLE_PAGE =re.compile(r"(?<![\w.#-])(?::root|html|body)(?=[\s{,\[.:>])")  # :root, html and body as selectors


def only_match(pattern, page, what):
    matches = re.findall(pattern, page, re.S)
    if len(matches) != 1:
        raise ValueError(f"expected one {what} in the page to embed, found {len(matches)}")
    return matches[0]


def split_page(page):
    """(CSS, body without script, script) of a page with one <style> and one inline <script>."""
    css = only_match(r"<style>(.*?)</style>", page, "<style>")
    body = only_match(r"<body>(.*)</body>", page, "<body>")
    script = only_match(r"<script>(.*?)</script>", body, "<script>")
    body = body.replace(f"<script>{script}</script>", "")
    return css, body.replace("<main>", "<div>").replace("</main>", "</div>").strip(), script


def scope_css(css):
    """Every rule nested below .embedded; rules for the whole page apply to that element itself."""
    parts = re.split(r"(/\*.*?\*/)", css, flags=re.S)  # comments sit at the odd places
    parts[::2] = [re.sub(rf"\b{FONT}\b", SITE_FONT, WHOLE_PAGE.sub("&", part)) for part in parts[::2]]
    return ".embedded {\n" + UNDO_SITE + "\n" + "".join(parts).strip() + "\n}\n"


def check_ids(body, template):
    ids = re.compile(r'\sid="([^"{]+)"')
    both = set(ids.findall(body)) & set(ids.findall(template))
    if both:
        raise ValueError(f"ids used by the site and the page to embed: {', '.join(sorted(both))}")


def main(argv=None):
    parser = rp.page_parser(__doc__.splitlines()[0])
    parser.add_argument("page", type=Path, help="the HTML file to embed")
    args = parser.parse_args(argv)
    css, body, script = split_page(args.page.read_text(encoding="utf-8"))
    check_ids(body, (rp.ROOT / "templates" / "project.html").read_text(encoding="utf-8"))
    rp.publish(args, "guide", f"{body}\n<script>{script}</script>", {"guide.css": scope_css(css).encode()}, script=script)


if __name__ == "__main__":
    main()
