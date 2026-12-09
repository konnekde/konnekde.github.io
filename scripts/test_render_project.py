import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class RenderMarkdown(unittest.TestCase):
    def test_markdown_mode_keeps_source_newlines_soft_like_github_com(self):
        with mock.patch.object(rp, "fetch", return_value=b"<p>a b</p>") as fetch:
            rp.render_markdown("a\nb", "o/r")
        self.assertEqual("markdown", json.loads(fetch.call_args.args[1])["mode"])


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


class RewriteImages(unittest.TestCase):
    RAW = "https://raw.githubusercontent.com/o/r/main/"

    def rewrite(self, page):
        return rp.rewrite_links(page, "o/r")

    def hashed(self, remote, extension):
        return hashlib.sha256(remote.encode()).hexdigest()[:12] + extension

    def test_percent_encoded_quotes_cannot_break_out_of_the_src_attribute(self):
        src = "docs/a%22%20onerror=%22alert(1).png"
        out, images = self.rewrite(f'<img src="{src}" alt="x">')
        local = self.hashed(self.RAW + src, ".png")
        self.assertEqual(f'<img src="{local}" alt="x">', out)
        self.assertEqual({local: self.RAW + src}, images)

    def test_image_with_a_disallowed_extension_is_dropped_and_not_downloaded(self):
        out, images = self.rewrite('<a href="docs/x.svg"><img src="docs/x.svg" alt="logo"></a>')
        self.assertEqual({}, images)
        self.assertNotIn("<img", out)
        self.assertIn("logo", out)

    def test_image_named_index_html_is_dropped(self):
        out, images = self.rewrite('<img src="docs/index.html" alt="x">')
        self.assertEqual({}, images)
        self.assertNotIn("<img", out)

    def test_path_escaping_the_repo_is_neither_downloaded_nor_kept(self):
        for src in ("../../../other/repo/x.png", "docs/%2e%2e/%2e%2e/%2e%2e/other/x.png"):
            out, images = self.rewrite(f'<img src="{src}" alt="x">')
            self.assertEqual({}, images, src)
            self.assertNotIn("<img", out, src)

    def test_duplicate_basename_gets_a_hashed_name_instead_of_overwriting(self):
        out, images = self.rewrite('<img src="a/logo.png"><img src="b/logo.png"><img src="a/logo.png">')
        other = self.hashed(self.RAW + "b/logo.png", ".png")
        self.assertEqual(f'<img src="logo.png"><img src="{other}"><img src="logo.png">', out)
        self.assertEqual({"logo.png": self.RAW + "a/logo.png", other: self.RAW + "b/logo.png"}, images)

    def test_values_written_into_href_are_escaped(self):
        out, _ = self.rewrite("<a href=\"docs/it's.md\">x</a>")
        self.assertIn('href="https://github.com/o/r/blob/main/docs/it&#x27;s.md"', out)


PNG = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 640, 480) + b"\x08\x06\x00\x00\x00"
GIF = b"GIF89a" + struct.pack("<HH", 32, 16) + b"\x00"


class ImageSize(unittest.TestCase):
    def test_reads_png_and_gif_headers(self):
        self.assertEqual((640, 480), rp.image_size(PNG))
        self.assertEqual((32, 16), rp.image_size(GIF))

    def test_other_formats_have_no_size(self):
        self.assertIsNone(rp.image_size(b"\xff\xd8\xff\xe0 jpeg"))
        self.assertIsNone(rp.image_size(b"IMG"))


class AddImageAttributes(unittest.TestCase):
    def test_known_size_adds_dimensions_and_lazy_loading(self):
        out = rp.add_image_attributes('<img src="how.png" alt="a">', {"how.png": (640, 480)})
        self.assertEqual('<img width="640" height="480" loading="lazy" decoding="async" src="how.png" alt="a">', out)

    def test_unknown_size_still_loads_lazily(self):
        out = rp.add_image_attributes('<img src="a.jpg" alt="a">', {"a.jpg": None})
        self.assertEqual('<img loading="lazy" decoding="async" src="a.jpg" alt="a">', out)


    def test_size_given_by_the_readme_is_kept(self):
        out = rp.add_image_attributes('<img src="a.png" width="50">', {"a.png": (640, 480)})
        self.assertEqual('<img loading="lazy" decoding="async" src="a.png" width="50">', out)


class TidyMarkup(unittest.TestCase):
    def test_scrollable_blocks_are_keyboard_focusable(self):
        out = rp.tidy_markup('<div class="highlight"><pre class="notranslate"><code>x</code></pre></div>'
                             '<markdown-accessiblity-table><table></table></markdown-accessiblity-table>')
        self.assertIn('<pre tabindex="0" class="notranslate">', out)
        self.assertIn('<markdown-accessiblity-table tabindex="0">', out)
        self.assertIn('<table tabindex="0">', rp.tidy_markup("<table><tr></tr></table>"))

    def test_link_around_an_image_opens_in_the_same_tab(self):
        out = rp.tidy_markup('<a target="_blank" rel="noopener noreferrer" href="a.png"><img src="a.png"></a>'
                             '<a target="_blank" href="https://x.example">text</a>')
        self.assertIn('<a rel="noopener noreferrer" href="a.png"><img', out)
        self.assertIn('<a target="_blank" href="https://x.example">text</a>', out)


class WrapToc(unittest.TestCase):
    TOC = ('<ul dir="auto">\n<li><a href="#user-content-a">A</a>\n<ul>\n<li><a href="#user-content-b">B</a></li>\n</ul></li>\n'
           '<li><a href="#user-content-c">C</a></li>\n</ul>')

    def test_first_list_made_only_of_in_page_links_gets_a_labelled_nav(self):
        page = '<p>intro</p><ul><li>no links</li></ul><ul><li><a href="https://x.example">x</a></li></ul>' + self.TOC + "<h2>A</h2>"
        out = rp.wrap_toc(page)
        self.assertIn('<nav class="toc" aria-label="Contents"><span class="section-label">Contents</span>' + self.TOC + "</nav><h2>", out)
        self.assertEqual(1, out.count("<nav"))

    def test_page_without_a_table_of_contents_is_unchanged(self):
        page = '<ul><li><a href="https://x.example">x</a> <a href="#a">a</a></li></ul>'
        self.assertEqual(page, rp.wrap_toc(page))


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

    BODY = ('<h1>demo</h1>\n<h2>Why</h2><p><a href="#why">w</a>'
            '<img src="docs/a.png" alt="a"></p>')

    def run_main(self, root, body=BODY):
        calls = {"fetch": lambda url, *a, **k: b"# demo\n" if url.endswith("README.md") else PNG,
                 "render_markdown": lambda text, repo: body}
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
                '<!-- content-digest: {{digest}} --><meta content="{{keywords}}"><title>{{name}} {{tagline}}</title>{{content|raw}}', encoding="utf-8")
            (root / "sitemap.xml").write_text("<urlset>\n</urlset>\n", encoding="utf-8")

            self.run_main(root)
            page = (root / "demo" / "index.html").read_text(encoding="utf-8")
            self.assertIn('--><meta content="alpha, beta"><title>demo Tag</title>', page)
            self.assertIn('<a href="#user-content-why">', page)
            self.assertEqual(PNG, (root / "demo" / "a.png").read_bytes())
            self.assertIn('<img width="640" height="480" loading="lazy" decoding="async" src="a.png"', page)
            self.assertIn("<loc>https://konnek.tech/demo/</loc>", (root / "sitemap.xml").read_text())

            (root / "sitemap.xml").write_text("untouched", encoding="utf-8")
            self.run_main(root)
            self.assertEqual("untouched", (root / "sitemap.xml").read_text())

    def test_sitemap_lastmod_moves_with_the_content_not_with_the_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "templates").mkdir()
            template = root / "templates" / "project.html"
            sitemap = root / "sitemap.xml"
            template.write_text("<!-- content-digest: {{digest}} -->{{content|raw}}", encoding="utf-8")
            sitemap.write_text("<urlset>\n</urlset>\n", encoding="utf-8")
            self.run_main(root)

            old = "<urlset><url><loc>https://konnek.tech/demo/</loc><lastmod>2000-01-01</lastmod></url></urlset>"
            sitemap.write_text(old, encoding="utf-8")
            template.write_text("<!-- content-digest: {{digest}} -->new chrome{{content|raw}}", encoding="utf-8")
            self.run_main(root)
            self.assertIn("new chrome", (root / "demo" / "index.html").read_text(encoding="utf-8"))
            self.assertEqual(old, sitemap.read_text())

            self.run_main(root, self.BODY.replace("Why", "Because"))
            self.assertNotIn("2000-01-01", sitemap.read_text())


if __name__ == "__main__":
    unittest.main()
