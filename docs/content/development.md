---
title: Development
description: Setup, builds, checks, supported versions, the client's UI conventions and releases, for contributors.
---

## Environment

Develop in one environment with Python 3.10 or newer and Node.js 24, such as
a conda environment:

```bash
conda create -n leika -c conda-forge python=3.13 nodejs=24
conda activate leika
make install   # pip install -e ".[dev]", then build the browser client
```

Make targets run their tools from the active environment; `make help` lists
them.

## Building the client

The client builds into `src/leika/client/build/`: `index.html` and the
content-hashed files it loads, in `assets/` (see
[Architecture](architecture.md)). In a source checkout, the server rebuilds
the client on start when an output is missing or the sources changed;
`make build-client` does the same. A build runs `npm ci` if
`package-lock.json` changed since the last install, then `npm run build`, and
records the sources' hash, sizes and modification times in
`build/.leika-sources`, so later checks read the sources only when their
sizes or times change. The Hatch build hook puts the built client, without
its sources, into every sdist and wheel, so an installed package never
rebuilds.

`src/leika/client/.nvmrc` pins Node, and CI reads it through `setup-node`.
Rewrite `package-lock.json` only with that Node's npm major version: npm
versions disagree on which optional packages a lockfile lists, and `npm ci`
rejects a lockfile an older npm wrote.

After changing a message dataclass, the package version or the pinned
`lucide-static` version, run `make generate`. It regenerates the TypeScript
protocol, the client's version file, and the `leika.Icon` enum and SVG
archive; `make check-generated` fails when any of them is stale.

## Checks

```bash
make lint typecheck check-generated client-test test docs  # Every change.
make test-e2e  # Browser-facing changes.
make package   # Packaging changes.
make gallery   # Visual client changes or gallery entries.
```

CI runs the first two lines on every pull request and `make package` on each
published release. `make package` builds the sdist and wheel into `dist/`
and checks them with `scripts/check_dist.py` and `twine check --strict`. Unit
tests must pass without the optional plotting libraries unless marked
`plotly` or `matplotlib`.

`make test-e2e` runs the Playwright suite in `tests/e2e` against the built
client, rebuilding it when stale; install Chromium once with
`python -m playwright install chromium`. Test in the browser only what needs a
real page (rendering, gestures, DOM geometry, connection lifecycle), and
unit-test other rules in TypeScript beside their source. Failure artifacts go
to `test-results/` when capture is enabled.

For checking changes by hand and debugging, `examples/all_features.py` serves
every pane type, control and feature across four pages, including a Stress
page of worst-case data. It is a development tool, not a user example, so
neither the README nor the home page lists it.

## Documentation

`docs/build.py` generates the site: pages with `markdown-it-py`, code with
Pygments and the API reference from docstrings with griffe. `make docs`
builds the site into `docs/_build/site`, then runs `scripts/check_docs.py`:
it checks every internal link and anchor on the built site, compiles every
example and every Python block in the pages, the README, `CONTRIBUTING.md`
and the agent skill, and checks those three files' local links.
`make docs-serve` serves the site at `http://127.0.0.1:8000/leika/` and
rebuilds and reloads open pages when a page, the theme, a static file or a
docstring changes. `make linkcheck` also checks external links, which CI does
weekly. CI publishes `main` to GitHub Pages.

- **Pages** are Markdown files in `docs/content/`, each published at the same
  path with `.html`. Front matter is flat `key: value` lines: `title` and a
  one-sentence `description`, both required; optionally `nav`, a shorter
  navigation label, and `include`, a file whose text, without its first
  heading, opens the body (the changelog includes `CHANGELOG.md`). Sections
  are `##` headings.
- **Navigation**: `docs/content/nav.json` orders the sections and their
  pages, and with them the previous and next links. The build fails on a
  page it doesn't list.
- **Links** are relative paths to pages' Markdown files
  (`[Pages and panes](panes.md#pages)`), to `docs/_static/` files, or to any
  repository file, which becomes a GitHub link. Link an API entry by its
  dotted path, wherever it is documented:
  ``[`add_slider()`](leika.GuiApi.add_slider)``. A link to a missing page,
  file, heading or API entry fails the build.
- **Headings** get GitHub's anchors (`## Bounds on browser input` is
  `#bounds-on-browser-input`); `## Heading {#anchor}` sets one explicitly.
- **Callouts** are GitHub's: quotes opening with `[!NOTE]`, `[!TIP]`,
  `[!WARNING]` or `[!CAUTION]`.
- **HTML** passes through, as in the gallery's cards; its `href`, `src` and
  `srcset` links resolve like Markdown's. A `<picture>` of
  `_static/NAME-light.png` gets a clip laid over it when `NAME-light.mp4` and
  `NAME-dark.mp4` sit beside it, which plays in a loop unless the reader
  prefers reduced motion. A clip opens on its picture, with at most a cursor
  added, so it takes over without a jump.
- **The API reference** is the pages in `docs/content/api/`. A line
  `::: leika.Name` renders that object's signature, Google-style docstring
  sections and documented public members, each anchored at its dotted path;
  `inherited` adds documented inherited members, and `exclude=a,b` drops
  members. `docs/apidoc.py` converts the reStructuredText docstrings read
  well in (` ``literal`` `, `text::` literal blocks, `.. attribute::` blocks,
  roles such as `:meth:`), and a reference it cannot resolve fails the build.
  Every new public name needs a directive on one of these pages.
- **The theme** is `docs/theme/`: `page.html`, the `string.Template` for
  every page; `site.css`, in the client's `index.css` tokens and names, so
  search looks like the command palette and code like a pane, light or dark
  by the system setting; and `site.js`, for search, copying code, playing
  clips, rustling the home page's petals and turning the brand mark when
  clicked, a turn that a few lines in each page's head carry across pages.
  Pages read in full without the script. The sidebar holds the brand, search
  and the nav, whose sections only space separates. The home page's title is
  Leika's name and tagline over its blurred, grained logo, whose petals fan
  open, then flutter, and rustle where a mouse sweeps across them.
- **Other outputs** are each page's Markdown beside its HTML, with absolute
  links, named for agents in the page's
  `<link rel="alternate" type="text/markdown">`; `llms.txt`, the pages and
  their descriptions; `llms-full.txt`, every page in one file;
  `search.json`, every section's URL and text, for the search box; and
  `sitemap.xml`. Old URLs still resolve: pages keep their paths, such as
  `api/gui.html`, and removed pages, Sphinx's index pages among them,
  redirect.
- **The agent skill**, `skills/leika/SKILL.md`, teaches coding agents to use
  Leika, and the home page says how to install it. It shows the API, so a
  change to a call it shows changes the skill too.

## Minimum supported versions

The floors in `pyproject.toml`, WebSockets 12, Pillow 11.3 and Viser 0.2.11,
are the versions Isaac Sim 5.1 pins.

- Leika uses the WebSockets 12 API, `websockets.legacy`, on every supported
  release; upstream maintains it until November 2029 under its
  [migration policy](https://websockets.readthedocs.io/en/stable/howto/upgrade.html).
- Leika uses Pillow only to encode JPEG, never to decode, which keeps it clear
  of the decoder vulnerabilities in old Pillow releases.

CI's minimum-versions job installs these versions on Python 3.10 and runs the
unit tests and the Viser pane browser tests. To reproduce it:

```bash
python -m pip install -c tests/constraints/isaac51.txt -e ".[dev]"
python -m pip check
```

## Client UI

The window chrome is gray; the panes and the control panel, docked or
floating, are rounded cards above it. Pills and round buttons are
`--leika-header-control` tall, and a folder's title is a pill above its
outlined rows. Folder titles and the page's name take a label's weight.
Menus, popovers, dialogs and toasts float with the floating panel's 8px
corners and shadow (`FLOATING_SURFACE` in
`src/leika/client/src/components/ui/popup.ts`); tooltips keep shadcn's. The
panes share that radius, so a docked or peeking panel meets their corners; a
menu's items take it less their 4px inset.

Controls are the shadcn/ui Base/Nova preset on Base UI at shadcn's sizes,
restyled in the shell's materials
(`src/leika/client/src/components/ui/surface.ts`):

- **Fields**, which the viewer types into or picks from (text, number,
  select and color rows), are the card's fill inside a quiet edge
  (`field-edge`), opaque so joined fields share one. Read-only values sit in
  the well.
- **Buttons** lift off their surface on a soft shadow
  (`--leika-shadow-lift`); inverse ones are filled with the accent. Icon
  buttons are round; bare ones hover with the shell's round `--leika-tint`.
- **Toggles** are button-high segments of a tab bar in their own well:
  raised while on; while off, their label is quieter and tinted under the
  pointer.
- A row's buttons and toggles are separate controls, set apart.
- Buttons, boxes, radios, switches and slider thumbs share the field's edge,
  so every control has one outline.
- Every control, the shell's included, marks keyboard focus with one ring
  (`focus-ring`); the panel's scrollers keep it in view (`scroll-py-2`).

Control corners follow `--radius`. Every rounded corner is a squircle
(`corner-shape`, in Chromium), its radius scaled by `--leika-corner-scale` to
keep a round corner's softness, so pills are continuous capsules; circles
(round buttons, radios, thumbs, the color pointer) take `corner-round`.
Browsers without `corner-shape` draw round corners at the unscaled radii.

`src/leika/client/src/index.css` holds the theme tokens: base rules give
every corner its shape and the shell its type weights and tabular figures;
`--leika-pane-*` and `--leika-panel-radius` size the shell's cards; and
`--leika-field`, `--leika-field-edge`, `--leika-well` and `--leika-raised`
are the controls' materials.

A row's label column is 6rem, or 35% of a stack of rows too narrow to leave
the controls room. The stack, a size container (`guiRowStackClassName` in
`src/leika/client/src/components/guiLabelStyles.ts`), sizes the column, not
the row, so every row in a folder, popout or dialog, a mini form's row beside
its send button included, starts and ends its controls at the same edges.

Spacing is on a 4px grid: 8px steps for layout, 4px for fine steps. The
panel has 12px margins, and a floating panel sits 16px from the canvas's
edges; folder outlines and popouts inset their rows 8px. Rows, a label and
its controls, and the header's controls are 8px apart, except the page's
name, 4px from the mark's round button. A row's buttons and toggles, and a
send or reset button beside its field, are 4px apart. Inside a control,
shadcn's insets and radius stay.

`src/leika/client/components.json` pins the preset, the neutral base color
and Lucide. The components in `src/leika/client/src/components/ui` are
generated, then trimmed to the variants and props the client uses;
`slotted()` in `src/leika/client/src/lib/utils.ts` builds their plain
wrappers. Compose them directly, not through a wrapper layer. To add one,
run the pinned CLI from the client directory after `npm ci` (it runs the
local package, downloading nothing), then trim the result the same way:

```bash
npm exec -- shadcn add component_name
```

`shadcn` stays pinned because `index.css` imports its Tailwind support
stylesheet. When its version or the preset changes, regenerate and trim the
components and update the package, theme tokens, licenses and provenance
together. Record any component vendored from elsewhere, with its license and
provenance, in `src/leika/_licenses/`; `scripts/check_dist.py` requires every
notice there in the wheel.

## Releases

Bump `__version__` in `src/leika/__init__.py`, add the dated entry to
`CHANGELOG.md`, run `make generate` and, after visual changes,
`make gallery`. Commit the results, run the checks above, then tag and
publish a GitHub release:

```bash
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
gh release create vX.Y.Z --title "vX.Y.Z"
```

Publishing the release runs `.github/workflows/package.yml`: it checks that
the tag is `v` plus `leika.__version__`, runs `make package`, installs the
wheel and the sdist into fresh environments and serves the page from each,
then uploads both to PyPI through Trusted Publishing. PyPI releases are
immutable, so fix a mistake with the next patch version.
