import subprocess
import tempfile
import unittest
from pathlib import Path

import footer_version as fv

SHA = "0123456789abcdef0123456789abcdef01234567"
LINK = ('<a class="footer-version" href="https://github.com/konnekde/konnekde.github.io/commit/' + SHA +
        '" aria-label="Commit 0123456" title="Commit ' + SHA + ' (2026-12-09)">0123456</a>')
OTHER = LINK.replace("0123456", "abcdef0").replace(SHA, "abcdef0" + SHA[7:])


def page(version=""):
    return f'<footer><span class="footer-copy">konnek open source{version}</span></footer>'


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


class FooterHtml(unittest.TestCase):
    def test_links_the_short_commit_to_github_and_names_it_for_screen_readers(self):
        self.assertEqual(" " + LINK, fv.footer_html(SHA, "2026-12-09"))


class StampFooter(unittest.TestCase):
    def test_adds_the_link_when_the_footer_has_none(self):
        self.assertEqual(page(" " + LINK), fv.stamp_footer(page(), SHA, "2026-12-09"))

    def test_replaces_a_previous_link_and_is_idempotent(self):
        once = fv.stamp_footer(page(" " + OTHER), SHA, "2026-12-09")
        self.assertEqual(page(" " + LINK), once)
        self.assertEqual(once, fv.stamp_footer(once, SHA, "2026-12-09"))

    def test_a_page_without_that_footer_is_left_alone(self):
        self.assertEqual("<p>x</p>", fv.stamp_footer("<p>x</p>", SHA, "2026-12-09"))


class SiteCommit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def commit(self, message):
        git(self.root, "commit", "--allow-empty", "-m", message)
        return subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()

    def test_is_the_latest_commit_that_is_not_a_render_commit(self):
        git(self.root, "init", "-q")
        human = self.commit("feat: change the page")
        self.commit("chore: render fast-crap page")
        self.commit("chore: render pages")
        sha, date = fv.site_commit(self.root)
        self.assertEqual(human, sha)
        self.assertRegex(date, r"\d{4}-\d{2}-\d{2}")

    def test_is_none_without_a_repository_or_without_any_such_commit(self):
        self.assertIsNone(fv.site_commit(self.root))
        git(self.root, "init", "-q")
        self.commit("chore: render pages")
        self.assertIsNone(fv.site_commit(self.root))


class Main(unittest.TestCase):
    def test_stamps_the_hand_written_pages_and_writes_only_what_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in fv.PAGES:
                (root / name).write_text(page(), encoding="utf-8")
            self.assertEqual(list(fv.PAGES), fv.stamp_pages(root, SHA, "2026-12-09"))
            for name in fv.PAGES:
                self.assertEqual(page(" " + LINK), (root / name).read_text(encoding="utf-8"))
            self.assertEqual([], fv.stamp_pages(root, SHA, "2026-12-09"))


if __name__ == "__main__":
    unittest.main()
