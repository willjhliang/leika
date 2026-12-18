"""Build the documentation site into docs/_build/site, or serve it with live reload.

    python docs/build.py            # build
    python docs/build.py serve      # build, serve on :8000 and rebuild on changes

Pages are Markdown files in ``docs/content`` and ``docs/content/nav.json``
orders them; ``docs/content/development.md`` documents their conventions. Each page
is written as HTML, through ``docs/theme/page.html``, and as Markdown at the
same path with ``.md``, its links absolute. ``llms.txt``, ``llms-full.txt``,
``search.json`` and ``sitemap.xml`` index them. Every link is resolved while
building, and a broken one fails the build.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import posixpath
import re
import select
import shutil
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from typing import Any, Callable
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apidoc import Directive, Reference  # noqa: E402

DOCS = Path(__file__).resolve().parent
REPO = DOCS.parent
CONTENT = DOCS / "content"
THEME = DOCS / "theme"
STATIC = DOCS / "_static"
OUT = DOCS / "_build" / "site"

SITE_URL = "https://willjhliang.github.io/leika/"
REPOSITORY = "https://github.com/willjhliang/leika"
RAW_URL = "https://raw.githubusercontent.com/willjhliang/leika/main/"
PYPI_URL = "https://pypi.org/project/leika/"
TAGLINE = "A lightweight canvas for interactive Python visualizations"
SOCIAL_IMAGE = "_static/showcase-light.png"
# The logo's units of room around the home page's bloom inside the SVG's own
# box, for its blur and its petals' sway, which a browser may cut at that box.
HERO_PAD = 96
FRONT_MATTER_KEYS = {"title", "description", "nav", "include"}
# Pages that no longer exist, sent where their content went.
REDIRECTS = {
    "genindex": "api/index",
    "py-modindex": "api/index",
    "search": "index",
    "api/gui_handles": "api/gui",
}
# Ids the page template and its script give their own elements, which a
# heading's slug must not repeat.
TEMPLATE_IDS = ("content", "sidebar", "search-results")

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CODE_SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
_INLINE_LINK = re.compile(r"(\]\()(<[^>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)")
_REFERENCE = re.compile(r"^( {0,3}\[[^\]]+\]:\s*)(\S+)")
_HTML_URL = re.compile(r"""(\b(?:href|src|srcset)=")([^"]*)(")""")
_STILL = re.compile(r'<img\b[^>]*\bsrc="((?:[^"]*/)?_static/([^"]+))-light\.png"')
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_EXPLICIT_ID = re.compile(r"\s*\{#([^}\s]+)\}\s*$")
_DIRECTIVE = re.compile(r"^:::\s+\S")
_LEADING_H1 = re.compile(r"\A\s*(?:# [^\n]*\n|<h1\b.*?</h1>\s*\n)", re.DOTALL)
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_CALLOUT = re.compile(r"^\[!(NOTE|TIP|WARNING|CAUTION)\]\s*")


class DocsError(Exception):
    """A content problem that fails the build, with every instance listed."""


@dataclass
class Heading:
    level: int
    id: str
    text: str


@dataclass
class Page:
    """One page: its nav entry, its Markdown and what the build learns from it."""

    id: str  # Its path without a suffix, such as "api/gui".
    section: str
    title: str
    description: str
    nav: str  # Its label in the navigation.
    file: Path  # The content file.
    source: Path  # The file its text comes from: the content file or an include.
    text: str = ""
    headings: list[Heading] = field(default_factory=list)

    @property
    def html_path(self) -> str:
        return f"{self.id}.html"

    @property
    def md_path(self) -> str:
        return f"{self.id}.md"


# ----------------------------------------------------------------- loading


def front_matter(text: str, name: str) -> tuple[dict[str, str], str]:
    """Split a page into its front matter, flat ``key: value`` lines, and its body."""
    if not text.startswith("---\n"):
        raise DocsError(f"{name}: no front matter")
    head, separator, body = text[4:].partition("\n---\n")
    if not separator:
        raise DocsError(f"{name}: front matter is not closed by ---")
    meta: dict[str, str] = {}
    for line in head.splitlines():
        key, colon, value = line.partition(":")
        if not colon or key.strip() not in FRONT_MATTER_KEYS:
            raise DocsError(f"{name}: front matter line {line!r} is not one of {FRONT_MATTER_KEYS}")
        meta[key.strip()] = value.strip().strip("\"'")
    for key in ("title", "description"):
        if not meta.get(key):
            raise DocsError(f"{name}: front matter needs {key}")
    return meta, body


def load_pages(reference: Reference) -> list[Page]:
    nav = json.loads((CONTENT / "nav.json").read_text(encoding="utf-8"))
    pages: list[Page] = []
    for group in nav:
        for page_id in group["pages"]:
            file = CONTENT / f"{page_id}.md"
            if not file.is_file():
                raise DocsError(f"nav.json: {page_id} has no file {file.relative_to(REPO)}")
            meta, body = front_matter(file.read_text(encoding="utf-8"), str(file.relative_to(REPO)))
            source = file
            if "include" in meta:
                source = (file.parent / meta["include"]).resolve()
                body = _LEADING_H1.sub("", source.read_text(encoding="utf-8"), count=1) + body
            page = Page(
                page_id,
                group["title"],
                meta["title"],
                meta["description"],
                meta.get("nav", meta["title"]),
                file,
                source,
            )
            page.text = expand_directives(body, reference)
            pages.append(page)
    listed = {page.file for page in pages}
    unlisted = sorted(str(p.relative_to(REPO)) for p in CONTENT.rglob("*.md") if p not in listed)
    if unlisted:
        raise DocsError(f"nav.json does not list {', '.join(unlisted)}")
    if len(listed) != len(pages):
        raise DocsError("nav.json lists a page twice")
    return pages


def expand_directives(text: str, reference: Reference) -> str:
    """Replace each ``::: leika.Name`` line with that object's reference."""
    out: list[str] = []
    level = 1
    for line, in_code in _lines(text):
        if not in_code:
            heading = _HEADING.match(line)
            if heading:
                level = len(heading.group(1))
            elif _DIRECTIVE.match(line):
                out.append(reference.render(Directive.parse(line), level + 1))
                continue
        out.append(line)
    return "\n".join(out)


def _lines(text: str) -> list[tuple[str, bool]]:
    """Each line, and whether it is part of a fenced code block."""
    result: list[tuple[str, bool]] = []
    fence = ""
    for line in text.split("\n"):
        match = _FENCE.match(line)
        if fence:
            result.append((line, True))
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                if not line.strip().strip(fence[0]):
                    fence = ""
        elif match:
            fence = match.group(1)
            result.append((line, True))
        else:
            result.append((line, False))
    return result


def map_prose(text: str, function: Callable[[str], str]) -> str:
    """Apply ``function`` to the text outside code blocks and code spans."""
    out: list[str] = []
    for line, in_code in _lines(text):
        if in_code:
            out.append(line)
            continue
        pieces: list[str] = []
        position = 0
        for span in _CODE_SPAN.finditer(line):
            pieces += [function(line[position : span.start()]), span.group(0)]
            position = span.end()
        pieces.append(function(line[position:]))
        out.append("".join(pieces))
    return "\n".join(out)


# ---------------------------------------------------------------- headings


def slugify(text: str) -> str:
    """GitHub's heading anchor: lowercase, punctuation dropped, spaces as hyphens."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def plain_text(inline: Token) -> str:
    return "".join(
        child.content
        if child.type in {"text", "code_inline"}
        else " "
        if "break" in child.type
        else ""
        for child in inline.children or ()
    )


def assign_heading_ids(tokens: list[Token]) -> list[Heading]:
    """Give every heading its ``{#id}`` or a slug, unique on the page and apart from
    the template's ids, and list them."""
    headings: list[Heading] = []
    used: dict[str, int] = dict.fromkeys(TEMPLATE_IDS, 0)
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1]
        explicit = None
        children = inline.children or []
        if children and children[-1].type == "text":
            match = _EXPLICIT_ID.search(children[-1].content)
            if match:
                explicit = match.group(1)
                children[-1].content = children[-1].content[: match.start()]
                inline.content = _EXPLICIT_ID.sub("", inline.content)
        text = plain_text(inline).strip()
        anchor = explicit or slugify(text)
        if anchor in used and not explicit:
            used[anchor] += 1
            anchor = f"{anchor}-{used[anchor]}"
        used.setdefault(anchor, 0)
        token.attrSet("id", anchor)
        headings.append(Heading(int(token.tag[1]), anchor, text))
    return headings


# ------------------------------------------------------------------- links


class Links:
    """Resolves a link as written in a page to the site's URL for it."""

    def __init__(self, pages: list[Page]) -> None:
        self.pages = {page.id: page for page in pages}
        self.by_file = {page.file.resolve(): page for page in pages}
        self.anchors = {page.id: {h.id for h in page.headings} for page in pages}
        self.api = {
            h.id: page for page in pages for h in page.headings if h.id.startswith("leika.")
        }
        self.errors: list[str] = []

    def rewrite(self, page: Page, text: str, absolute: bool) -> str:
        """The page's Markdown with every local link resolved.

        ``absolute`` links pages' Markdown copies by full URL, for the
        Markdown outputs; otherwise pages' HTML relative to this page.
        """

        def target(url: str) -> str:
            return self.resolve(page, url, absolute)

        def links(prose: str) -> str:
            prose = _INLINE_LINK.sub(lambda m: m.group(1) + target(m.group(2)), prose)
            prose = _REFERENCE.sub(lambda m: m.group(1) + target(m.group(2)), prose)
            return _HTML_URL.sub(
                lambda m: m.group(1) + self._srcset(page, m.group(2), absolute) + m.group(3), prose
            )

        return map_prose(text, links)

    def _srcset(self, page: Page, value: str, absolute: bool) -> str:
        candidates = []
        for candidate in value.split(","):
            url, *descriptor = candidate.split()
            candidates.append(
                " ".join([self.resolve(page, html.unescape(url), absolute), *descriptor])
            )
        return ", ".join(candidates)

    def resolve(self, page: Page, raw: str, absolute: bool) -> str:
        url = raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw
        if not url:
            return raw
        if url.startswith(RAW_URL):
            url = posixpath.relpath(
                url[len(RAW_URL) :], page.source.parent.relative_to(REPO).as_posix() or "."
            )
        elif url.startswith(SITE_URL):
            path, _, fragment = url[len(SITE_URL) :].partition("#")
            # A page's HTML, or any other file of the site, such as a page's
            # Markdown or llms.txt, which the site check confirms exists.
            page_id = path.removesuffix(".html") or "index"
            if page_id in self.pages:
                return self._page_url(page, page_id, fragment, absolute, raw)
            return self._site_url(page, path, absolute) + (f"#{fragment}" if fragment else "")
        elif url.startswith("#"):
            return self._page_url(page, page.id, url[1:], absolute, raw)
        if re.fullmatch(r"leika(\.\w+)+", url):
            target = self.api.get(url)
            if target is None:
                self.errors.append(f"{page.id}: no API entry for {url}")
                return raw
            return self._page_url(page, target.id, url, absolute, raw)
        if _SCHEME.match(url) or url.startswith("//"):
            return url
        path, _, fragment = url.partition("#")
        if path.startswith("/") or "\\" in path:
            self.errors.append(f"{page.id}: use a relative path, not {raw}")
            return raw
        file = (page.source.parent / unquote(path)).resolve()
        if file in self.by_file:
            return self._page_url(page, self.by_file[file].id, fragment, absolute, raw)
        if file.is_relative_to(STATIC.resolve()) and file.is_file():
            return self._site_url(
                page, "_static/" + file.relative_to(STATIC.resolve()).as_posix(), absolute
            )
        if file.is_relative_to(REPO) and file.exists():
            kind = "tree" if file.is_dir() else "blob"
            return f"{REPOSITORY}/{kind}/main/{file.relative_to(REPO).as_posix()}" + (
                f"#{fragment}" if fragment else ""
            )
        self.errors.append(f"{page.id}: broken link {raw}")
        return raw

    def _page_url(self, page: Page, page_id: str, fragment: str, absolute: bool, raw: str) -> str:
        if fragment and fragment not in self.anchors[page_id]:
            self.errors.append(f"{page.id}: {raw} names no heading on {page_id}")
        suffix = f"#{fragment}" if fragment else ""
        if absolute:
            return f"{SITE_URL}{page_id}.md{suffix}"
        if page_id == page.id and fragment:
            return suffix
        return self._site_url(page, f"{page_id}.html", absolute) + suffix

    @staticmethod
    def _site_url(page: Page, path: str, absolute: bool) -> str:
        if absolute:
            return SITE_URL + path
        return posixpath.relpath(path, posixpath.dirname(page.id) or ".")


# --------------------------------------------------------------- rendering


def _code(code: str, language: str) -> str:
    """A code block: the highlighted code scrolls inside a frame that holds
    still, so what the frame holds, such as the copy button, stays put."""
    try:
        lexer = get_lexer_by_name(language or "text")
    except ClassNotFound:
        lexer = get_lexer_by_name("text")
    body = highlight(code, lexer, HtmlFormatter(nowrap=True))
    label = f' data-language="{html.escape(language)}"' if language else ""
    return f'<div class="code"{label}><pre><code>{body}</code></pre></div>\n'


def _clip(block: str) -> str:
    """A picture with a clip beside it in `_static/`, its image's name as an
    `.mp4` in both themes, gets the clip over it, which plays in a loop (see
    site.js)."""
    match = _STILL.search(block)
    if match is None or not all(
        (STATIC / f"{match.group(2)}-{scheme}.mp4").is_file() for scheme in ("light", "dark")
    ):
        return block
    base = match.group(1)
    return (
        f'<div class="clip">{block.strip()}<video muted loop playsinline preload="none" '
        f'aria-hidden="true" data-light="{base}-light.mp4" data-dark="{base}-dark.mp4">'
        "</video></div>\n"
    )


def markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])

    def html_block(self: Any, tokens: list[Token], index: int, options: Any, env: Any) -> str:
        block = tokens[index].content
        return _clip(block) if "<picture" in block else block

    def fence(self: Any, tokens: list[Token], index: int, options: Any, env: Any) -> str:
        token = tokens[index]
        return _code(token.content, token.info.split(maxsplit=1)[0] if token.info.strip() else "")

    def heading_close(self: Any, tokens: list[Token], index: int, options: Any, env: Any) -> str:
        anchor = tokens[index - 2].attrGet("id")
        return (
            f'<a class="anchor" href="#{anchor}" aria-label="Link to this section"></a>'
            f"</{tokens[index].tag}>\n"
        )

    def table_open(self: Any, tokens: list[Token], index: int, options: Any, env: Any) -> str:
        return '<div class="table">' + self.renderToken(tokens, index, options, env)

    def table_close(self: Any, tokens: list[Token], index: int, options: Any, env: Any) -> str:
        return self.renderToken(tokens, index, options, env) + "</div>\n"

    md.add_render_rule("fence", fence)
    md.add_render_rule("html_block", html_block)
    md.add_render_rule("heading_close", heading_close)
    md.add_render_rule("table_open", table_open)
    md.add_render_rule("table_close", table_close)
    return md


def mark_callouts(tokens: list[Token]) -> None:
    """Turn a quote opening with ``[!NOTE]`` (or TIP, WARNING, CAUTION) into a callout."""
    for index, token in enumerate(tokens[:-2]):
        if token.type != "blockquote_open" or tokens[index + 1].type != "paragraph_open":
            continue
        inline = tokens[index + 2]
        children = inline.children or []
        match = _CALLOUT.match(children[0].content) if children else None
        if match is None:
            continue
        kind = match.group(1).lower()
        children[0].content = children[0].content[match.end() :]
        if not children[0].content and len(children) > 1 and children[1].type == "softbreak":
            del children[:2]
        token.attrSet("class", f"callout callout-{kind}")
        label = Token(
            "html_inline", "", 0, content=f'<strong class="callout-label">{kind.title()}</strong> '
        )
        children.insert(0, label)


@dataclass
class Section:
    heading: str
    anchor: str
    text: list[str] = field(default_factory=list)


def sections(tokens: list[Token], title: str) -> list[Section]:
    """The page cut at its headings, each with its prose as plain text."""
    result = [Section(title, "")]
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            result.append(
                Section(plain_text(tokens[index + 1]).strip(), str(token.attrGet("id") or ""))
            )
        elif token.type == "inline" and tokens[index - 1].type != "heading_open":
            text = plain_text(token).strip()
            if text:
                result[-1].text.append(text)
    return [section for section in result if section.text or section.anchor]


# ------------------------------------------------------------------- theme


class Theme:
    def __init__(self, dev: bool) -> None:
        self.page = Template((THEME / "page.html").read_text(encoding="utf-8"))
        self.assets = {name: (THEME / name).read_bytes() for name in ("site.css", "site.js")}
        # The logo inline, so the home page can animate its petals, its
        # viewBox widened by HERO_PAD a side. The page's CSS takes the room
        # back as `--pad`, its share of the bloom's width.
        logo = (STATIC / "leika.svg").read_text(encoding="utf-8")
        logo = re.sub(r"<!--.*?-->\s*", "", logo, flags=re.S)

        def pad(match: re.Match[str]) -> str:
            x, y, width, height = map(float, match[1].split())
            box = f"{x - HERO_PAD:g} {y - HERO_PAD:g} {width + 2 * HERO_PAD:g} {height + 2 * HERO_PAD:g}"
            return f'viewBox="{box}" style="--pad: {HERO_PAD / width:.4%}"'

        self.logo = re.sub(r'viewBox="([^"]*)"', pad, logo, count=1)
        self.dev = dev

    def asset(self, name: str) -> str:
        """An asset's path with its content hash, so browsers never keep a stale copy."""
        return f"_static/{name}?v={hashlib.sha256(self.assets[name]).hexdigest()[:10]}"

    def render(self, page: Page, body: str, pages: list[Page], *, root: str | None = None) -> str:
        root = root if root is not None else "../" * page.id.count("/")
        index = pages.index(page) if page in pages else -1
        canonical = SITE_URL + ("" if page.id == "index" else page.html_path)
        values = {
            "title": html.escape(page.title),
            "head_title": html.escape("Leika" if page.id == "index" else f"{page.title} · Leika"),
            "description": html.escape(page.description),
            "canonical": canonical,
            "root": root,
            "base": '<base href="/leika/">' if root == "" and page.id == "404" else "",
            "markdown": f"{root}{page.md_path if index >= 0 else 'llms.txt'}",
            "social_image": SITE_URL + SOCIAL_IMAGE,
            "css": root + self.asset("site.css"),
            "js": root + self.asset("site.js"),
            "nav": self._nav(page, pages, root),
            "heading": self._heading(page),
            "content": body,
            "footer": self._footer(pages, index, root) if index >= 0 else "",
            "repository": REPOSITORY,
            "pypi": PYPI_URL,
            "reload": '<script src="/__reload.js"></script>' if self.dev else "",
        }
        return self.page.substitute(values)

    def _heading(self, page: Page) -> str:
        """The page title. The home page's is Leika's name and tagline over its
        logo, inline so its petals can animate."""
        if page.id != "index":
            return f"<h1>{html.escape(page.title)}</h1>"
        return (
            f'<div class="hero"><div class="hero-text"><div class="hero-glow" aria-hidden="true">'
            f"{self.logo}</div><h1>leika</h1><p>{TAGLINE}</p></div></div>"
        )

    @staticmethod
    def _nav(current: Page, pages: list[Page], root: str) -> str:
        """The nav sections, each an unlabeled list of its pages."""
        out: list[str] = []
        section = None
        for page in pages:
            if page.section != section:
                if section is not None:
                    out.append("</ul>")
                section = page.section
                out.append("<ul>")
            current_attr = ' aria-current="page"' if page is current else ""
            out.append(
                f'<li><a href="{root}{page.html_path}"{current_attr}>'
                f"{html.escape(page.nav)}</a></li>"
            )
        out.append("</ul>")
        return "".join(out)

    @staticmethod
    def _footer(pages: list[Page], index: int, root: str) -> str:
        """The previous page, this page as Markdown and the next page."""

        def neighbor(offset: int, rel: str, label: str) -> str:
            if not 0 <= index + offset < len(pages):
                return ""
            other = pages[index + offset]
            return (
                f'<a class="pager-{rel}" rel="{rel}" href="{root}{other.html_path}">'
                f"<span>{label}</span>{html.escape(other.nav)}</a>"
            )

        markdown = (
            f'<a class="pager-markdown" href="{root}{pages[index].md_path}" '
            'type="text/markdown">View as Markdown</a>'
        )
        return neighbor(-1, "prev", "Previous") + markdown + neighbor(1, "next", "Next")


# ------------------------------------------------------------------- build


@dataclass
class Built:
    pages: list[Page]
    seconds: float


def page_markdown(page: Page, body: str) -> str:
    return f"# {page.title}\n\n> {page.description}\n\n{body.strip()}\n"


def build(dev: bool = False, out: Path = OUT, reference: Reference | None = None) -> Built:
    start = time.perf_counter()
    reference = reference or Reference(REPO / "src")
    pages = load_pages(reference)
    md = markdown()

    # The first pass finds every page's anchors, which links resolve against.
    for page in pages:
        page.headings = assign_heading_ids(md.parse(page.text))
    links = Links(pages)
    theme = Theme(dev)

    # Everything but the static files is rewritten; those are synced, as
    # copying the screenshots every time is most of a build.
    if out.exists():
        for path in out.iterdir():
            if path.name != "_static":
                shutil.rmtree(path) if path.is_dir() else path.unlink()
    _sync(STATIC, out / "_static", keep=set(theme.assets))
    for name, data in theme.assets.items():
        (out / "_static" / name).write_bytes(data)

    search: list[dict[str, str]] = []
    full: list[str] = []
    for page in pages:
        tokens = md.parse(links.rewrite(page, page.text, absolute=False))
        assign_heading_ids(tokens)
        mark_callouts(tokens)
        body = md.renderer.render(tokens, md.options, {})
        _write(out / page.html_path, theme.render(page, body, pages))
        text = page_markdown(page, links.rewrite(page, page.text, absolute=True))
        _write(out / page.md_path, text)
        full.append(f"{text}\nSource: {SITE_URL}{page.md_path}\n")
        for section in sections(tokens, page.title):
            fragment = f"#{section.anchor}" if section.anchor else ""
            search.append(
                {
                    "url": page.html_path + fragment,
                    "md": page.md_path + fragment,
                    "page": page.title,
                    "heading": section.heading,
                    "text": " ".join(section.text),
                }
            )
    if links.errors:
        raise DocsError("\n".join(dict.fromkeys(links.errors)))

    index = CONTENT / "index.md"
    missing = Page("404", "", "Page not found", "This page does not exist.", "", index, index)
    missing_body = (
        "<p>Nothing lives at this address. The pages are listed alongside, or "
        'search them with <kbd>/</kbd>. Agents can start from <a href="llms.txt">llms.txt</a>.</p>'
    )
    _write(out / "404.html", theme.render(missing, missing_body, pages, root=""))
    for old, new in REDIRECTS.items():
        _write(out / f"{old}.html", _redirect(old, new))
    _write(out / "llms.txt", llms_txt(pages))
    _write(out / "llms-full.txt", "\n---\n\n".join(full))
    _write(out / "search.json", json.dumps(search, ensure_ascii=False, separators=(",", ":")))
    _write(out / "sitemap.xml", sitemap(pages))
    _write(out / ".nojekyll", "")
    return Built(pages, time.perf_counter() - start)


def llms_txt(pages: list[Page]) -> str:
    home = pages[0]
    lines = [
        "# Leika",
        "",
        f"> {home.description}",
        "",
        "Every page of this documentation is also Markdown at the same path with `.md`"
        f" (for example {SITE_URL}panes.md), and each HTML page names its Markdown"
        ' with `<link rel="alternate" type="text/markdown">`. The whole documentation,'
        f" API reference included, is one file: {SITE_URL}llms-full.txt."
        f" {SITE_URL}search.json lists every section with its URL and text. Leika's"
        " skill for coding agents is"
        " https://raw.githubusercontent.com/willjhliang/leika/main/skills/leika/SKILL.md;"
        " `npx skills add willjhliang/leika` installs it.",
    ]
    section = None
    for page in pages:
        if page.section != section:
            section = page.section
            lines += ["", f"## {section}", ""]
        lines.append(f"- [{page.title}]({SITE_URL}{page.md_path}): {page.description}")
    return "\n".join(lines) + "\n"


def sitemap(pages: list[Page]) -> str:
    urls = "".join(
        f"<url><loc>{SITE_URL}{'' if page.id == 'index' else page.html_path}</loc></url>"
        for page in pages
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'
    )


def _redirect(old: str, new: str) -> str:
    """The page at ``old`` that sends browsers to page ``new``."""
    target = posixpath.relpath(f"{new}.html", posixpath.dirname(old) or ".")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0; url={target}">'
        f'<link rel="canonical" href="{SITE_URL}{new}.html"><title>Moved</title></head>'
        f'<body><p>This page moved to <a href="{target}">{target}</a>.</p></body></html>\n'
    )


def _sync(source: Path, target: Path, keep: set[str]) -> None:
    """Make ``target`` a copy of ``source``, copying only files that changed."""
    wanted = {path.relative_to(source) for path in source.rglob("*") if path.is_file()}
    if target.exists():
        for path in target.rglob("*"):
            relative = path.relative_to(target)
            if path.is_file() and relative not in wanted and str(relative) not in keep:
                path.unlink()
    for relative in wanted:
        origin, copy = source / relative, target / relative
        stat = origin.stat()
        if (
            copy.exists()
            and copy.stat().st_size == stat.st_size
            and copy.stat().st_mtime == stat.st_mtime
        ):
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, copy)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


# ------------------------------------------------------------------- serve

WATCHED = [
    CONTENT,
    THEME,
    STATIC,
    REPO / "src" / "leika",
    REPO / "README.md",
    REPO / "CHANGELOG.md",
]
RELOAD_SCRIPT = b'new EventSource("/__reload").onmessage = () => location.reload();\n'


def _snapshot() -> dict[Path, float]:
    """Each watched file's modification time. The walk never enters the
    browser client, whose dependencies are a large tree the docs never read.
    A file that goes between listing and reading, such as an editor's
    temporary copy, is left out."""
    files: dict[Path, float] = {}
    paths = [root for root in WATCHED if root.is_file()]
    for root in WATCHED:
        for folder, subfolders, names in os.walk(root):
            subfolders[:] = [name for name in subfolders if name not in {"client", "__pycache__"}]
            paths += (Path(folder, name) for name in names)
    for path in paths:
        try:
            files[path] = path.stat().st_mtime
        except FileNotFoundError:
            pass
    return files


def serve(port: int) -> None:
    """Serve the site at /leika/, as Pages does, and reload open pages after each rebuild."""
    changed = threading.Condition()
    generation = [0]
    # Loading the package is most of a build, so it is redone only when the
    # sources change.
    cached: dict[str, Any] = {"sources": None, "reference": None}

    def rebuild() -> None:
        sources = {p: m for p, m in _snapshot().items() if p.suffix in {".py", ".pyi"}}
        try:
            if sources != cached["sources"]:
                cached["reference"], cached["sources"] = Reference(REPO / "src"), sources
            built = build(dev=True, reference=cached["reference"])
            print(f"built {len(built.pages)} pages in {built.seconds * 1000:.0f} ms", flush=True)
        except (DocsError, ValueError) as error:
            print(f"build failed:\n{error}", flush=True)
        with changed:
            generation[0] += 1
            changed.notify_all()

    def watch() -> None:
        seen = _snapshot()
        while True:
            time.sleep(0.3)
            now = _snapshot()
            if now != seen:
                seen = now
                rebuild()

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/__reload.js":
                self._send(RELOAD_SCRIPT, "text/javascript")
            elif path == "/__reload":
                self._events()
            elif path == "/" or not path.startswith("/leika/"):
                self.send_response(302)
                self.send_header("Location", "/leika/")
                self.end_headers()
            else:
                self.path = self.path[len("/leika") :]
                super().do_GET()

        def end_headers(self) -> None:
            # Every response is checked again before the browser reuses it, so
            # a reload shows what the last build wrote, images included.
            self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def send_error(
            self, code: int, message: str | None = None, explain: str | None = None
        ) -> None:
            if code != 404:
                super().send_error(code, message, explain)
                return
            self._send((OUT / "404.html").read_bytes(), "text/html; charset=utf-8", 404)

        def _send(self, body: bytes, kind: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _events(self) -> None:
            """Hold a page's connection until the next rebuild, then tell it
            to reload. A page sends nothing after its request, so its socket
            turns readable only when the page goes away, which ends the wait
            and frees the connection."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            with changed:
                seen = generation[0]
            while True:
                with changed:
                    if changed.wait_for(lambda: generation[0] != seen, timeout=1):
                        break
                if select.select([self.connection], [], [], 0)[0]:
                    return
            self.wfile.write(b"data: reload\n\n")

        def log_message(self, format: str, *args: Any) -> None:
            pass

    rebuild()
    threading.Thread(target=watch, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", port), lambda *a: Handler(*a, directory=str(OUT)))
    server.daemon_threads = True
    print(f"serving http://127.0.0.1:{port}/leika/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", nargs="?", choices=("build", "serve"), default="build")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.port)
        return 0
    try:
        built = build()
    except (DocsError, ValueError) as error:
        print(f"docs build failed:\n{error}", file=sys.stderr)
        return 1
    print(
        f"built {len(built.pages)} pages into {OUT.relative_to(REPO)} in {built.seconds * 1000:.0f} ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
