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
sources, and `make build-client` does the same explicitly. A build runs
`npm ci` when `package-lock.json` changed since the last install, then
`npm run build`, and records a hash of the sources in `build/.leika-sources`.
The Hatch build hook puts the client into every sdist and wheel, so an
installed wheel never rebuilds.

Node is pinned in `src/leika/client/.nvmrc`, which CI reads through
`setup-node`. Use that npm major version for any command that rewrites
`package-lock.json`: npm versions disagree about which optional packages belong
in a lockfile, and `npm ci` rejects a lockfile an older npm wrote.

Run `make generate` after changing message dataclasses, the package version,
or the pinned `lucide-static` version. It regenerates the TypeScript protocol,
the client's version file, and the `leika.Icon` enum and SVG archive, and
`make check-generated` fails when any of them is stale.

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

The Playwright suite in `tests/e2e` runs against the built client, building it
when stale; install Chromium once with `python -m playwright install chromium`.
Keep to the browser what needs a real page (rendering, gestures, DOM geometry
and connection lifecycle) and unit-test other rules in TypeScript next to their
source. Failure artifacts go under `test-results/` when capture is enabled.

`make docs` runs `scripts/check_docs.py`, which checks local links and compiles
every example and Markdown Python block, then builds `docs/` with Sphinx into
`docs/_build/html`, failing on any warning. The guides are Markdown through
MyST so they read well on GitHub. The API reference under `docs/api/` is
autodoc, so docstrings are its only source, but a new public name must be added
to its page there. CI publishes `main` to GitHub Pages and runs
`make linkcheck` on external links weekly.

## Minimum supported versions

Leika's floors in `pyproject.toml` are the versions Isaac Sim 5.1 pins:
WebSockets 12, Pillow 11.3 and Viser 0.2.11. Leika uses the WebSockets 12
server API, `websockets.legacy.server`, on every supported release; upstream
maintains it until November 2029 under its
[migration policy](https://websockets.readthedocs.io/en/stable/howto/upgrade.html).
Leika opens images only as PNG or JPEG, which keeps it clear of the decoders
with known vulnerabilities in old Pillow releases. CI's minimum-versions job
installs those versions on Python 3.10 and runs the unit tests and the Viser
pane browser tests; to reproduce it:

```bash
python -m pip install -c tests/constraints/isaac51.txt -e ".[dev]"
python -m pip check
```

## Client UI

Controls and app chrome use the shadcn/ui Base/Nova preset on Base UI,
styled after the Rex terminal app: grey window chrome with panes, tabs, menus
and the floating panel as rounded cards above it.
`src/leika/client/components.json` pins the preset, the neutral base color and
Lucide. The look lives in the theme tokens in `src/leika/client/src/index.css`.
The components in `src/leika/client/src/components/ui` are generated, then
trimmed to the variants and props the client uses; `slotted()` in
`src/leika/client/src/lib/utils.ts` builds their plain wrappers. After
`npm ci`, add one from the client directory with the pinned CLI, which runs
the local package rather than downloading one, and trim it the same way:

```bash
npm exec -- shadcn add <component>
```

The `shadcn` package stays pinned because `index.css` imports its Tailwind
support stylesheet. When its version or the preset changes, regenerate and
trim the components and update the package, theme tokens, licenses and
provenance together. Compose the generated primitives directly rather than through a
wrapper layer. `components/ui/status.tsx` comes from the separate shadcn.io
collection, which has no `shadcn add` path, so refreshing it means copying it
again. Record any further vendored component in
`src/leika/_licenses/shadcn-io-PROVENANCE.md`; `scripts/check_dist.py` requires
every notice in that directory in the wheel.

The docs site follows the client's look: `docs/conf.py` sets the client's
tokens as Furo's CSS variables, and `docs/_static/leika.css` restyles Furo's
components with them.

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
