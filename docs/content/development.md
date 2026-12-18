---
title: Development
description: Set up the environment, build the browser client and the docs, run the checks and make a release.
---

This page is for contributors: setting up the environment, building the
browser client, running the checks, the minimum supported versions, the
client's UI stack and making a release.

## Environment

Develop in one environment with Python 3.10 or newer and Node.js 24, for
example a conda environment:

```bash
conda create -n leika -c conda-forge python=3.13 nodejs=24
conda activate leika
make install   # pip install -e ".[dev]", then build the browser client
```

Every Make target runs its tools from the active environment; `make help`
lists them.

## Building the client

The server serves the page `src/leika/client/build/index.html` and the files it
loads from `build/assets/` under content-hashed names: its script, stylesheet
and fonts, and the Markdown preview's worker, each script and stylesheet with
a Brotli copy beside it. In a source checkout, a server
rebuilds the client before starting when an output is missing or its sources
changed since the last build, and `make build-client` does the same
explicitly. A build runs `npm ci` when `package-lock.json` changed since the
last install, then `npm run build`, and records a hash of the sources in
`build/.leika-sources`, with their sizes and modification times, so a later
check reads the sources only when those changed. The Hatch build hook puts the built client, without
its sources, into every sdist and wheel, so an installed package never
rebuilds.

Node is pinned in `src/leika/client/.nvmrc`, which CI reads through
`setup-node`. Use the npm major version that ships with that Node for any
command that rewrites `package-lock.json`: npm versions disagree about which
optional packages belong in a lockfile, and `npm ci` rejects a lockfile an
older npm wrote.

Run `make generate` after changing message dataclasses, the package version,
or the pinned `lucide-static` version. It regenerates the TypeScript protocol,
the client's version file, and the `leika.Icon` enum and SVG archive, and
`make check-generated` fails when any of them is stale.

## Checks

```bash
make lint typecheck client-test test docs  # Before every change.
make test-e2e  # Browser-facing changes.
make package   # Packaging changes.
make gallery   # Visual client or gallery-registry changes.
```

For checking a change by hand and debugging, `examples/all_features.py` serves
every pane type, control and feature across four pages, with a Stress page of
worst-case data. It is a development tool, not a user example, so the README
and the distributions leave it out.

CI runs the first two lines on every pull request, and `make package` when a
release is published. Unit tests must work without the optional plotting
libraries unless marked `plotly` or `matplotlib`. `make package` builds the
sdist and wheel into `dist/` and checks them with `scripts/check_dist.py` and
`twine check --strict`.

The Playwright suite in `tests/e2e` runs against the built client, building it
when stale; install Chromium once with `python -m playwright install chromium`.
Keep to the browser what needs a real page (rendering, gestures, DOM geometry
and connection lifecycle) and unit-test other rules in TypeScript next to their
source. Failure artifacts go under `test-results/` when capture is enabled.

## Documentation

The site is built by `docs/build.py`, a small generator in Python: Markdown
pages through `markdown-it-py`, code highlighted by Pygments and the API
reference read from docstrings by griffe. `make docs` builds it into
`docs/_build/site` and runs `scripts/check_docs.py`, which checks every
internal link and anchor on the built site, compiles every example and every
Python block in the pages and the README, and checks the README's local links.
`make docs-serve` serves the site at `http://127.0.0.1:8000/leika/` and
rebuilds and reloads open pages when a page, the theme, a static file or a
docstring changes. `make linkcheck` checks external links too, which CI does
weekly; CI publishes `main` to GitHub Pages.

- **Pages** are Markdown files in `docs/content/`, one per page, published at
  the same path with `.html`. Each starts with front matter of flat
  `key: value` lines: `title` and a one-sentence `description` (both
  required), `nav` for a shorter label in the navigation, and `include` for
  a file whose text becomes the body, without its first heading (the home
  page shows `README.md` and the changelog `CHANGELOG.md`). The body starts
  below the title, with `##` sections.
- **Navigation** is `docs/content/nav.json`, its sections and their pages in
  order; the build fails on a page it does not list. Previous and next links
  follow it.
- **Links** are relative paths to other pages' Markdown files
  (`[Pages and panes](panes.md#pages)`), to `docs/_static/` files or to any
  file in the repository, which becomes a link to GitHub. An API entry is
  linked by its dotted path, as in
  ``[`add_slider()`](leika.GuiApi.add_slider)``, wherever it is documented.
  A link to a missing page, file, heading or API entry fails the build.
- **Headings** get GitHub's anchors (`## Bounds on browser input` is
  `#bounds-on-browser-input`); `## Heading {#anchor}` sets one explicitly.
- **Callouts** are quotes that open with `[!NOTE]`, `[!TIP]`, `[!WARNING]` or
  `[!CAUTION]`, as on GitHub.
- **HTML** passes through, as in the gallery's cards, and its `href`, `src`
  and `srcset` links resolve like Markdown's.
- **The API reference** is the pages in `docs/content/api/`. A line
  `::: leika.Name` renders that object from its docstrings: its signature,
  its Google-style sections and its documented public members, each anchored
  at its dotted path. `inherited` adds the documented members it inherits,
  and `exclude=a,b` drops members. Docstrings may use the reStructuredText
  they read well in (` ``literal`` `, `text::` literal blocks,
  `.. attribute::` blocks and roles such as `:meth:`), which
  `docs/apidoc.py` converts; a reference it cannot resolve fails the build.
  A new public name needs its directive on one of these pages.
- **The theme** is `docs/theme/`: `page.html`, a `string.Template` for every
  page, `site.css`, in Leika's own tokens, named as the client's `index.css`
  names them, so search looks like the command palette and code like a pane,
  light and dark by the system's setting, and `site.js`, the site's only
  script, for search and copying code. Pages read in full without it. The
  sidebar holds the brand, search and the nav, whose sections space alone sets
  apart; the home page's title is Leika's name and tagline over its logo,
  blurred and grained, whose petals fan open and then flutter.
- **For agents**, the build writes each page's Markdown beside its HTML, with
  absolute links, and names it in the page's
  `<link rel="alternate" type="text/markdown">`; `llms.txt`, an index of
  the pages with their descriptions; `llms-full.txt`, every page in one file;
  `search.json`, every section with its URL and text, which the search box
  reads; and `sitemap.xml`. Sphinx's old URLs, such as `api/gui.html`, are
  the same paths, and its index pages redirect.

## Minimum supported versions

Leika's floors in `pyproject.toml` are the versions Isaac Sim 5.1 pins:
WebSockets 12, Pillow 11.3 and Viser 0.2.11. Leika uses the WebSockets 12
server API, `websockets.legacy.server`, on every supported release; upstream
maintains it until November 2029 under its
[migration policy](https://websockets.readthedocs.io/en/stable/howto/upgrade.html).
Leika uses Pillow only to encode JPEG, never to decode, which keeps it
clear of the decoders with known vulnerabilities in old Pillow releases. CI's
minimum-versions job installs those versions on Python 3.10 and runs the unit
tests and the Viser pane browser tests; to reproduce it:

```bash
python -m pip install -c tests/constraints/isaac51.txt -e ".[dev]"
python -m pip check
```

## Client UI

The app has gray window chrome with the panes and the control panel, docked or
floating, as rounded cards above it, pills and round buttons
`--leika-header-control` tall, and a folder's title a pill above its outlined
rows. Folder titles and the page's name take a label's weight. Menus, popovers,
dialogs and toasts float as the floating panel does, with its corners and
floating shadow (`FLOATING_SURFACE` in
`src/leika/client/src/components/ui/popup.ts`); tooltips keep shadcn's.

Controls use the shadcn/ui Base/Nova preset on Base UI, restyled in the shell's
materials at shadcn's sizes (`src/leika/client/src/components/ui/surface.ts`).
A field, which the viewer types into or picks from (text, number, select and
color rows), is the card's fill inside a quiet edge (`field-edge`), opaque so
joined fields share one; a read-only value sits in the well. A button shares
the field's edge and lifts off its surface on a soft shadow
(`--leika-shadow-lift`), and an inverse one is filled with the accent; icon
buttons are round, and bare ones hover with the shell's round `--leika-tint`.
A toggle is a segment of a tab bar in a well of its own, a button's
height: raised while on, its label quieter and tinted under the pointer while
off. A row's buttons and toggles are each their own control, apart. Boxes,
radios, switches and slider thumbs take the field's edge too, so every
control has one outline. Every control, the shell's included, marks keyboard
focus with one ring (`focus-ring`), and the panel's scrollers keep it in view
(`scroll-py-2`). Corners follow `--radius`. Every rounded corner is a squircle
(`corner-shape`, in Chromium), its radius scaled by `--leika-corner-scale` to
keep a round corner's softness, so pills are continuous capsules; circles
(round buttons, radios, thumbs, the color pointer) take `corner-round`.
Browsers without `corner-shape` draw round corners at the unscaled radii. The
look lives in the theme tokens in `src/leika/client/src/index.css`, where base
rules give every corner its shape and the shell its type weights and tabular
figures, `--leika-pane-*` and `--leika-panel-radius` size its cards, and
`--leika-field`, `--leika-field-edge`, `--leika-well` and `--leika-raised` are
the controls' materials.

A row sets its label in a column beside its controls: 6rem, or 35% of a
stack of rows too narrow to leave the controls room. The column is sized from
the stack, a size container (`guiRowStackClassName` in
`src/leika/client/src/components/guiLabelStyles.ts`), not from the row, so
every row in a folder, popout or dialog starts and ends its controls at the
same edges, a mini form's row beside its send button included.

The shell's spacing sits on a 4px grid: 8px steps for layout and 4px for fine
steps. The panel has 12px margins, and a floating panel starts 16px from the
canvas's edges; folder outlines and popouts set their rows 8px in; rows, a
label and its controls, and the header's controls are 8px apart, except the
page's name, 4px from the mark's round button; a row's buttons and toggles,
and a send or reset button beside its field, 4px. Panes, the panel, menus,
dialogs and toasts share one 8px corner radius, so a docked or peeking panel
meets the panes' corners, and a menu's items take it less their 4px inset.
Inside a control, shadcn's own insets and radius stay.

`src/leika/client/components.json` pins the preset, the neutral base color and
Lucide. The components in `src/leika/client/src/components/ui` are generated,
then trimmed to the variants and props the client uses; `slotted()` in
`src/leika/client/src/lib/utils.ts` builds their plain wrappers. Compose them
directly rather than through a wrapper layer. After `npm ci`, add one from the
client directory with the pinned CLI, which runs the local package rather than
downloading one, and trim it the same way:

```bash
npm exec -- shadcn add component_name
```

The `shadcn` package stays pinned because `index.css` imports its Tailwind
support stylesheet. When its version or the preset changes, regenerate and trim
the components and update the package, theme tokens, licenses and provenance
together. Record a component vendored from anywhere else with its license and
provenance in `src/leika/_licenses/`; `scripts/check_dist.py` requires every
notice in that directory in the wheel.

## Releases

Bump `__version__` in `src/leika/__init__.py`, add the dated entry to
`CHANGELOG.md`, run `make generate` and, after visual changes, `make gallery`.
Commit the results, run the checks above, then tag and publish a GitHub
release:

```bash
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --title "vX.Y.Z"
```

Publishing the release runs `.github/workflows/package.yml`. It checks that the
tag is `v` followed by `leika.__version__`, runs `make package`, installs the
wheel and the sdist into fresh environments and serves the page from each, and
then uploads both to PyPI through Trusted Publishing. PyPI releases are
immutable: a mistake means moving to the next patch version.
