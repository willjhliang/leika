# Development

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

The server serves `src/leika/client/build/index.html`. In a source checkout, a
server rebuilds it before starting when it is missing or older than the client
sources; `make build-client` does the same explicitly. A build runs `npm ci`
when `package-lock.json` changed since the last install, then `npm run build`,
and records a hash of the sources in `build/.leika-sources`. It needs `npm`
from Node.js 24 on `PATH`. The Hatch build hook puts the client into every
sdist and wheel, so an installed wheel never rebuilds.

Node is pinned in `src/leika/client/.nvmrc`, which CI reads through
`setup-node`. Use that npm major version for any command that rewrites
`package-lock.json`: npm versions disagree about which optional packages belong
in a lockfile, and `npm ci` rejects a lockfile an older npm wrote.

## Generated files

Run `make generate` after changing message dataclasses, the package version,
or the pinned `lucide-static` version. It regenerates the TypeScript protocol,
the client's version file, and the `leika.Icon` enum and SVG archive.
`make check-generated` fails instead of writing when any of them is stale.

## Checks

```bash
make lint
make typecheck
make client-test
make test
make docs
make test-e2e
make package
make gallery  # After visual client or gallery-registry changes.
```

Run through `make docs` before opening a change; add `make test-e2e` for
browser-facing changes and `make package` for packaging changes. CI runs these
targets on every pull request. Unit tests must work without the optional
plotting libraries unless marked `plotly` or `matplotlib`. `make package`
builds the sdist and wheel into `dist/`, each with the built client and without
its sources, and checks them with `scripts/check_dist.py` and
`twine check --strict`.

## Browser tests

The Playwright suite in `tests/e2e` runs against the built client, building it
when stale. Install Chromium before the first run:

```bash
python -m playwright install chromium
```

Keep to the browser what needs a real page: rendering, gestures, DOM geometry
and connection lifecycle. Rules that do not, such as the control panel's
layout persistence, are unit-tested in TypeScript next to their source.
Failure artifacts go under `test-results/` when capture is enabled.

## Documentation

`make docs` runs `scripts/check_docs.py`, which checks local links in the
Markdown and reStructuredText pages and compiles every example and Markdown
Python block, then builds `docs/` with Sphinx into `docs/_build/html`. The
narrative pages are Markdown through MyST so they read well on GitHub; the API
reference under `docs/api/` is reStructuredText driven by autodoc, so public
docstrings are its only source. A new public class or method must be added to
the matching page in `docs/api/`, since autodoc does not discover it. The build
uses `-W`, so a warning such as a broken cross-reference fails it. CI publishes
`main` to GitHub Pages through `.github/workflows/docs.yml`, and runs
`make linkcheck` on external links weekly.

## Minimum supported versions

Leika runs inside Isaac Sim 5.1, which pins WebSockets 12, Pillow 11.3
and Viser 0.2.11; those are Leika's floors in `pyproject.toml`. Leika uses the
WebSockets 12 server API, `websockets.legacy.server`, on every supported
WebSockets release; upstream maintains that API until November 2029 under its
[migration policy](https://websockets.readthedocs.io/en/stable/howto/upgrade.html).
Leika opens images only as PNG or JPEG, which keeps it clear of the decoders
with known vulnerabilities in old Pillow releases. To reproduce the simulator's
versions:

```bash
python -m pip install -c tests/constraints/isaac51.txt -e ".[dev]"
python -m pip check
```

CI's minimum-versions job does this on Python 3.10, then runs the unit tests
and the Viser pane browser tests.

## Client UI

Controls and app chrome use the stock shadcn/ui Base/Nova preset on Base UI,
styled after the Rex terminal app: grey window chrome with panes, tabs, menus
and the floating panel as rounded cards above it.
`src/leika/client/components.json` pins the preset, the neutral base color and
Lucide. The look lives in the theme tokens in `src/leika/client/src/index.css`
(surfaces, the platform-first font stack with Geist as the bundled fallback,
the radius scale, pane geometry and the two shadow elevations), so the
generated components in `src/leika/client/src/components/ui` stay stock. After
`npm ci`, add or refresh one from the client directory with the pinned CLI,
which runs the local package rather than downloading one:

```bash
npm exec -- shadcn add <component>
```

The `shadcn` package stays pinned because `index.css` imports its Tailwind
support stylesheet. When its version or the preset changes, regenerate the
components and update the package, theme tokens, licenses and provenance
together. Keep to this one component framework, and compose the generated
primitives directly rather than through a wrapper layer.

`components/ui/status.tsx` is vendored from the separate shadcn.io collection,
which has no `shadcn add` path, so refreshing it means copying it again. Record
any further vendored component in
`src/leika/_licenses/shadcn-io-PROVENANCE.md`; `scripts/check_dist.py` requires
every notice in that directory in the wheel.

## Extending the implementation

Start with the ownership map in [Architecture](architecture.md#code-organization).
Keep `leika`'s top-level exports and documented method signatures as the public
boundary; consumers of internal helpers should import their owning module.

- For a new pane renderer, prepare and validate the source in a shared Python
  helper, publish a typed pane message, and add the browser renderer to
  `PaneContent` in `ViewportPaneHost.tsx`. Keep renderer lifecycle details out of workspace
  gestures and use the pane property transaction for synchronized updates.
- For GUI or viewport state transitions, add actions to the corresponding
  session factory. Unit tests can construct `createGuiState()` or
  `createViewportState(storage)` directly; use browser tests for mounting,
  rendering, gestures, and connection lifecycle.
- For HTTP changes, put host and origin decisions in `HttpRequestPolicy`,
  retained runtime content in `HttpAssetRegistry`, and response and static-file
  behavior in `HttpRequestHandler`.
- For new wire messages, update the Python schema, run `make generate`, and
  cover both replay and live dispatch.

## Releases

Bump `__version__` in `src/leika/__init__.py`, add the dated entry to
`CHANGELOG.md`, run `make generate` (the client's version file follows
`__version__`) and, after visual changes, `make gallery`. Commit the results,
run the checks above, then tag and publish a GitHub release:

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
