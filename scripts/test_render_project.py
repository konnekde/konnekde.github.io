import datetime
import hashlib
import io
import json
import os
import re
import struct
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import render_project as rp

REAL_ROOT = Path(__file__).resolve().parent.parent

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

    def test_the_wrapping_link_github_puts_around_an_image_is_dropped(self):
        self.assertIn('<p><img src="how.png" alt="how"></p>', self.html)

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
        out, images = self.rewrite('<a href="docs/x.bmp"><img src="docs/x.bmp" alt="logo"></a>')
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

    def test_svg_below_the_raw_base_is_mirrored_without_any_link_to_it(self):
        out, images = self.rewrite('<a target="_blank" rel="noopener noreferrer" href="docs/x.svg"><img src="docs/x.svg" alt="x"></a>')
        self.assertEqual({"x.svg": self.RAW + "docs/x.svg"}, images)
        self.assertEqual('<img src="x.svg" alt="x">', out)

    def test_a_text_link_to_a_mirrored_svg_goes_to_github_not_to_the_local_file(self):
        out, _ = self.rewrite('<img src="docs/x.svg" alt="x"><a href="docs/x.svg">the source</a>')
        self.assertIn('<a href="https://github.com/o/r/blob/main/docs/x.svg">the source</a>', out)

    def test_an_image_link_to_somewhere_else_stays(self):
        out, _ = self.rewrite('<a href="https://example.com/p"><img src="docs/a.png" alt="a"></a>')
        self.assertEqual('<a href="https://example.com/p"><img src="a.png" alt="a"></a>', out)

    def test_svg_outside_the_raw_base_is_dropped(self):
        out, images = self.rewrite('<img src="../../../other/repo/x.svg" alt="x">')
        self.assertEqual({}, images)
        self.assertEqual("x", out)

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


def svg(inner="", root='<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400">'):
    return (root + inner + "</svg>").encode()


class SvgIsSafe(unittest.TestCase):
    def test_a_clean_svg_is_kept(self):
        data = svg('<style>text { fill: #000 }</style><rect width="10" height="10"/><a href="#top"><text>go</text></a>'
                   '<text>once=twice &#8594; done</text>')
        self.assertTrue(rp.svg_is_safe(data))

    def test_script_event_handler_foreign_object_and_javascript_url_are_rejected(self):
        for inner in ('<script>alert(1)</script>', '<SCRIPT >alert(1)</SCRIPT>',
                      '<rect onclick="x()"/>', '<g\nonmouseover = "x()"/>', '<rect/onload="x()"/>',
                      '<foreignObject><p>x</p></foreignObject>', '<a href="javascript:alert(1)"><text>x</text></a>',
                      '<a href="jav&#x61;script:alert(1)"><text>x</text></a>'):
            with self.subTest(inner):
                self.assertFalse(rp.svg_is_safe(svg(inner)))

    def test_an_onload_on_the_root_element_is_rejected(self):
        self.assertFalse(rp.svg_is_safe(svg(root='<svg xmlns="http://www.w3.org/2000/svg" onload="x()">')))

    def test_external_references_are_rejected(self):
        for inner in ('<image href="https://example.com/a.png"/>', '<use xlink:href="http://example.com/a.svg#x"/>',
                      "<image href='https://example.com/a.png'/>", '<image href="//example.com/a.png"/>'):
            with self.subTest(inner):
                self.assertFalse(rp.svg_is_safe(svg(inner)))

    def test_entity_declarations_and_non_utf8_are_rejected(self):
        self.assertFalse(rp.svg_is_safe(b'<!DOCTYPE svg [<!ENTITY x "y">]>' + svg()))
        self.assertFalse(rp.svg_is_safe(b"\xff\xfe<svg/>"))


class DropUnsafeSvgs(unittest.TestCase):
    def test_unsafe_svg_is_replaced_by_its_alt_text_and_not_written(self):
        body = '<p><img src="ok.svg" alt="fine"><img src="bad.svg" alt="the diagram"><img src="a.png" alt="p"></p>'
        files = {"ok.svg": svg(), "bad.svg": svg("<script>x</script>"), "a.png": PNG}
        out, kept = rp.drop_unsafe_svgs(body, files)
        self.assertEqual('<p><img src="ok.svg" alt="fine">the diagram<img src="a.png" alt="p"></p>', out)
        self.assertEqual({"ok.svg", "a.png"}, set(kept))


class DropExternalImages(unittest.TestCase):
    """The page's policy only loads images from konnek.tech itself."""

    def test_a_paragraph_that_only_holds_badges_goes_away(self):
        badges = ('<p><a href="https://github.com/o/r/actions"><img src="https://github.com/o/r/badge.svg" alt="CI"></a>\n'
                  '<img src="https://img.shields.io/x" alt="x"></p>\n')
        self.assertEqual("<p>text</p>", rp.drop_external_images(badges + "<p>text</p>"))

    def test_an_external_image_inside_text_becomes_its_alt_text(self):
        self.assertEqual("<p>see the map</p>", rp.drop_external_images('<p>see <img src="https://x.example/a.png" alt="the map"></p>'))

    def test_local_images_stay(self):
        page = '<p><img src="a.png" alt="a"></p>'
        self.assertEqual(page, rp.drop_external_images(page))


class DrawDiagrams(unittest.TestCase):
    """GitHub's API returns Mermaid as source code; the site shows the drawing in projects/<name>.diagrams/."""
    BLOCK = ('<div class="highlight highlight-source-mermaid"><pre><span class="pl-k">flowchart</span> LR\n'
             '  A[One] <span class="pl-k">--&gt;</span> B[Two]</pre></div>')
    SOURCE = "flowchart LR\n  A[One] --> B[Two]"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.name = hashlib.sha256(self.SOURCE.encode()).hexdigest()[:12] + ".svg"

    def test_a_drawn_diagram_replaces_its_source(self):
        drawing = svg("<title>One leads to &quot;Two&quot;</title>")
        (self.folder / self.name).write_bytes(drawing)
        page, files = rp.draw_diagrams("<p>a</p>" + self.BLOCK + "<p>b</p>", self.folder, "o/r")
        self.assertEqual(f'<p>a</p><p><img src="diagram-{self.name}" alt="One leads to &quot;Two&quot;"></p><p>b</p>', page)
        self.assertEqual({f"diagram-{self.name}": drawing}, files)

    def test_a_diagram_nobody_has_drawn_yet_links_to_github_and_names_the_missing_file(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            page, files = rp.draw_diagrams(self.BLOCK, self.folder, "o/r")
        self.assertEqual('<p><a href="https://github.com/o/r#readme">See the diagram on GitHub</a></p>', page)
        self.assertEqual({}, files)
        self.assertIn(str(self.folder / self.name), stderr.getvalue())


class SvgSize(unittest.TestCase):
    def test_width_and_height_attributes_win(self):
        self.assertEqual((800, 400), rp.image_size(svg()))
        self.assertEqual((120, 60), rp.image_size(svg(root='<svg width="120px" height="60.4px" viewBox="0 0 9 9">')))

    def test_viewbox_is_the_fallback(self):
        self.assertEqual((1000, 500), rp.image_size(svg(root='<svg viewBox="0 0 1000 500">')))
        self.assertEqual((640, 320), rp.image_size(svg(root='<svg width="100%" height="auto" viewBox="0,0,640,320">')))

    def test_svg_without_any_size_has_none(self):
        self.assertIsNone(rp.image_size(svg(root="<svg>")))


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


class SelectBlocks(unittest.TestCase):
    def test_keeps_the_named_blocks_and_drops_the_others_with_their_lines(self):
        template = "a\n  {{#tool}}\n  tool\n  {{/tool}}\n  {{#guide}}\n  guide\n  {{/guide}}\nb\n"
        self.assertEqual("a\n  tool\nb\n", rp.select_blocks(template, {"tool"}))
        self.assertEqual("a\n  guide\nb\n", rp.select_blocks(template, {"guide"}))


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


PROFILE = ["--category", "DeveloperApplication", "--subcategory", "Static code analysis",
           "--platform", "Any (Java 21+)", "--requirements", "Java 21 or newer", "--language", "Java",
           "--runtime", "Java 21+", "--get-started", "user-content-installation",
           "--closing-heading", "Try {name} on your code"]


class Main(unittest.TestCase):
    ARGS = ["demo", "o/demo", "--tagline", "Tag", "--subtitle", "Sub", "--description", "Desc",
            "--keywords", "alpha, beta", *PROFILE]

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


class LatestRelease(unittest.TestCase):
    def test_reads_the_tag_of_the_latest_release_without_credentials(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "secret"}), \
                mock.patch.object(rp, "fetch", return_value=b'{"tag_name": "v1.0.1"}') as fetch:
            self.assertEqual("v1.0.1", rp.latest_release("o/r", "v0.9.0"))
        self.assertEqual("https://api.github.com/repos/o/r/releases/latest", fetch.call_args.args[0])
        self.assertNotIn("Authorization", fetch.call_args.kwargs.get("headers", {}))

    def test_any_failure_keeps_the_previous_release(self):
        failures = [urllib.error.URLError("offline"), urllib.error.HTTPError("u", 403, "rate limited", {}, None),
                    TimeoutError(), b"not json", b"[]", b'{"message": "Not Found"}', b'{"tag_name": 7}',
                    b'{"tag_name": "<script>alert(1)</script>"}']
        for failure in failures:
            with self.subTest(failure):
                effect = {"side_effect": failure} if isinstance(failure, Exception) else {"return_value": failure}
                with mock.patch.object(rp, "fetch", **effect):
                    self.assertEqual("v0.9.0", rp.latest_release("o/r", "v0.9.0"))
                    self.assertIsNone(rp.latest_release("o/r", None))


class PreviousRelease(unittest.TestCase):
    def test_is_read_back_from_the_comment_in_the_current_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            self.assertIsNone(rp.previous_release(page))
            page.write_text("<!-- release: v1.0.1 -->", encoding="utf-8")
            self.assertEqual("v1.0.1", rp.previous_release(page))
            page.write_text("<!-- release:  -->", encoding="utf-8")
            self.assertIsNone(rp.previous_release(page))


def json_ld(page):
    return [json.loads(block) for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]


class RealTemplate(unittest.TestCase):
    """Renders templates/project.html itself, with the network mocked."""
    ARGS = ["fast-crap", "konnekde/fast-crap", "--tagline", "CRAP metric", "--subtitle", "Sub",
            "--description", "Desc", "--keywords", "alpha, beta", *PROFILE,
            "--registry", "Maven Central", "https://central.sonatype.com/artifact/tech.konnek.fast-crap/fast-crap-maven-plugin"]
    BODY = '<h1>fast-crap</h1><h2>Why</h2><p>text</p>'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "templates").mkdir()
        (self.root / "templates" / "project.html").write_bytes((REAL_ROOT / "templates" / "project.html").read_bytes())
        (self.root / "sitemap.xml").write_text("<urlset>\n</urlset>\n", encoding="utf-8")

    def render(self, body=BODY, release=b'{"tag_name": "v1.0.1"}', files=None, commit=None, args=None):
        def fetch(url, *args, **kwargs):
            if url.endswith("README.md"):
                return b"# x\n"
            if "/releases/latest" in url:
                if isinstance(release, Exception):
                    raise release
                return release
            return (files or {})[url.rsplit("/", 1)[-1]]
        with mock.patch.object(rp, "ROOT", self.root), mock.patch.object(rp, "fetch", fetch), \
                mock.patch.object(rp, "render_markdown", lambda text, repo: body), \
                mock.patch.object(rp, "site_commit", return_value=commit):
            rp.main(args or self.ARGS)
        return (self.root / (args or self.ARGS)[0] / "index.html").read_text(encoding="utf-8")

    def nodes(self, page):
        graph = json_ld(page)[0]["@graph"]
        return {node["@type"]: node for node in graph}

    def test_every_json_ld_block_parses_and_none_claims_ratings_or_reviews(self):
        page = self.render()
        blocks = json_ld(page)
        self.assertEqual(1, len(blocks))
        self.assertFalse(re.search(r"aggregateRating|review", json.dumps(blocks), re.I))

    def test_the_organization_resolves_the_author_and_publisher_references(self):
        nodes = self.nodes(self.render())
        org = nodes["Organization"]
        self.assertEqual("https://konnek.de/#organization", org["@id"])
        self.assertEqual({"name": "konnek", "url": "https://konnek.de/"}, {k: org[k] for k in ("name", "url")})
        self.assertIn("logo", org)
        self.assertEqual(["https://github.com/konnekde", "https://www.linkedin.com/company/konnek-berlin/"], org["sameAs"])
        self.assertEqual({"@id": org["@id"]}, nodes["SoftwareApplication"]["author"])
        self.assertEqual({"@id": org["@id"]}, nodes["SoftwareSourceCode"]["author"])
        self.assertEqual({"@id": org["@id"]}, nodes["SoftwareSourceCode"]["publisher"])

    def test_the_software_application_describes_the_tool_and_its_latest_release(self):
        app = self.nodes(self.render())["SoftwareApplication"]
        self.assertEqual("https://konnek.tech/fast-crap/#software", app["@id"])
        for key, value in {
            "applicationCategory": "DeveloperApplication", "applicationSubCategory": "Static code analysis",
            "operatingSystem": "Any (Java 21+)", "softwareRequirements": "Java 21 or newer",
            "softwareVersion": "1.0.1", "downloadUrl": "https://github.com/konnekde/fast-crap/releases/latest",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
            "license": "https://www.apache.org/licenses/LICENSE-2.0", "url": "https://konnek.tech/fast-crap/",
            "author": {"@id": "https://konnek.de/#organization"},
        }.items():
            self.assertEqual(value, app[key], key)

    def test_the_source_code_points_at_the_application_and_carries_the_modification_date(self):
        source = self.nodes(self.render())["SoftwareSourceCode"]
        self.assertEqual("https://konnek.tech/fast-crap/#source", source["@id"])
        self.assertEqual({"@id": "https://konnek.tech/fast-crap/#software"}, source["targetProduct"])
        self.assertEqual({"@type": "ComputerLanguage", "name": "Java"}, source["programmingLanguage"])
        self.assertEqual("Java 21+", source["runtimePlatform"])
        self.assertEqual(["https://github.com/konnekde/fast-crap",
                          "https://central.sonatype.com/artifact/tech.konnek.fast-crap/fast-crap-maven-plugin"], source["sameAs"])
        self.assertEqual(datetime.date.today().isoformat(), source["dateModified"])

    def test_the_fact_box_names_license_release_maintainer_and_update_date(self):
        page = self.render()
        box = re.search(r'<ul class="facts".*?</ul>', page, re.S).group(0)
        self.assertLess(page.index("</header>"), page.index('<ul class="facts"'))
        self.assertLess(page.index('<ul class="facts"'), page.index('<article class="prose">'))
        self.assertIn('Apache-2.0', box)
        self.assertIn('<a href="https://github.com/konnekde/fast-crap/releases/tag/v1.0.1">v1.0.1</a>', box)
        self.assertIn('<a href="https://central.sonatype.com/artifact/tech.konnek.fast-crap/fast-crap-maven-plugin">Maven Central</a>', box)
        self.assertIn('<a href="https://konnek.de">konnek</a>', box)
        today = datetime.date.today().isoformat()
        self.assertIn(f'<time datetime="{today}">{today}</time>', box)

    def test_the_project_profile_decides_the_software_description_and_the_page_texts(self):
        args = ["suitecrm-webhook-addon", "konnekde/suitecrm-webhook-addon", "--tagline", "T", "--subtitle", "Sub",
                "--description", "Desc", "--keywords", "alpha", "--category", "BusinessApplication",
                "--subcategory", "CRM integration", "--platform", "Any (SuiteCRM 8)",
                "--requirements", "SuiteCRM 8 with PHP curl", "--language", "PHP", "--runtime", "PHP",
                "--get-started", "user-content-1-install-the-add-on", "--closing-heading", "Try {name} in SuiteCRM"]
        page = self.render(args=args)
        nodes = self.nodes(page)
        app, source = nodes["SoftwareApplication"], nodes["SoftwareSourceCode"]
        for key, value in {"applicationCategory": "BusinessApplication", "applicationSubCategory": "CRM integration",
                           "operatingSystem": "Any (SuiteCRM 8)", "softwareRequirements": "SuiteCRM 8 with PHP curl"}.items():
            self.assertEqual(value, app[key], key)
        self.assertEqual({"@type": "ComputerLanguage", "name": "PHP"}, source["programmingLanguage"])
        self.assertEqual("PHP", source["runtimePlatform"])
        self.assertEqual(["https://github.com/konnekde/suitecrm-webhook-addon"], source["sameAs"])
        self.assertIn('class="btn btn-coral" href="#user-content-1-install-the-add-on">Get started</a>', page)
        self.assertIn("<h2>Try suitecrm-webhook-addon in SuiteCRM</h2>", page)
        self.assertNotIn("Maven", page)
        self.assertNotIn("Java 21", page)

    def test_without_any_release_the_version_is_left_out_and_the_render_still_works(self):
        page = self.render(release=urllib.error.URLError("offline"))
        self.assertNotIn("Latest release", page)
        self.assertNotIn("softwareVersion", page)
        self.assertIn("<!-- release:  -->", page)

    def test_without_any_release_nothing_offers_a_download(self):
        page = self.render(release=urllib.error.HTTPError("u", 404, "Not Found", {}, None))
        self.assertNotIn("releases/latest", page)
        self.assertNotIn("Download", page)
        self.assertNotIn("downloadUrl", self.nodes(page)["SoftwareApplication"])
        self.assertIn('<a class="btn btn-primary" href="https://github.com/konnekde/fast-crap">View on GitHub</a>', page)

    def test_with_a_release_the_closing_band_offers_it(self):
        page = self.render()
        self.assertIn("<p>Download the latest release, read the source, or see what else we have shared.</p>", page)
        self.assertIn('<a class="btn btn-primary" href="https://github.com/konnekde/fast-crap/releases/latest">Get fast-crap</a>', page)
        self.assertIn('<a class="btn btn-secondary" href="https://github.com/konnekde/fast-crap">View on GitHub</a>', page)
        self.assertNotIn("{{", page)

    def test_badges_go_and_a_drawn_diagram_is_shown(self):
        source = "flowchart LR"
        drawing = svg("<title>The way</title>")
        folder = self.root / "projects" / "fast-crap.diagrams"
        folder.mkdir(parents=True)
        name = hashlib.sha256(source.encode()).hexdigest()[:12] + ".svg"
        (folder / name).write_bytes(drawing)
        page = self.render(body='<h1>x</h1><p><img src="https://x.example/badge.svg" alt="CI"></p>'
                                f'<div class="highlight highlight-source-mermaid"><pre>{source}</pre></div>')
        self.assertNotIn("badge.svg", page)
        self.assertIn(f'<img width="800" height="400" loading="lazy" decoding="async" src="diagram-{name}" alt="The way">', page)
        self.assertEqual(drawing, (self.root / "fast-crap" / f"diagram-{name}").read_bytes())

    def test_a_failing_release_call_keeps_the_version_of_the_current_page(self):
        self.render()
        page = self.render(release=urllib.error.URLError("rate limited"))
        self.assertIn("v1.0.1", re.search(r'<ul class="facts".*?</ul>', page, re.S).group(0))
        self.assertEqual("1.0.1", self.nodes(page)["SoftwareApplication"]["softwareVersion"])

    def test_the_update_date_is_the_sitemap_date_unless_the_content_changed(self):
        today = datetime.date.today().isoformat()
        self.render()
        sitemap = (self.root / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(today, sitemap)
        (self.root / "sitemap.xml").write_text(rp.update_sitemap(sitemap, "fast-crap", "2000-01-01"), encoding="utf-8")
        self.assertIn('<time datetime="2000-01-01">', self.render())
        self.assertIn(f'<time datetime="{today}">', self.render(release=b'{"tag_name": "v1.0.2"}'))

    def test_the_intro_goes_above_the_readme_when_the_project_has_one(self):
        self.assertNotIn("intro-marker", self.render())
        (self.root / "projects").mkdir()
        (self.root / "projects" / "fast-crap.intro.html").write_text('<p id="intro-marker">Hello</p>\n', encoding="utf-8")
        page = self.render()
        self.assertRegex(page, r'<article class="prose">\s*<p id="intro-marker">Hello</p>\s*<h2')

    def test_a_changed_intro_moves_the_update_date(self):
        self.render()
        (self.root / "projects").mkdir()
        (self.root / "projects" / "fast-crap.intro.html").write_text("<p>Hello</p>", encoding="utf-8")
        self.assertIn(f'<time datetime="{datetime.date.today().isoformat()}">', self.render())

    def test_the_footer_names_the_commit_the_site_was_rendered_from(self):
        sha = "0123456789abcdef0123456789abcdef01234567"
        page = self.render(commit=(sha, "2026-12-09"))
        self.assertIn(
            '<span class="footer-copy">konnek open source <a class="footer-version" '
            f'href="https://github.com/konnekde/konnekde.github.io/commit/{sha}" aria-label="Commit 0123456" '
            f'title="Commit {sha} (2026-12-09)">0123456</a></span>', page)
        self.assertNotIn("footer-version", self.render(commit=None))

    def test_a_clean_svg_is_mirrored_and_an_unsafe_one_becomes_its_alt_text(self):
        body = '<p><img src="docs/ok.svg" alt="fine"><img src="docs/bad.svg" alt="the diagram"></p>'
        page = self.render(body=body, files={"ok.svg": svg(), "bad.svg": svg("<script>x</script>")})
        self.assertIn('<img width="800" height="400" loading="lazy" decoding="async" src="ok.svg" alt="fine">the diagram', page)
        self.assertEqual(svg(), (self.root / "fast-crap" / "ok.svg").read_bytes())
        self.assertFalse((self.root / "fast-crap" / "bad.svg").exists())


if __name__ == "__main__":
    unittest.main()
