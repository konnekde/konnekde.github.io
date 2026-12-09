import tempfile
import unittest
from pathlib import Path

import render_project as rp

GITHUB_HTML = (
    '<h1><a id="user-content-fast-crap" class="anchor" href="#fast-crap"><svg></svg></a>fast-crap</h1>\n'
    '<p>Intro <a href="#why">Why</a></p>\n'
    '<h2><a id="user-content-why" class="anchor" href="#why"><svg></svg></a>Why</h2>\n'
    '<p><a href="docs/guide.md">guide</a> <a href="../../releases/latest">latest</a> '
    '<a href="https://example.com/x">abs</a> <a href="mailto:a@b.de">mail</a> '
    '<a href="#nowhere">dangling</a></p>\n'
    '<p><a target="_blank" rel="noopener noreferrer" href="docs/images/how.png">'
    '<img src="docs/images/how.png" alt="how"></a></p>\n'
    '<pre><code>&lt;a href="docs/not-a-link.md"&gt;</code></pre>\n'
)


class DropTitle(unittest.TestCase):
    def test_removes_the_first_h1_only(self):
        html = rp.drop_title(GITHUB_HTML)
        self.assertNotIn("<h1", html)
        self.assertIn("<h2>", html)

    def test_keeps_html_without_h1(self):
        self.assertEqual("<p>x</p>", rp.drop_title("<p>x</p>"))


class AddHeadingIds(unittest.TestCase):
    def test_headings_get_a_github_style_prefixed_id(self):
        out = rp.add_heading_ids('<h2 dir="auto">Why <code>fast</code>-crap?</h2><h3>Report_only: 1 &amp; 2</h3>')
        self.assertIn('<h2 dir="auto" id="user-content-why-fast-crap">', out)
        self.assertIn('<h3 id="user-content-report_only-1--2">', out)

    def test_repeated_headings_get_a_numbered_suffix(self):
        out = rp.add_heading_ids("<h2>Same</h2><h2>Same</h2>")
        self.assertEqual('<h2 id="user-content-same">Same</h2><h2 id="user-content-same-1">Same</h2>', out)


class FixAnchors(unittest.TestCase):
    def test_in_page_links_point_at_the_prefixed_heading_id(self):
        html = rp.fix_anchors(GITHUB_HTML)
        self.assertIn('<a href="#user-content-why">Why</a>', html)

    def test_link_without_a_target_is_left_alone(self):
        self.assertIn('href="#nowhere"', rp.fix_anchors(GITHUB_HTML))


class RewriteLinks(unittest.TestCase):
    def setUp(self):
        self.html, self.images = rp.rewrite_links(GITHUB_HTML, "konnekde/fast-crap")

    def test_relative_image_is_local_and_queued_for_download(self):
        self.assertIn('<img src="how.png"', self.html)
        self.assertEqual(
            {"how.png": "https://raw.githubusercontent.com/konnekde/fast-crap/main/docs/images/how.png"},
            self.images)

    def test_link_around_an_image_points_at_the_local_copy(self):
        self.assertIn('href="how.png"><img', self.html)

    def test_relative_link_goes_to_github_blob(self):
        self.assertIn('href="https://github.com/konnekde/fast-crap/blob/main/docs/guide.md"', self.html)

    def test_parent_relative_link_resolves_like_on_github(self):
        self.assertIn('href="https://github.com/konnekde/fast-crap/releases/latest"', self.html)

    def test_absolute_mailto_and_anchor_links_stay(self):
        self.assertIn('href="https://example.com/x"', self.html)
        self.assertIn('href="mailto:a@b.de"', self.html)
        self.assertIn('href="#why"', self.html)

    def test_text_inside_code_is_not_a_link(self):
        self.assertIn('&lt;a href="docs/not-a-link.md"&gt;', self.html)


class FillTemplate(unittest.TestCase):
    def test_escapes_by_default_json_and_raw_on_request(self):
        out = rp.fill_template(
            '<m content="{{d}}"> {{d|json}} {{c|raw}}',
            {"d": 'a "b" <c>', "c": "<p>{{d}}</p>"})
        self.assertEqual(
            '<m content="a &quot;b&quot; &lt;c&gt;"> "a \\"b\\" \\u003cc>" <p>{{d}}</p>', out)


SITEMAP = (
    '<urlset>\n'
    '  <url>\n    <loc>https://konnek.tech/</loc>\n    <lastmod>2026-11-14</lastmod>\n  </url>\n'
    '  <url>\n    <loc>https://konnek.tech/fast-crap/</loc>\n    <lastmod>2026-12-01</lastmod>\n  </url>\n'
    '</urlset>\n')


class UpdateSitemap(unittest.TestCase):
    def test_sets_lastmod_of_the_project_page_only(self):
        out = rp.update_sitemap(SITEMAP, "fast-crap", "2026-12-09")
        self.assertIn("<loc>https://konnek.tech/fast-crap/</loc>\n    <lastmod>2026-12-09</lastmod>", out)
        self.assertIn("<loc>https://konnek.tech/</loc>\n    <lastmod>2026-11-14</lastmod>", out)

    def test_adds_the_entry_when_missing(self):
        out = rp.update_sitemap(SITEMAP.replace("fast-crap", "other"), "fast-crap", "2026-12-09")
        self.assertIn("<loc>https://konnek.tech/fast-crap/</loc>\n    <lastmod>2026-12-09</lastmod>", out)
        self.assertTrue(out.endswith("</url>\n</urlset>\n"))


class WriteIfChanged(unittest.TestCase):
    def test_reports_change_only_when_bytes_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "f.txt"
            self.assertTrue(rp.write_if_changed(path, b"a"))
            self.assertFalse(rp.write_if_changed(path, b"a"))
            self.assertTrue(rp.write_if_changed(path, b"b"))


class Main(unittest.TestCase):
    ARGS = ["demo", "o/demo", "--tagline", "Tag", "--subtitle", "Sub", "--description", "Desc",
            "--keywords", "alpha, beta"]

    def run_main(self, root):
        calls = {"fetch": lambda url, *a, **k: b"# demo\n" if url.endswith("README.md") else b"IMG",
                 "render_markdown": lambda text, repo: '<h1>demo</h1>\n<h2>Why</h2><p><a href="#why">w</a>'
                                                       '<img src="docs/a.png" alt="a"></p>'}
        saved = (rp.ROOT, rp.fetch, rp.render_markdown)
        rp.ROOT, rp.fetch, rp.render_markdown = root, calls["fetch"], calls["render_markdown"]
        try:
            rp.main(self.ARGS)
        finally:
            rp.ROOT, rp.fetch, rp.render_markdown = saved

    def test_writes_page_image_and_sitemap_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "templates").mkdir()
            (root / "templates" / "project.html").write_text(
                '<meta content="{{keywords}}"><title>{{name}} {{tagline}}</title>{{content|raw}}', encoding="utf-8")
            (root / "sitemap.xml").write_text("<urlset>\n</urlset>\n", encoding="utf-8")

            self.run_main(root)
            page = (root / "demo" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<meta content="alpha, beta"><title>demo Tag</title>', page)
            self.assertIn('<a href="#user-content-why">', page)
            self.assertEqual(b"IMG", (root / "demo" / "a.png").read_bytes())
            self.assertIn("<loc>https://konnek.tech/demo/</loc>", (root / "sitemap.xml").read_text())

            (root / "sitemap.xml").write_text("untouched", encoding="utf-8")
            self.run_main(root)
            self.assertEqual("untouched", (root / "sitemap.xml").read_text())


if __name__ == "__main__":
    unittest.main()
