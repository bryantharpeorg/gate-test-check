"""The rules about `path:12` citations: the line exists, the Python symbol named beside it is there, and the file is on the
base branch, which is what a story is built from."""
from __future__ import annotations

import ast
import posixpath
import re
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

from .git import inside
from .markdown import prose
from .report import CheckerError, Finding
from .spec import DOCUMENTS, Spec, named_files

# Only what looks like a file: a slash or an ending, no blank, no `://`. So `localhost:8080` and `09:30` are none.
_CITED_RE = re.compile(r"`((?![^`]*://)(?=[^`]*/|[^`]*\.[A-Za-z]\w*:)[^`\s]+?):(\d+)(?:-(\d+))?`")
_BARE_RE = re.compile(r"`:(\d+)(?:-(\d+))?`")  # `:12`, a line of the file cited last
_GAP = r"[^\S\n]*"
# `path.py:12` — `symbol`. The dash may be at either side of one line break, but a single `-` that starts a line is a list
# bullet. The symbol is only looked at, so that one which is itself the next citation's path is still read as that.
_SYMBOL_RE = re.compile(
    rf"`([^`\n]+\.py):(\d+)`{_GAP}"
    rf"(?:[-–—]{{1,2}}{_GAP}(?:\n{_GAP})?|\n{_GAP}(?:[–—]{{1,2}}|--){_GAP})"
    r"(?=`([^`\n]+)`)")


Spans = dict[str, list[tuple[int, int]]]  # a name -> the line ranges it is defined on


def outside(root: Path, path: str) -> bool:
    return _from_root(root, path) is None


def _from_root(root: Path, path: str) -> str | None:
    """`path` as git would write it, or None if it leaves the repository."""
    if posixpath.isabs(path):
        if not Path(path).is_relative_to(root):
            return None
        path = str(Path(path).relative_to(root))
    path = posixpath.normpath(path)
    return None if path == ".." or path.startswith("../") else path


class Files:
    """The cited files of the folder that is checked, each read once."""

    def __init__(self, root: Path):
        self.root = root
        self._text: dict[str, str | None] = {}
        self._symbols: dict[str, tuple[Spans, set[str]] | None] = {}

    def text(self, path: str) -> str | None:
        if path not in self._text:
            real = inside(self.root, path)
            try:
                self._text[path] = real.read_text(encoding="utf-8") if real else None
            except UnicodeDecodeError:
                self._text[path] = None
            except OSError as error:
                raise CheckerError(f"{path} can't be read: {error.strerror}") from error
        return self._text[path]

    def symbols(self, path: str) -> tuple[Spans, set[str]] | None:
        """What a Python file defines, and which of it are classes; None if it can't be read or parsed."""
        if path not in self._symbols:
            self._symbols[path] = None
            try:
                nodes = list(ast.walk(ast.parse(self.text(path) or "")))
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                return None
            spans: Spans = {}
            for node in nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    spans.setdefault(node.name, []).append((node.lineno, node.end_lineno or node.lineno))
            self._symbols[path] = spans, {node.name for node in nodes if isinstance(node, ast.ClassDef)}
        return self._symbols[path]


def anchor_resolution(spec: Spec, files: Files) -> Iterator[Finding]:
    """Backward ranges first, then bare lines without a file, then lines that aren't there."""
    backwards, loose, cited = [], [], []
    documents = dict(spec.body())
    for name in sorted(documents, key=[DOCUMENTS[1], DOCUMENTS[2], DOCUMENTS[0]].index):
        path: str | None = None  # the file cited last in this section
        for number, line in enumerate(prose(documents[name]), 1):
            if line.lstrip().startswith("#"):
                path = None
                continue
            here = []
            if bare := _BARE_RE.search(line):
                if path is None:
                    loose.append((name, number, bare.group(0)))
                else:
                    here.append((path, bare.group(1), bare.group(2)))
            here += [match.groups() for match in _CITED_RE.finditer(line)]
            for path, start, end in here:
                citation = f"{path}:{start}" + (f"-{end}" if end else "")
                at = [int(n[:18]) for n in (start, end) if n]
                if at[-1] < at[0]:
                    backwards.append((name, number, f"`{citation}` is a range whose end ({at[-1]}) precedes its start ({at[0]})"))
                cited += [(name, number, path, citation, n) for n in at]
    faults = [(name, number, message, "Write the smaller number first.") for name, number, message in backwards]
    faults += [(name, number, f"{text} is unanchorable: no path was cited before it in the same section", "Write the path in front of it.")
               for name, number, text in loose]
    for name, number, path, citation, n in cited:
        text = files.text(path)
        lines = (text or "").splitlines()
        if text is None:
            why = f"points outside the repository at `{path}`" if outside(spec.root, path) else f"points at absent file `{path}`"
            faults.append((name, number, f"`{citation}` {why}", "Cite a file that exists, or drop the line number if the story is to create it. If it is no file, write it without backticks."))
        elif not 1 <= n <= len(lines):
            faults.append((name, number, f"`{citation}` line {n} is past end of file ({len(lines)} lines in `{path}`)", "Look the line up again."))
        elif not lines[n - 1].strip():
            faults.append((name, number, f"`{citation}` line {n} is blank in `{path}`", "Look the line up again."))
    for name, number, message, fix in dict.fromkeys(faults):
        yield spec.finding("anchor_resolution", spec.stale, message, fix, name, number)


def symbol_anchors(spec: Spec, files: Files) -> Iterator[Finding]:
    for name, body in spec.body():
        text = "\n".join(prose(body))
        for match in _SYMBOL_RE.finditer(text):
            path, line, symbol = match.group(1), int(match.group(2)[:18]), match.group(3)
            known = files.symbols(path) if files.text(path) is not None else None
            if known is None:
                continue
            spans, classes = known
            owner, _, own = symbol.rpartition(".")
            ranges = spans.get(own, []) if not owner or owner.split(".")[0] in classes else []
            if any(start <= line <= end for start, end in ranges):
                continue
            if ranges:
                message = f"{path}:{line} cites `{symbol}` which actually occupies lines {ranges[0][0]}-{ranges[0][1]}"
            else:
                message = f"cited symbol `{symbol}` in {path}:{line} is not defined in that file"
            yield spec.finding("symbol_anchors", spec.stale, message, "Correct the line, or the name.", name, text.count("\n", 0, match.start()) + 1)


def landing_reachability(spec: Spec, base: str, on_base: frozenset[str], ignored: Callable[[set[str]], set[str]]) -> Iterator[Finding]:
    """Files that this folder has and the base lacks. `ignored` says which of some paths git ignores."""
    rule = "landing_reachability"
    beside = spec.folder.rpartition("/")[0] or spec.folder

    def only_here(path: str) -> str | None:
        path = _from_root(spec.root, path)
        if path is None or path in on_base or not inside(spec.root, path):
            return None
        parents = {str(parent) for parent in PurePosixPath(path).parents}
        return None if parents & on_base or beside in parents else path

    cited: dict[str, tuple[str, int]] = {}
    named: dict[str, list[str]] = {}
    for name, body in spec.body():
        lines = prose(body)
        for number, line in enumerate(lines, 1):
            for match in _CITED_RE.finditer(line):
                if path := only_here(match.group(1)):
                    cited.setdefault(path, (name, number))
        for path in {only_here(token) for token in named_files("\n".join(lines))} - {None}:
            named.setdefault(path, []).append(name)
    skip = ignored({*cited, *named})
    missing = f"not on the base ({base[:8]}), which is what a story is built from"
    for path, (name, number) in cited.items():
        if path not in skip:
            yield spec.finding(
                rule, spec.stale, f"`{path}` is cited and is in this checkout, but it is {missing}",
                "Land the file first, run `git fetch origin` if it has landed since, or rewrite this against the base", name, number)
    if only_named := sorted(path for path in named if path not in cited and path not in skip):
        listed = ", ".join(f"`{path}` ({', '.join(named[path])})" for path in only_named)
        yield spec.finding(
            rule, "advisory", f"{listed}: in this checkout but {missing}",
            "Fine for a file a story is to create; a story that expects to find it there will not", named[only_named[0]][0])
