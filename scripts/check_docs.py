"""Check local documentation links and compile shipped Python snippets."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
_EXTERNAL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_MYST_INCLUDE = re.compile(r"^\{(?:include|literalinclude)\}\s+(.+?)\s*$")
_RST_DIRECTIVE = re.compile(
    r"^\s*\.\.\s+(?:include|literalinclude|image|figure|download)::\s+(.+?)\s*$", re.MULTILINE
)
_RST_EXPLICIT_LINK = re.compile(r"\`[^\`\n]*?<((?:\\.|[^>\n])+)>\`_+")
_RST_ROLE_LINK = re.compile(r":[\w:-]+:\`[^\`\n]*?<((?:\\.|[^>\n])+)>\`")
_HTML_LINK = re.compile(r"\b(?:href|src)\s*=\s*([\"'])(.*?)\1", re.IGNORECASE)

_MARKDOWN = MarkdownIt("commonmark")
# Keep destinations as written: the default percent-encodes them, which hides
# the backslashes and drive letters the check rejects.
_MARKDOWN.normalizeLink = lambda url: url


def _documentation_files(root: Path) -> list[Path]:
    files = [path for path in (root / "README.md", root / "CONTRIBUTING.md") if path.is_file()]
    docs = root / "docs"
    if docs.is_dir():
        files.extend(
            path
            for path in docs.rglob("*")
            if path.is_file() and path.suffix.lower() in {".md", ".rst"}
        )
    return sorted(files)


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
        elif token.type == "fence":
            include = _MYST_INCLUDE.fullmatch(token.info.strip())
            if include is not None:
                targets.append(include.group(1).strip("<>"))
            elif token.info.strip().lower() in {"python", "py"}:
                snippets.append(token.content)
    return targets, snippets


def _rst_targets(text: str) -> Iterator[str]:
    for match in _RST_DIRECTIVE.finditer(text):
        yield match.group(1).strip("<>")
    for pattern in (_RST_EXPLICIT_LINK, _RST_ROLE_LINK):
        for match in pattern.finditer(text):
            yield match.group(1)
    for match in _HTML_LINK.finditer(text):
        yield html.unescape(match.group(2))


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


def _documentation_errors(root: Path) -> tuple[list[Path], list[str]]:
    """Check every documentation file's local links and Markdown Python blocks."""
    sources = _documentation_files(root)
    errors: list[str] = []
    for source in sources:
        name = source.relative_to(root)
        text = source.read_text(encoding="utf-8")
        if source.suffix.lower() == ".md":
            targets, snippets = _markdown_blocks(text)
        else:
            targets, snippets = list(_rst_targets(text)), []
        for target in dict.fromkeys(targets):
            error = _local_target_error(source, target, root)
            if error is not None:
                errors.append(f"{name}: {error}")
        for number, snippet in enumerate(snippets, 1):
            try:
                compile(snippet, f"{source}#python-{number}", "exec")
            except SyntaxError as error:
                errors.append(f"{name} Python block {number}: {error}")
    return sources, errors


def main() -> int:
    documentation, errors = _documentation_errors(ROOT)
    examples = sorted((ROOT / "examples").glob("*.py"))
    for example in examples:
        try:
            compile(example.read_text(encoding="utf-8"), str(example), "exec")
        except SyntaxError as error:
            errors.append(f"{example.relative_to(ROOT)}: {error}")

    if errors:
        print("\n".join(errors))
        return 1
    print(
        f"checked {len(documentation)} documentation files, "
        f"{len(examples)} examples, and all Markdown Python snippets"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
