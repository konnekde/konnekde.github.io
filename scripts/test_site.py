"""Checks on the hand-written pages, the project template and the workflow (stdlib only)."""
import base64
import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ["fast-crap", "coherence", "suitecrm-webhook-addon", "video-skill", "api-guidelines"]
PAGES = ["templates/project.html", "index.html", "impressum_imprint.html", "404.html",
         *(f"{name}/index.html" for name in PROJECTS)]
FOOTER_PAGES = PAGES
STAMPED_PAGES = [page for page in PAGES if page != "templates/project.html"]  # the template carries a placeholder


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(foreground, background):
    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def policy(page):
    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page)
    assert meta, "no Content-Security-Policy meta tag"
    return {d.split()[0]: " ".join(d.split()[1:]) for d in meta.group(1).split(";") if d.strip()}


def inline_scripts(page):
    """Scripts without attributes run as JavaScript; type=application/ld+json is data, not script-src."""
    return re.findall(r"<script>(.*?)</script>", page, re.S)


def source_hash(script):
    return "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"


class ContentSecurityPolicy(unittest.TestCase):
    def test_script_src_allows_exactly_the_inline_scripts_of_the_page(self):
        for relative in PAGES:
            with self.subTest(relative):
                page = read(relative)
                expected = " ".join(source_hash(script) for script in inline_scripts(page)) or "'none'"
                self.assertEqual(expected, policy(page)["script-src"])

    def test_everything_else_is_locked_down(self):
        expected = {
            "default-src": "'self'", "connect-src": "'none'", "img-src": "'self'",
            "style-src": "'self' 'unsafe-inline'", "font-src": "'self'", "object-src": "'none'",
            "base-uri": "'none'", "form-action": "'none'",
        }
        for relative in PAGES:
            with self.subTest(relative):
                directives = policy(read(relative))
                self.assertEqual(expected, {k: v for k, v in directives.items() if k != "script-src"})


class Footer(unittest.TestCase):
    def test_every_page_links_to_the_open_source_home(self):
        for relative in FOOTER_PAGES:
            with self.subTest(relative):
                footer = re.search(r"<footer.*?</footer>", read(relative), re.S).group(0)
                self.assertIn('<a href="https://konnek.tech/">Open source home</a>', footer)


class SharedChrome(unittest.TestCase):
    def test_logo_links_to_the_open_source_home(self):
        for relative in PAGES:
            with self.subTest(relative):
                self.assertIn('<a class="logo" href="https://konnek.tech/" aria-label="konnek open source home">', read(relative))

    def test_skip_link_is_the_first_thing_in_the_body_and_targets_main(self):
        for relative in PAGES:
            with self.subTest(relative):
                page = read(relative)
                self.assertRegex(page, r'<body>\s*<a class="skip-link" href="#main">Skip to content</a>')
                self.assertRegex(page, r'<main\b[^>]*\sid="main"')

    def test_footer_marks_the_german_word_of_the_imprint_link(self):
        for relative in PAGES:
            with self.subTest(relative):
                self.assertIn('<span lang="de">Impressum</span>/Imprint</a>', read(relative))

    def test_footer_version_is_a_baked_in_link_to_the_commit_named_for_screen_readers(self):
        self.assertIn('<span class="footer-copy">konnek open source{{footer_version|raw}}</span>', read("templates/project.html"))
        for relative in STAMPED_PAGES:
            with self.subTest(relative):
                footer = re.search(r"<footer.*?</footer>", read(relative), re.S).group(0)
                self.assertRegex(
                    footer,
                    r'<span class="footer-copy">konnek open source <a class="footer-version" '
                    r'href="https://github\.com/konnekde/konnekde\.github\.io/commit/([0-9a-f]{40})" '
                    r'aria-label="Commit ([0-9a-f]{7})" title="Commit \1 \(\d{4}-\d{2}-\d{2}\)">\2</a></span>')

    def test_no_page_calls_the_github_api_from_the_browser(self):
        for relative in PAGES:
            with self.subTest(relative):
                page = read(relative)
                self.assertNotIn("api.github.com", page)
                self.assertNotIn("fetch(", page)

    def test_every_page_preloads_the_two_above_the_fold_weights(self):
        for relative in PAGES:
            for font in ("space-grotesk-latin-400-normal", "outfit-latin-500-normal"):
                with self.subTest(relative, font=font):
                    self.assertRegex(
                        read(relative),
                        rf'<link rel="preload" href="[^"]*fonts/{font}\.woff2" as="font" type="font/woff2" crossorigin>')


class NotFoundPage(unittest.TestCase):
    def test_is_noindex_and_uses_root_absolute_assets(self):
        page = read("404.html")
        self.assertIn('<meta name="robots" content="noindex">', page)
        for asset in ('href="/style.css"', 'href="/favicon.svg"', 'href="/fonts/space-grotesk-latin-300-normal.woff2"'):
            self.assertIn(asset, page)
        self.assertNotRegex(page, r'(?:href|src)="(?!https?:|mailto:|/|#)')

    def test_is_not_in_the_sitemap(self):
        self.assertNotIn("404", read("sitemap.xml"))


class ProjectTemplate(unittest.TestCase):
    def test_hero_buttons_and_closing_band(self):
        page = read("templates/project.html")
        self.assertIn('<header class="hero hero-compact">', page)
        self.assertIn('class="btn btn-coral" href="#{{get_started}}">Get started</a>', page)
        self.assertIn('class="btn btn-on-dark" href="https://github.com/{{repo}}">GitHub</a>', page)
        band = page[page.index('<section class="dot-band">'):]
        self.assertIn('href="https://github.com/{{repo}}/releases/latest">Get {{name}}</a>', band)
        self.assertIn('href="https://github.com/{{repo}}">View on GitHub</a>', band)
        self.assertIn('href="../#projects">More from konnek open source</a>', band)

    def test_nav_links_to_the_project_repo_and_not_the_org(self):
        nav = re.search(r'<div class="nav-links">.*?</div>', read("templates/project.html"), re.S).group(0)
        self.assertIn('<a href="https://github.com/{{repo}}">GitHub</a>', nav)
        self.assertNotIn("https://github.com/konnekde", nav)

    def test_get_started_target_exists_in_the_rendered_page(self):
        for name in PROJECTS:
            with self.subTest(name):
                page = read(f"{name}/index.html")
                target = re.search(r'class="btn btn-coral" href="#([^"]+)"', page).group(1)
                self.assertIn(f'id="{target}"', page)


class EveryProject(unittest.TestCase):
    """A project counts as added when it is in all of these places."""

    def test_has_a_card_on_the_start_page(self):
        page = read("index.html")
        for name in PROJECTS:
            with self.subTest(name):
                self.assertIn(f'<h3><a href="{name}/">{name}</a></h3>', page)
                self.assertIn(f'<a href="{name}/">Read about {name}</a>', page)
                self.assertIn(f'<a href="https://github.com/konnekde/{name}">GitHub</a>', page)

    def test_is_in_the_sitemap_and_in_llms_txt(self):
        for name in PROJECTS:
            with self.subTest(name):
                self.assertIn(f"<loc>https://konnek.tech/{name}/</loc>", read("sitemap.xml"))
                self.assertIn(f"- [{name}](https://konnek.tech/{name}/): ", read("llms.txt"))

    def test_is_rendered_by_the_script_and_staged_by_the_workflow(self):
        script = read("scripts/render_all.sh")
        staged = re.search(r"git add -- (.*)", read(".github/workflows/render-projects.yml")).group(1).split()
        for name in PROJECTS:
            with self.subTest(name):
                self.assertRegex(script, rf"python3 scripts/render_(?:project|guide)\.py {name} konnekde/{name} ")
                self.assertIn(name, staged)

    def test_is_listed_in_the_readme(self):
        for name in PROJECTS:
            with self.subTest(name):
                self.assertIn(f"[{name}](https://konnek.tech/{name}/)", read("README.md"))

    def test_descriptions_fit_a_search_result(self):
        for name in PROJECTS:
            with self.subTest(name):
                description = re.search(r'<meta name="description" content="([^"]*)">', read(f"{name}/index.html")).group(1)
                self.assertLessEqual(len(description), 200)

    def test_loads_nothing_from_another_host(self):
        for name in PROJECTS:
            with self.subTest(name):
                self.assertNotRegex(read(f"{name}/index.html"), r'<(?:img|script|iframe)\b[^>]*\ssrc="(?:https?:)?//')
                self.assertNotRegex(read(f"{name}/index.html"), r'<link rel="(?:stylesheet|preload)" href="(?:https?:)?//')


class EmbeddedGuide(unittest.TestCase):
    def test_rules_have_working_links_from_the_overview(self):
        page = read("api-guidelines/index.html")
        ids = re.findall(r'\sid="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))
        targets = set(re.findall(r'\shref="#([^"]+)"', page))
        self.assertGreater(len(targets), 60)
        self.assertEqual(set(), targets - set(ids))

    def test_its_renderer_runs_in_a_job_of_its_own_without_any_secret(self):
        workflow = read(".github/workflows/render-projects.yml")
        job = workflow[workflow.index("\n  guide:\n"):workflow.index("\n  render:\n")]
        self.assertIn("repository: konnekde/api-guidelines", job)
        self.assertIn("persist-credentials: false", job)
        self.assertIn("python3 render/render.py", job)
        self.assertNotIn("secrets.", job)
        self.assertNotIn("github.token", job)
        self.assertNotIn("render/render.py", workflow.replace(job, ""))

    def test_a_broken_guide_does_not_stop_the_other_pages(self):
        workflow = read(".github/workflows/render-projects.yml")
        job = workflow[workflow.index("\n  render:\n"):]
        self.assertIn("    needs: guide\n    if: ${{ !cancelled() }}\n", job)
        self.assertEqual(1, job.count("if: needs.guide.result == 'success'"))
        script = (ROOT / "scripts" / "render_all.sh").read_text(encoding="utf-8")
        self.assertIn('if [ -f "$guide" ]; then', script)


class CopyButton(unittest.TestCase):
    def test_script_adds_a_real_button_per_code_block_and_announces_the_result(self):
        page = read("templates/project.html")
        script = inline_scripts(page)[0]
        self.assertIn("document.querySelectorAll('.prose pre')", script)
        self.assertIn("document.createElement('button')", script)
        self.assertIn("button.type = 'button';", script)
        self.assertIn("navigator.clipboard.writeText(pre.textContent)", script)
        self.assertIn('<div id="copy-status" class="visually-hidden" role="status"></div>', page)
        self.assertIn("status.textContent = message;", script)

    def test_without_the_clipboard_api_or_javascript_the_code_blocks_stay_as_they_are(self):
        page = read("templates/project.html")
        self.assertIn("if (!navigator.clipboard) return;", inline_scripts(page)[0])
        self.assertNotIn("<button", page)
        self.assertNotIn("<button", read("fast-crap/index.html"))

    def test_button_is_styled_and_visibly_focused(self):
        css = read("style.css")
        self.assertIn(".copy-button {", css)
        self.assertIn(".copy-button:focus-visible { outline: 0.15rem solid var(--color-primary); outline-offset: 0.15rem; }", css)


class FactBox(unittest.TestCase):
    def test_is_styled_with_decorative_separators(self):
        css = read("style.css")
        self.assertIn(".facts {", css)
        self.assertIn('.facts li + li::before { content: "·"; content: "·" / ""; ', css)


class LlmsTxt(unittest.TestCase):
    def test_lists_the_project_its_raw_readme_and_the_maven_coordinates(self):
        text = read("llms.txt")
        self.assertTrue(text.startswith("# konnek open source\n\n> "))
        self.assertIn("\n## Projects\n", text)
        self.assertIn("- [fast-crap](https://konnek.tech/fast-crap/): CRAP metric for Java, PHP, JavaScript and TypeScript, "
                      "CLI, native binaries and Maven plugin, crap4j alternative", text)
        self.assertIn("https://raw.githubusercontent.com/konnekde/fast-crap/main/README.md", text)
        self.assertIn("tech.konnek.fast-crap", text)
        self.assertIn("- [suitecrm-webhook-addon](https://konnek.tech/suitecrm-webhook-addon/): SuiteCRM 8 and 7.15 add-on that sends signed webhook messages to konnek", text)
        self.assertIn("https://raw.githubusercontent.com/konnekde/suitecrm-webhook-addon/main/README.md", text)


class Stylesheet(unittest.TestCase):
    def test_focus_ring_is_an_outline_white_on_dark_bands(self):
        css = read("style.css")
        self.assertIn("a:focus-visible { outline: 0.15rem solid var(--color-primary); outline-offset: 0.15rem; box-shadow: none;", css)
        self.assertIn(".hero a:focus-visible, .footer a:focus-visible { outline-color: #fff; }", css)

    def test_coral_text_on_light_backgrounds_is_the_darker_shade(self):
        css = read("style.css")
        self.assertIn("--color-secondary-text: #a8391a;", css)
        self.assertRegex(css, r"\.section-label \{[^}]*color: var\(--color-secondary-text\)")
        self.assertRegex(css, r"\.card-num \{[^}]*color: var\(--color-secondary-text\)")
        self.assertIn(".hero .section-label { margin-bottom: 0; color: var(--color-secondary); }", css)
        self.assertGreaterEqual(contrast("#a8391a", "#ffffff"), 4.5)
        self.assertGreaterEqual(contrast("#a8391a", "#f2f4fa"), 4.5)

    def test_coral_buttons_carry_dark_text_also_on_hover(self):
        css = read("style.css")
        self.assertIn(".btn-coral { background: var(--color-secondary); color: #1b1b1b; }", css)
        self.assertIn(".btn-coral:hover { background: #f2643f; color: #1b1b1b;", css)
        self.assertGreaterEqual(contrast("#1b1b1b", "#f2643f"), 4.5)

    def test_hidden_content_stays_in_the_accessibility_tree(self):
        css = read("style.css")
        self.assertIn(".visually-hidden", css)
        self.assertNotIn(".credits-table thead { display: none; }", css)
        self.assertIn(".skip-link:focus", css)

    def test_version_link_is_not_dimmed(self):
        self.assertNotRegex(read("style.css"), r"\.footer-version \{[^}]*opacity")

    def test_code_in_table_cells_wraps(self):
        self.assertIn(".prose td code { overflow-wrap: anywhere; }", read("style.css"))

    def test_prose_rules(self):
        css = read("style.css")
        self.assertIn(".prose markdown-accessiblity-table { display: block; }", css)
        self.assertIn(".prose p, .prose li, .prose blockquote { max-width: 70ch; }", css)
        self.assertIn(".hero-compact {", css)


class CreditsTable(unittest.TestCase):
    def test_rows_and_cells_keep_their_roles_when_the_grid_layout_is_used(self):
        table = re.search(r'<table class="credits-table".*?</table>', read("index.html"), re.S).group(0)
        self.assertIn('role="table"', table)
        self.assertEqual(table.count("<tr"), table.count('<tr role="row"'))
        self.assertEqual(table.count("<td"), table.count('<td role="cell"'))
        self.assertEqual(len(re.findall(r"<th\b", table)), table.count('<th role="columnheader"'))


class ProjectPageHeader(unittest.TestCase):
    def test_breadcrumb_replaces_the_project_label_and_matches_the_json_ld(self):
        page = read("templates/project.html")
        self.assertNotIn(">Project</span>", page)
        self.assertRegex(
            page,
            r'<nav aria-label="Breadcrumb" class="section-label">\s*<a href="\.\./">Open source</a> / '
            r'<span aria-current="page">\{\{name\}\}</span>\s*</nav>')

    def test_subtitle_is_a_benefit_line(self):
        self.assertIn('--subtitle "Find the code that is risky to change: complex and badly tested."',
                      read("scripts/render_all.sh"))


class StartPageHeader(unittest.TestCase):
    DESCRIPTION = ("Open source from konnek: fast-crap (CRAP metric), Coherence for Java, SuiteCRM webhooks, "
                   "a Claude Code skill for videos and an API guide.")
    TITLE = "konnek open source \u2013 integrations, tools and AI skills"

    def test_title_h1_and_product_line(self):
        page = read("index.html")
        self.assertIn(f"<title>{self.TITLE}</title>", page)
        self.assertIn(f'<meta property="og:title" content="{self.TITLE}">', page)
        self.assertIn(f'<meta name="twitter:title" content="{self.TITLE}">', page)
        hero = re.search(r'<header class="hero">.*?</header>', page, re.S).group(0)
        self.assertIn("<h1>konnek open source</h1>", hero)
        self.assertRegex(hero, r'<h1>.*?</h1>\s*<p class="hero-subtitle"><span class="brand">konnek</span> connects the tools your business already uses\.</p>')

    def test_descriptions_mention_fast_crap_and_stay_short(self):
        page = read("index.html")
        for tag in ('<meta name="description" content="', '<meta property="og:description" content="', '<meta name="twitter:description" content="'):
            self.assertIn(tag + self.DESCRIPTION + '">', page)
        self.assertLessEqual(len(self.DESCRIPTION), 160)

    def test_closing_band_is_timeless_and_has_two_buttons(self):
        band = re.search(r'<section class="dot-band">.*?</section>', read("index.html"), re.S).group(0)
        self.assertIn("<h2>Projects you can use today</h2>", band)
        self.assertNotIn("first", band.lower())
        self.assertEqual(['<a class="btn btn-primary" href="#projects">Projects</a>',
                          '<a class="btn btn-secondary" href="https://github.com/konnekde">GitHub</a>'],
                         re.findall(r'<a class="btn[^>]*>[^<]*</a>', band))


class StartPageProjects(unittest.TestCase):
    def test_project_card_is_linked_from_its_heading_in_a_capped_grid(self):
        page = read("index.html")
        self.assertIn('<div class="grid grid-projects">', page)
        self.assertIn('<h3><a href="fast-crap/">fast-crap</a></h3>', page)
        self.assertIn('Read about fast-crap</a>', page)
        self.assertIn('<h3><a href="suitecrm-webhook-addon/">suitecrm-webhook-addon</a></h3>', page)
        self.assertIn('Read about suitecrm-webhook-addon</a>', page)
        self.assertIn('<a href="https://github.com/konnekde/suitecrm-webhook-addon">GitHub</a>', page)
        self.assertNotIn(">Read more<", page)

    def test_card_styles(self):
        css = read("style.css")
        self.assertIn(".grid-projects { grid-template-columns: repeat(auto-fill, minmax(20rem, 1fr)); }", css)
        self.assertIn(".card p a { text-decoration: underline; }", css)

    def test_readme_toc_and_jump_targets_are_styled(self):
        css = read("style.css")
        self.assertIn(".prose :target { scroll-margin-top: 1rem;", css)
        self.assertIn(".toc {", css)


class IndexNow(unittest.TestCase):
    def test_key_file_contains_its_own_name(self):
        keys = [p for p in ROOT.glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}", p.stem)]
        self.assertEqual(1, len(keys))
        self.assertEqual(keys[0].stem, keys[0].read_text(encoding="utf-8"))
        self.assertIn(keys[0].stem, read(".github/workflows/render-projects.yml"))


class Workflow(unittest.TestCase):
    def setUp(self):
        self.workflow = read(".github/workflows/render-projects.yml")

    def test_actions_are_pinned_to_a_commit_and_no_checkout_persists_credentials(self):
        uses = re.findall(r"uses: (.*)", self.workflow)
        for action in uses:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
        self.assertEqual(sum("checkout@" in action for action in uses), self.workflow.count("persist-credentials: false"))

    def test_the_token_reaches_only_the_render_and_can_only_read(self):
        render = self.workflow[self.workflow.index("name: Render projects"):self.workflow.index("name: Link")]
        self.assertIn("GITHUB_TOKEN: ${{ github.token }}", render)
        self.assertEqual(1, self.workflow.count("${{ github.token }}"))
        self.assertIn("contents: read", self.workflow)
        self.assertNotIn("contents: write", self.workflow)

    # main only takes pull requests; the deploy key is the ruleset's bypass actor, the Actions app cannot be one
    # in a repository owned by a user.
    def test_only_the_push_gets_the_deploy_key_and_checks_the_host_key(self):
        push = self.workflow[self.workflow.index("name: Commit"):self.workflow.index("name: Notify")]
        self.assertIn("DEPLOY_KEY: ${{ secrets.RENDER_DEPLOY_KEY }}", push)
        self.assertEqual(1, self.workflow.count("secrets.RENDER_DEPLOY_KEY"))
        self.assertIn("StrictHostKeyChecking=yes", push)
        self.assertIn("github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl", push)
        self.assertIn('git push "git@github.com:${GITHUB_REPOSITORY}.git" HEAD:main', push)
        self.assertNotIn("x-access-token", self.workflow)

    def test_only_generated_paths_are_staged(self):
        self.assertNotIn("git add -A", self.workflow)
        self.assertIn(f"git add -- {' '.join(PROJECTS)} sitemap.xml index.html impressum_imprint.html 404.html", self.workflow)

    def test_every_push_renders_so_the_footer_version_follows_the_commit(self):
        self.assertNotIn("paths:", self.workflow)
        self.assertIn("fetch-depth: 0", self.workflow)

    def test_footer_of_the_hand_written_pages_is_stamped_after_the_render(self):
        self.assertLess(self.workflow.index("scripts/render_all.sh"), self.workflow.index("scripts/footer_version.py"))
        self.assertLess(self.workflow.index("scripts/footer_version.py"), self.workflow.index("git add --"))

    def test_the_render_commit_is_one_the_footer_version_skips(self):
        self.assertIn("git commit -m 'chore: render pages'", self.workflow)

    def test_dependabot_keeps_the_actions_current(self):
        config = read(".github/dependabot.yml")
        for line in ("package-ecosystem: github-actions", "interval: weekly", "prefix: chore"):
            self.assertIn(line, config)


if __name__ == "__main__":
    unittest.main()
