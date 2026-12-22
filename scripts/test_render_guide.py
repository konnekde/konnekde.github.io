import base64
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import render_guide as rg
import render_project as rp

REAL_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = '{\nconst button = document.getElementById("all");\n}'
PAGE = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Guide</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">
<style>/* (:root in style.css) html */
:root{{color-scheme:light dark;--bg:light-dark(#fff,#000)}}
:root[data-theme=light]{{color-scheme:light}}
html{{scroll-padding-top:20px}}
body{{font:17px Inter,sans-serif}}header,.alt{{color:red}}
@media(max-width:600px){{body{{font-size:16px}}.rules>li{{margin:0}}}}</style></head><body>
<header class="band"><p>Guide</p><a href="#G1.1">G1.1</a><button id="all" type="button">Open</button></header>
<main><article id="guide"><h1>Guide</h1><p id="G1.1">rule</p></article></main>
<script>{SCRIPT}</script>
</body></html>
'''
ARGS = ["api-guidelines", "konnekde/api-guidelines", "--tagline", "Rules", "--subtitle", "Sub", "--description", "Desc",
        "--keywords", "alpha, beta", "--get-started", "guide", "--closing-heading", "Use the {name}"]


class ScopeCss(unittest.TestCase):
    def setUp(self):
        self.css = rg.scope_css(rg.split_page(PAGE)[0])

    def test_every_rule_is_nested_below_the_embedding_element(self):
        self.assertTrue(self.css.startswith(".embedded {"))
        self.assertTrue(self.css.rstrip().endswith("}"))

    def test_rules_for_the_whole_page_apply_to_the_embedding_element(self):
        for rule in ("&{color-scheme:light dark;", "&[data-theme=light]{color-scheme:light}", "&{scroll-padding-top:20px}",
                     "&{font:17px ", "@media(max-width:600px){&{font-size:16px}.rules>li{margin:0}}", "header,.alt{color:red}"):
            self.assertIn(rule, self.css)

    def test_what_the_site_sets_for_its_own_elements_is_undone_before_the_rules_of_the_page(self):
        undone = "p{max-width:none}.logo{display:inline;gap:normal}.logo svg{display:inline}pre{margin-block:1em}"
        self.assertLess(self.css.index(undone), self.css.index("&{color-scheme"))

    def test_comments_stay_as_they_are(self):
        self.assertIn("/* (:root in style.css) html */", self.css)

    def test_text_uses_the_fonts_the_site_hosts(self):
        self.assertIn("&{font:17px Outfit,sans-serif}", self.css)
        self.assertNotIn("Inter", self.css)


class SplitPage(unittest.TestCase):
    def test_the_body_comes_without_its_script_and_without_a_second_main(self):
        _, body, script = rg.split_page(PAGE)
        self.assertEqual(SCRIPT, script)
        self.assertNotIn("<script", body)
        self.assertNotIn("main>", body)
        self.assertIn('<div><article id="guide">', body)
        self.assertIn("</article></div>", body)

    def test_a_page_of_another_shape_stops_the_render(self):
        for broken in (PAGE.replace("<style>", "<style media=print>"), PAGE.replace("<script>", "<script async>"), "", "<body></body>"):
            with self.subTest(broken[:40]), self.assertRaises(ValueError):
                rg.split_page(broken)


class RenderGuide(unittest.TestCase):
    """Renders templates/project.html itself, with the network mocked."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "templates").mkdir()
        (self.root / "templates" / "project.html").write_bytes((REAL_ROOT / "templates" / "project.html").read_bytes())
        (self.root / "sitemap.xml").write_text("<urlset>\n</urlset>\n", encoding="utf-8")

    def render(self, page=PAGE):
        source = self.root / "source.html"
        source.write_text(page, encoding="utf-8")
        with mock.patch.object(rp, "ROOT", self.root), mock.patch.object(rp, "fetch", side_effect=OSError("offline")), \
                mock.patch.object(rp, "site_commit", return_value=None):
            rg.main([ARGS[0], ARGS[1], str(source), *ARGS[2:]])
        return (self.root / "api-guidelines" / "index.html").read_text(encoding="utf-8")

    def test_the_guide_sits_between_the_site_header_and_footer_in_its_light_colours(self):
        page = self.render()
        start = page.index('<div class="embedded" data-theme="light">')
        self.assertLess(page.index('<header class="hero hero-compact">'), start)
        self.assertLess(start, page.index('<p id="G1.1">rule</p>'))
        self.assertLess(page.index('<p id="G1.1">rule</p>'), page.index('<footer class="footer">'))
        self.assertNotIn('class="prose"', page)
        self.assertNotIn("{{", page)
        self.assertEqual(1, page.count("<main"))

    def test_nothing_is_loaded_from_another_host(self):
        page = self.render()
        self.assertNotIn("googleapis", page)
        self.assertIn('<link rel="stylesheet" href="guide.css">', page)
        self.assertTrue((self.root / "api-guidelines" / "guide.css").read_text(encoding="utf-8").startswith(".embedded {"))

    def test_the_policy_allows_exactly_the_scripts_of_the_page(self):
        page = self.render()
        scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
        self.assertEqual(SCRIPT, scripts[0])
        hashes = " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in scripts)
        self.assertIn(f"script-src {hashes};", page)

    def test_it_is_described_as_an_article_not_as_software(self):
        page = self.render()
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))["@graph"]
        nodes = {node["@type"]: node for node in graph}
        self.assertEqual({"Organization", "TechArticle", "BreadcrumbList"}, set(nodes))
        article = nodes["TechArticle"]
        self.assertEqual("Desc", article["description"])
        self.assertEqual("https://github.com/konnekde/api-guidelines", article["isBasedOn"])
        self.assertEqual("https://konnek.tech/api-guidelines/", article["url"])

    def test_the_hero_button_leads_to_the_rules(self):
        self.assertIn('<a class="btn btn-coral" href="#guide">Read the rules</a>', self.render())

    def test_the_page_is_in_the_sitemap(self):
        self.render()
        self.assertIn("<loc>https://konnek.tech/api-guidelines/</loc>", (self.root / "sitemap.xml").read_text(encoding="utf-8"))

    def test_an_id_the_site_uses_itself_stops_the_render(self):
        with self.assertRaisesRegex(ValueError, "copy-status"):
            self.render(PAGE.replace('id="guide"', 'id="copy-status"'))


if __name__ == "__main__":
    unittest.main()
