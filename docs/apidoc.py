"""Render a public object's API reference as Markdown, from its docstrings.

A documentation page asks for an object with a directive line,
``::: leika.Name`` followed by options (see ``Directive``). ``Reference``
loads the package statically with griffe, so nothing is imported, and turns
each requested object into Markdown: a heading with an explicit ``{#id}``
anchor (the object's dotted path), its signature in a Python block, and its
Google-style docstring sections. Docstrings may use the reStructuredText
markup they read well in, which becomes Markdown here: ``literal``,
``text::`` literal blocks, ``.. attribute::`` blocks and cross-reference
roles such as ``:meth:`Panes.add_image```, which become links whose target is
the dotted path, ``[`Panes.add_image()`](leika.Panes.add_image)``. The site
build resolves those to anchors and fails on any that it cannot.
"""

from __future__ import annotations

import builtins
import logging
import re
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import griffe

PACKAGE = "leika"
PYTHON_DOCS = "https://docs.python.org/3/library/"
# Longer signatures put one parameter per line.
SIGNATURE_WIDTH = 88

_ROLE = re.compile(r":(?:py:)?(meth|func|class|attr|data|exc|obj|mod):`(~?)([\w.]+)(?:\(\))?`")
_LITERAL = re.compile(r"``(.+?)``")
_RST_LINK = re.compile(r"`([^`<]+?)\s*<([^>]+)>`_{1,2}")
_BARE_URL = re.compile(r"(?<![<(\[`\"'])\bhttps?://[^\s<>`)\]]*[^\s<>`)\].,;:!?'\"]")
_ATTRIBUTE = re.compile(r"^\.\. attribute:: (\w+)\s*$")
_FIELD = re.compile(r"^:(\w+):\s*(.*)$")
_CALLOUTS = {"note": "NOTE", "tip": "TIP", "warning": "WARNING", "caution": "CAUTION"}


@dataclass
class Directive:
    """One ``::: leika.Name [inherited] [exclude=a,b]`` line.

    ``inherited`` adds the documented members a class inherits, and
    ``exclude`` drops members by name.
    """

    path: str
    inherited: bool = False
    exclude: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def parse(cls, line: str) -> Directive:
        path, *options = line.removeprefix(":::").split()
        directive = cls(path)
        for option in options:
            key, _, value = option.partition("=")
            if key == "inherited" and not value:
                directive.inherited = True
            elif key == "exclude" and value:
                directive.exclude = frozenset(value.split(","))
            else:
                raise ValueError(f"{line.strip()!r}: unknown option {option!r}")
        return directive


@dataclass
class _Member:
    """A documented name inside a class: real, or from an ``.. attribute::`` block."""

    name: str
    obj: Any = None
    annotation: str | None = None
    text: str = ""


class Reference:
    """Markdown for the public objects of one package, read from its sources."""

    def __init__(self, src: Path, package: str = PACKAGE) -> None:
        logging.getLogger("griffe").setLevel(logging.ERROR)
        self.package = package
        self.module: Any = griffe.load(package, search_paths=[str(src)], docstring_parser=None)

    def render(self, directive: Directive, level: int) -> str:
        """The object's Markdown, its heading at ``level`` and its members a level below."""
        name = directive.path.removeprefix(f"{self.package}.")
        try:
            obj = self.module[name]
        except KeyError:
            raise ValueError(f"::: {directive.path}: no such public object") from None
        if obj.is_alias:
            obj = obj.final_target
        path = f"{self.package}.{name}"
        if obj.is_class:
            return self._class(obj, path, directive, level)
        if obj.is_function:
            return self._entry(obj, path, level, context=None)
        return self._entry(obj, path, level, context=None)

    # ------------------------------------------------------------- objects

    def _class(self, cls: Any, path: str, directive: Directive, level: int) -> str:
        docstring, attributes = _split_attribute_blocks(_docstring(cls))
        parts = [
            _heading(level, f"`{cls.name}`", path),
            _fence(self._class_signature(cls)),
            self._docstring(docstring, cls, path),
        ]
        for member in self._members(cls, directive, attributes):
            member_path = f"{path}.{member.name}"
            if member.obj is None:
                annotation = f": {member.annotation}" if member.annotation else ""
                parts += [
                    _heading(level + 1, f"`{member.name}`", member_path),
                    _fence(f"{member.name}{annotation}"),
                    self._docstring(member.text, cls, path),
                ]
            else:
                parts.append(self._entry(member.obj, member_path, level + 1, context=path))
        return _join(parts)

    def _members(self, cls: Any, directive: Directive, attributes: list[_Member]) -> list[_Member]:
        members = [
            _Member(name, obj)
            for name, obj in cls.members.items()
            if _public(name) and _docstring(obj)
        ]
        if directive.inherited:
            own = set(cls.members)
            members += [
                _Member(name, obj)
                for name, obj in sorted(cls.inherited_members.items())
                if name not in own and _public(name) and _docstring(obj)
            ]
        named = {member.name for member in members}
        members += [member for member in attributes if member.name not in named]
        unknown = directive.exclude - {member.name for member in members}
        if unknown:
            raise ValueError(f"::: {directive.path}: exclude names no member {sorted(unknown)}")
        return [member for member in members if member.name not in directive.exclude]

    def _entry(self, obj: Any, path: str, level: int, context: str | None) -> str:
        if obj.is_alias:
            obj = obj.final_target
        if obj.is_function:
            title = f"`{obj.name}()`"
            signatures = [self._function_signature(o) for o in obj.overloads or ()]
            signature = "\n".join(signatures) or self._function_signature(obj)
        else:
            title = f"`{obj.name}`"
            signature = self._attribute_signature(obj)
        docstring, _ = _split_attribute_blocks(_docstring(obj))
        return _join(
            [
                _heading(level, title, path),
                _fence(signature),
                self._docstring(docstring, obj, context or path),
            ]
        )

    # ---------------------------------------------------------- signatures

    def _class_signature(self, cls: Any) -> str:
        init = cls.all_members.get("__init__")
        if init is not None and init.is_alias:
            defined_in = init.target_path.rsplit(".", 2)[-2]
            init = init.final_target if _public(defined_in) else None
        if init is not None and _public(init.parent.name):
            return self._function_signature(init, prefix=f"class {cls.name}")
        bases = [str(base) for base in cls.bases if _public(str(base).split("[")[0])]
        return f"class {cls.name}" + (f"({', '.join(bases)})" if bases else "")

    def _function_signature(self, function: Any, prefix: str | None = None) -> str:
        params: list[str] = []
        star_marked = False
        kinds = griffe.ParameterKind
        for index, param in enumerate(function.parameters):
            if index == 0 and param.name in {"self", "cls"}:
                continue
            text = param.name
            if param.kind is kinds.var_positional:
                text, star_marked = f"*{text}", True
            elif param.kind is kinds.var_keyword:
                text = f"**{text}"
            elif param.kind is kinds.keyword_only and not star_marked:
                params.append("*")
                star_marked = True
            if param.annotation is not None:
                text += f": {param.annotation}"
            if param.default is not None and param.kind not in {
                kinds.var_positional,
                kinds.var_keyword,
            }:
                text += (
                    f" = {param.default}" if param.annotation is not None else f"={param.default}"
                )
            params.append(text)
            if param.kind is kinds.positional_only and (
                index + 1 == len(function.parameters)
                or function.parameters[index + 1].kind is not kinds.positional_only
            ):
                params.append("/")
        head = prefix or function.name
        if "async" in function.labels:
            head = f"async {head}"
        returns = f" -> {function.returns}" if function.returns is not None and not prefix else ""
        line = f"{head}({', '.join(params)}){returns}"
        if len(line) <= SIGNATURE_WIDTH:
            return line
        body = "".join(f"    {param},\n" for param in params)
        return f"{head}(\n{body}){returns}"

    def _attribute_signature(self, attribute: Any) -> str:
        annotation = attribute.annotation
        if annotation is not None and str(annotation) != "TypeAlias":
            text = f"{attribute.name}: {annotation}"
        else:
            text = attribute.name
        # A value assigned in a method is an implementation detail; a module's
        # or class's is the definition or the default.
        if attribute.value is not None and attribute.labels & {
            "module-attribute",
            "class-attribute",
        }:
            text += f" = {attribute.value}"
        return text

    # ---------------------------------------------------------- docstrings

    def _docstring(self, text: str, obj: Any, context: str) -> str:
        if not text.strip():
            return ""
        docstring = griffe.Docstring(text, parent=obj if not obj.is_alias else obj.final_target)
        out: list[str] = []
        for section in docstring.parse("google"):
            kind = section.kind.value
            if kind == "text":
                out.append(self.markdown(section.value, context))
            elif kind in {"parameters", "other parameters", "attributes"}:
                title = {"parameters": "Parameters", "other parameters": "Other parameters"}.get(
                    kind, "Attributes"
                )
                out.append(self._items(title, section.value, context, named=True))
            elif kind in {"returns", "yields", "receives", "raises", "warns"}:
                out.append(self._items(kind.capitalize(), section.value, context, named=False))
            elif kind == "examples":
                for sub_kind, value in section.value:
                    if sub_kind.value == "examples":
                        out.append(_fence(value, "pycon"))
                    else:
                        out.append(self.markdown(value, context))
            elif kind == "admonition":
                callout = _CALLOUTS.get(section.value.annotation or "", "NOTE")
                body = self.markdown(section.value.description, context)
                out.append(
                    "\n".join(
                        f"> {line}".rstrip() for line in [f"[!{callout}]", *body.splitlines()]
                    )
                )
            else:
                raise ValueError(f"{context}: unsupported docstring section {kind!r}")
        return _join(out)

    def _items(self, title: str, items: list[Any], context: str, *, named: bool) -> str:
        lines = [f"**{title}**", ""]
        for item in items:
            annotation = self._type(item.annotation)
            description = self.markdown(item.description, context)
            if named:
                star = {"args": "*", "kwargs": "**"}.get(item.name, "")
                head = f"`{star}{item.name}`" + (f" ({annotation})" if annotation else "")
            else:
                head = annotation or ""
            entry = f"{head}: {description}" if head and description else head or description
            first, *rest = entry.splitlines() or [""]
            lines.append(f"- {first}")
            lines += [f"  {line}" if line else "" for line in rest]
        return "\n".join(lines)

    def _type(self, annotation: Any) -> str:
        if annotation is None:
            return ""
        text = str(annotation)
        name = text.removeprefix(f"{self.package}.")
        if re.fullmatch(r"\w+", name) and self._public_object(name):
            return f"[`{name}`]({self.package}.{name})"
        return f"`{text}`"

    def _public_object(self, name: str) -> bool:
        try:
            self.module[name]
        except KeyError:
            return False
        return _public(name)

    def markdown(self, text: str, context: str) -> str:
        """Docstring prose as Markdown, its references relative to ``context``."""
        out: list[str] = []
        lines = text.splitlines()
        index = 0
        while index < len(lines):
            line = lines[index]
            if line.rstrip().endswith("::") and not line.lstrip().startswith(".."):
                indent = len(line) - len(line.lstrip())
                head = line.rstrip()[:-2].rstrip()
                if head.strip():
                    out.append(self._inline(head + ":", context))
                index += 1
                block: list[str] = []
                while index < len(lines) and (
                    not lines[index].strip()
                    or len(lines[index]) - len(lines[index].lstrip()) > indent
                ):
                    block.append(lines[index])
                    index += 1
                code = textwrap.dedent("\n".join(block)).strip("\n")
                out += ["", textwrap.indent(_fence(code), " " * indent), ""]
                continue
            out.append(self._inline(line, context))
            index += 1
        return "\n".join(out).strip("\n")

    def _inline(self, line: str, context: str) -> str:
        # Literals first, so their contents are not read as markup.
        pieces = re.split(r"(``.+?``)", line)
        for i, piece in enumerate(pieces):
            if i % 2:
                pieces[i] = f"`{piece[2:-2]}`"
                continue
            piece = _ROLE.sub(lambda match: self._role(match, context), piece)
            piece = _RST_LINK.sub(r"[\1](\2)", piece)
            pieces[i] = _BARE_URL.sub(r"<\g<0>>", piece)
        return "".join(pieces)

    def _role(self, match: re.Match[str], context: str) -> str:
        role, short, target = match.groups()
        path = self._resolve(target, context)
        if path is None:
            raise ValueError(f"{context}: unresolved reference :{role}:`{target}`")
        text = target.rsplit(".", 1)[-1] if short else target.removeprefix(f"{self.package}.")
        if role in {"meth", "func"}:
            text += "()"
        return f"[`{text}`]({path})"

    def _resolve(self, target: str, context: str) -> str | None:
        """The dotted path a docstring's reference names, tried in the class and then the package."""
        name = target.removeprefix(f"{self.package}.")
        owner = context.removeprefix(f"{self.package}.").split(".")[0]
        for candidate in (f"{owner}.{name}", name):
            try:
                self.module[candidate]
            except (KeyError, ValueError):
                continue
            return f"{self.package}.{candidate}"
        return _python_url(target)


def _python_url(target: str) -> str | None:
    """Python's documentation of a builtin or standard-library name."""
    head = target.split(".", maxsplit=1)[0]
    if "." not in target and isinstance(getattr(builtins, target, None), type):
        page = "exceptions" if issubclass(getattr(builtins, target), BaseException) else "stdtypes"
        return f"{PYTHON_DOCS}{page}.html#{target}"
    if "." in target and head in sys.stdlib_module_names:
        return f"{PYTHON_DOCS}{head}.html#{target}"
    return None


def _docstring(obj: Any) -> str:
    try:
        docstring = obj.docstring
    except (griffe.AliasResolutionError, griffe.CyclicAliasError):
        return ""
    return docstring.value if docstring is not None else ""


def _split_attribute_blocks(text: str) -> tuple[str, list[_Member]]:
    """Take ``.. attribute:: name`` blocks, with a ``:type:`` field, out of a docstring."""
    kept: list[str] = []
    members: list[_Member] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        match = _ATTRIBUTE.match(lines[index].strip())
        if match is None:
            kept.append(lines[index])
            index += 1
            continue
        indent = len(lines[index]) - len(lines[index].lstrip())
        member = _Member(match.group(1))
        index += 1
        body: list[str] = []
        while index < len(lines) and (
            not lines[index].strip() or len(lines[index]) - len(lines[index].lstrip()) > indent
        ):
            field_match = _FIELD.match(lines[index].strip())
            if field_match and field_match.group(1) == "type":
                member.annotation = field_match.group(2)
            else:
                body.append(lines[index])
            index += 1
        member.text = textwrap.dedent("\n".join(body)).strip()
        members.append(member)
    return "\n".join(kept).rstrip(), members


def _public(name: str) -> bool:
    return not name.startswith("_")


def _heading(level: int, title: str, anchor: str) -> str:
    return f"{'#' * min(level, 6)} {title} {{#{anchor}}}"


def _fence(code: str, language: str = "python") -> str:
    return f"```{language}\n{code}\n```"


def _join(parts: list[str]) -> str:
    return "\n\n".join(part for part in parts if part)
