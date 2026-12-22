# konnek open source

**konnek** connects the tools small and medium-sized businesses in Europe already use -- simple to
set up, hosted GDPR-compliant in Germany, with AI built in. Learn more at <https://konnek.de>.

This repository is the landing page of our open source space, published with GitHub Pages and served at **<https://konnek.tech>**
(also reachable at <https://konnekde.github.io>).

## Mission

While building konnek we create things that are useful beyond our own product. We share them here:

| Area | What |
|---|---|
| Integrations | Connectors and examples for linking your software -- especially European tools -- with konnek |
| Capabilities | Building blocks and interfaces that let other systems talk to konnek |
| Tools | Developer utilities we built for ourselves and found worth sharing |
| Skills | Reusable instructions and workflows for AI coding agents |

## Projects

| Page | What it is | Made from |
|---|---|---|
| [fast-crap](https://konnek.tech/fast-crap/) | CRAP metric for Java, PHP, JavaScript and TypeScript | README |
| [coherence](https://konnek.tech/coherence/) | Competing ways to do one job in a Java codebase | README |
| [suitecrm-webhook-addon](https://konnek.tech/suitecrm-webhook-addon/) | SuiteCRM webhooks for konnek | README |
| [video-skill](https://konnek.tech/video-skill/) | Claude Code plugin for explainer videos | README |
| [api-guidelines](https://konnek.tech/api-guidelines/) | Rules for the API of a small SaaS product | the page the project renders itself |

## Development

The site is static HTML. Every push to `main` publishes it, and `main` takes changes only through a pull request.

- **Written by hand:** `index.html`, `404.html`, `impressum_imprint.html` (legal notice, same as konnek.de), the shared
  `style.css`, `llms.txt` and `projects/`. Only the version link in the footers is set by `scripts/footer_version.py`.
- **Generated, do not edit:** the project folders such as `fast-crap/`. Change the project's own repository, its
  introduction in `projects/`, its texts in `scripts/render_all.sh`, or `templates/project.html`.

The workflow `Render project pages` renders all project pages every day and after every push to `main`, and commits what
changed. A new release or README therefore shows up within a day without any work here.

Styling follows the konnek website (Indigo `#2e3a8c` + Coral `#ff7a59`, light theme). Pages load nothing from other
hosts, and their Content Security Policy enforces that.

### Render the pages

```sh
python3 -m unittest discover -s scripts
GITHUB_TOKEN=$(gh auth token) scripts/render_all.sh ../api-guidelines/target/index.html
python3 -m http.server
```

The argument is the page that [api-guidelines](https://github.com/konnekde/api-guidelines) writes when you run
`python3 render/render.py` in it. Leave it out to keep that page as it is. The scripts need Python 3 and nothing else.

There are two kinds of project page:

| | From a README | From a page of its own |
|---|---|---|
| Script | `scripts/render_project.py` | `scripts/render_guide.py` |
| Used by | all other projects | api-guidelines |
| Content | `projects/<name>.intro.html`, then the README of the project's `main`, rendered by GitHub | the body of the finished HTML file |
| Images | copied from the project; SVGs only when they hold no script | none |
| Left out | badges and other images from other hosts | fonts and styles from other hosts |
| Style | `.prose` in `style.css` | the page's own CSS, nested below `.embedded` in `<name>/guide.css`, light colours, our fonts |

Both fill `templates/project.html`; lines between `{{#tool}}`, `{{#guide}}`, `{{#release}}` or `{{#no_release}}` and
their closing marks appear only for that kind of page. A project without a GitHub release gets no download button.

### Add a project

1. Add the call to `scripts/render_all.sh`. `--get-started` is the id of a README heading, `user-content-` and then the
   heading as in GitHub's link to it.
2. Write `projects/<name>.intro.html`: who it is for, when to use it, what you get.
3. Add a card to `index.html`, a row to the table above, lines to `llms.txt`, and the folder to `git add` in
   `.github/workflows/render-projects.yml`.
4. Add the name to `PROJECTS` in `scripts/test_site.py`. The tests then name every place that is still missing.
5. Render, look at the page at desktop and phone width, and commit the generated folder with the rest.
6. After the merge, set the page as the website of the project's GitHub repository.

### Diagrams

GitHub draws Mermaid diagrams in the browser, this site does not. A diagram in a README is shown as an SVG drawn
beforehand: `projects/<name>.diagrams/<hash>.svg`. When a diagram is new or has changed, the render warns with the file
name it expects, and the page links to GitHub until the file exists. To draw it, save the diagram as `diagram.mmd`,
change `LR` to `TB` so it fits a phone, add a line `accTitle: ...` (it becomes the alt text), and run:

```sh
npx @mermaid-js/mermaid-cli@11 -i diagram.mmd -c projects/mermaid.json -b transparent -o projects/<name>.diagrams/<hash>.svg
```

## Open source credits

Fonts are self-hosted from `fonts/` (no third-party requests) under the SIL Open Font License 1.1:

| Font | Used for | License |
|---|---|---|
| [Space Grotesk](https://github.com/floriankarsten/space-grotesk) | Headings, wordmark | [`fonts/OFL-SpaceGrotesk.txt`](fonts/OFL-SpaceGrotesk.txt) |
| [Outfit](https://github.com/Outfitio/Outfit-Fonts) | Body text | [`fonts/OFL-Outfit.txt`](fonts/OFL-Outfit.txt) |

Contact: <info@konnek.de>
