"""Check the built documentation site's links, and compile shipped Python snippets.

    python scripts/check_docs.py             # after python docs/build.py
    python scripts/check_docs.py --external  # also request every external link

Internal links and their anchors are checked on the built site
(``docs/_build/site``), in the HTML pages and in the Markdown copies, whose
links are absolute. Local links in the repository's own Markdown (the README,
CONTRIBUTING and the agent skill) are checked as files. Every Python block in
that Markdown and in the pages' sources must compile, as must every example.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "_build" / "site"
SITE_URL = "https://willjhliang.github.io/leika/"
_EXTERNAL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_HTML_LINK = re.compile(r"\b(?:href|src)\s*=\s*([\"'])(.*?)\1", re.IGNORECASE)
_SITE_LINK = re.compile(r"\b(href|src|srcset)=\"([^\"]*)\"")
_ID = re.compile(r"\bid=\"([^\"]*)\"")
_BASE = re.compile(r"<base href=\"([^\"]*)\"")
_MARKDOWN_URL = re.compile(re.escape(SITE_URL) + r"[^\s)>\"'`]*")

_MARKDOWN = MarkdownIt("commonmark")
# Keep destinations as written: the default percent-encodes them, which hides
# the backslashes and drive letters the check rejects.
_MARKDOWN.normalizeLink = lambda url: url


def _markdown_blocks(text: str) -> tuple[list[str], list[str]]:
    """Return a Markdown file's link targets and its Python code blocks."""
    env: dict = {}
    tokens = _MARKDOWN.parse(text, env)
    targets = [reference["href"] for reference in env.get("references", {}).values()]
    snippets: list[str] = []
    for token in (child for block in tokens for child in (block, *(block.children or ()))):
        if token.type == "link_open":
            targets.append(str(token.attrs["href"]))
        elif token.type == "image":
            targets.append(str(token.attrs["src"]))
        elif token.type in {"html_block", "html_inline"}:
            targets.extend(
                html.unescape(match.group(2)) for match in _HTML_LINK.finditer(token.content)
            )
        elif token.type == "fence" and token.info.strip().lower() in {"python", "py"}:
            snippets.append(token.content)
    return targets, snippets


def _local_target_error(source: Path, raw_target: str, root: Path) -> str | None:
    target = html.unescape(raw_target.strip())
    if not target or target.startswith(("#", "//")):
        return None
    if _WINDOWS_ABSOLUTE.match(target):
        return f"absolute local target {target}"
    if _EXTERNAL_SCHEME.match(target):
        return None
    if "\\" in target:
        return f"non-portable local target {target}"

    target = unquote(target.split("#", 1)[0].split("?", 1)[0])
    if not target:
        return None
    candidate = Path(target)
    if candidate.is_absolute():
        return f"absolute local target {target}"

    resolved = (source.parent / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        return f"local target escapes repository: {target}"
    if not resolved.is_file():
        return f"missing regular file: {target}"
    return None


def _source_errors(root: Path) -> tuple[list[Path], list[str]]:
    """Check the repository Markdown's local links, and the Python blocks in it and the pages.

    The pages' links are resolved by the site build, which fails on a broken one.
    """
    own = (root / "README.md", root / "CONTRIBUTING.md", root / "skills" / "leika" / "SKILL.md")
    linked = [path for path in own if path.is_file()]
    content = root / "docs" / "content"
    pages = sorted(content.rglob("*.md")) if content.is_dir() else []
    errors: list[str] = []
    for source in [*linked, *pages]:
        name = source.relative_to(root).as_posix()
        targets, snippets = _markdown_blocks(source.read_text(encoding="utf-8"))
        if source in linked:
            for target in dict.fromkeys(targets):
                error = _local_target_error(source, target, root)
                if error is not None:
                    errors.append(f"{name}: {error}")
        for number, snippet in enumerate(snippets, 1):
            try:
                compile(snippet, f"{source}#python-{number}", "exec")
            except SyntaxError as error:
                errors.append(f"{name} Python block {number}: {error}")
    return [*linked, *pages], errors


def _site_errors(site: Path) -> tuple[int, list[str], set[str]]:
    """Check every internal link and anchor of a built site; return its external links too."""
    pages = sorted(site.rglob("*.html"))
    ids = {path: set(_ID.findall(path.read_text(encoding="utf-8"))) for path in pages}
    errors: list[str] = []
    external: set[str] = set()

    def check(source: Path, url: str, base: Path) -> None:
        if url.startswith(SITE_URL):
            url = url[len(SITE_URL) :]
            base = site
        elif _EXTERNAL_SCHEME.match(url) or url.startswith("//"):
            if url.startswith(("http://", "https://")):
                external.add(url)
            return
        parts = urlsplit(url)
        path = unquote(parts.path)
        name = source.relative_to(site).as_posix()
        if path.startswith("/"):
            errors.append(f"{name}: root-relative link {url}")
            return
        target = (base / path).resolve() if path else source.resolve()
        if target.is_dir():
            target = target / "index.html"
        if not target.is_relative_to(site.resolve()) or not target.is_file():
            errors.append(f"{name}: broken link {url}")
            return
        if parts.fragment:
            anchors = ids.get(target.with_suffix(".html") if target.suffix == ".md" else target)
            if anchors is not None and unquote(parts.fragment) not in anchors:
                errors.append(f"{name}: no anchor #{parts.fragment} in {url}")

    for page in pages:
        text = page.read_text(encoding="utf-8")
        base = site if _BASE.search(text) else page.parent
        for attribute, value in _SITE_LINK.findall(_BASE.sub("", text)):
            urls = [c.split()[0] for c in value.split(",")] if attribute == "srcset" else [value]
            for url in urls:
                url = html.unescape(url)
                if url.startswith("#"):
                    if len(url) > 1 and unquote(url[1:]) not in ids[page]:
                        errors.append(f"{page.relative_to(site).as_posix()}: no anchor {url}")
                elif url:
                    check(page, url, base)
    markdown = sorted({*site.rglob("*.md"), *site.glob("*.txt")})
    for page in markdown:
        for url in _MARKDOWN_URL.findall(page.read_text(encoding="utf-8")):
            check(page, url.rstrip(".,:;"), site)
    return len(pages) + len(markdown), errors, external


def _external_errors(urls: set[str]) -> list[str]:
    """Request each external URL, HEAD first and GET where a server refuses HEAD."""

    def fetch(url: str) -> str | None:
        last = ""
        for method in ("HEAD", "GET"):
            request = urllib.request.Request(
                url.split("#", 1)[0], method=method, headers={"User-Agent": "leika-linkcheck"}
            )
            try:
                with urllib.request.urlopen(request, timeout=20):
                    return None
            except urllib.error.HTTPError as error:
                last = f"HTTP {error.code}"
            except (urllib.error.URLError, TimeoutError) as error:
                last = str(getattr(error, "reason", error))
        return f"{url}: {last}"

    with ThreadPoolExecutor(8) as pool:
        return [error for error in pool.map(fetch, sorted(urls)) if error]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external", action="store_true", help="also request external links")
    args = parser.parse_args()

    sources, errors = _source_errors(ROOT)
    examples = sorted((ROOT / "examples").glob("*.py"))
    for example in examples:
        try:
            compile(example.read_text(encoding="utf-8"), str(example), "exec")
        except SyntaxError as error:
            errors.append(f"{example.relative_to(ROOT).as_posix()}: {error}")
    checked, external = 0, set()
    if SITE.is_dir():
        checked, site_errors, external = _site_errors(SITE)
        errors += site_errors
    else:
        errors.append(
            f"no built site at {SITE.relative_to(ROOT).as_posix()}; run python docs/build.py"
        )
    if args.external:
        errors += _external_errors(external)

    if errors:
        print("\n".join(errors))
        return 1
    print(
        f"checked {checked} built files' links, {len(sources)} Markdown sources' Python blocks"
        f" and {len(examples)} examples"
        + (f", and {len(external)} external links" if args.external else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
