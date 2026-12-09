#!/usr/bin/env python3
"""Bake the commit the site was rendered from into the footer of the hand-written pages (stdlib only).

usage: footer_version.py

The commit is the latest one that is not a render commit ("chore: render ..."), so a daily run changes nothing
until someone commits; the page footer then links that commit. render_project.py does the same for the
generated project pages.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ("index.html", "impressum_imprint.html", "404.html")
COMMIT_URL = "https://github.com/konnekde/konnekde.github.io/commit/"
FOOTER = re.compile(r'(<span class="footer-copy">konnek open source)(?: <a class="footer-version"[^>]*>[^<]*</a>)?(</span>)')


def footer_html(sha, date):
    return (f' <a class="footer-version" href="{COMMIT_URL}{sha}" aria-label="Commit {sha[:7]}" '
            f'title="Commit {sha} ({date})">{sha[:7]}</a>')


def stamp_footer(page, sha, date):
    return FOOTER.sub(lambda m: m.group(1) + footer_html(sha, date) + m.group(2), page)


def site_commit(root):
    """(full sha, commit date) of the latest non-render commit, or None when there is none or no repository."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%H %cs", "--invert-grep", "--grep=^chore: render"],
            check=True, capture_output=True, text=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return None
    return tuple(out) if len(out) == 2 else None


def stamp_pages(root, sha, date):
    """Stamp the hand-written pages; returns the names whose bytes changed."""
    changed = []
    for name in PAGES:
        path = Path(root) / name
        old = path.read_text(encoding="utf-8")
        new = stamp_footer(old, sha, date)
        if new != old:
            path.write_text(new, encoding="utf-8")
            changed.append(name)
    return changed


def main():
    commit = site_commit(ROOT)
    if commit:
        print("footer: " + (", ".join(stamp_pages(ROOT, *commit)) or "unchanged"))
    else:
        print("footer: no commit to link, pages left as they are")


if __name__ == "__main__":
    main()
