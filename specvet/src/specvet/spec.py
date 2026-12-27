"""One spec folder, its three documents opened once, and the Markdown shared by the rules."""
from __future__ import annotations

import re
import reprlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from .git import inside
from .markdown import Problem, Requirement, body, read_spec, sections, split_front_matter
from .report import Finding, Settings

SPEC, PLAN, TASKS = DOCUMENTS = ("spec.md", "plan.md", "tasks.md")
STATES = ("draft", "ready", "deferred", "landed")

_TOKEN_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]*")
_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]*[A-Za-z0-9_]\.([A-Za-z][A-Za-z0-9]{0,7})$")
# A name without a folder is one prose word away from `e.g.`, so only these endings count as a file.
_BARE_EXTENSIONS = frozenset("py md yaml yml json toml cfg ini txt sh bash sql lock html css js ts rs go".split())
# What YAML can write and Python can't: half a character, and a number of thousands of digits.
_UNPRINTABLE_RE = re.compile(r"\\(?:u|U0000)[dD][89a-fA-F]|[\da-fA-F_:]{1000}")


_SHORT = reprlib.Repr()  # a few YAML aliases can stand for a value of endless length
_SHORT.maxlevel, _SHORT.maxdict, _SHORT.maxlist, _SHORT.maxstring, _SHORT.maxother = 4, 20, 20, 300, 300
shown = _SHORT.repr


def quoted(values: Iterable[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class BadYaml(ValueError):
    def __init__(self, error: Exception):
        super().__init__(" ".join(str(error).split()))
        self.line = getattr(getattr(error, "problem_mark", None), "line", 0)  # from 0, in the text that was loaded


def load_yaml(text: str, loader: type = yaml.SafeLoader) -> Any:
    try:
        if found := _UNPRINTABLE_RE.search(text):
            raise ValueError(f"{found.group()[:20]} can't be printed")
        return yaml.load(text, Loader=loader)
    except Exception as error:  # besides its own errors the library lets through ValueError for 2026-13-45, and others
        raise BadYaml(error) from error


def front_matter(text: str) -> dict[str, Any]:
    """The front matter if it is a mapping. What is wrong with it is the `frontmatter` rule's business."""
    try:
        loaded = load_yaml(split_front_matter(text)[0] or "")
    except BadYaml:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def named_files(text: str) -> frozenset[str]:
    """Every file `text` names, by path or by a bare name with a known ending. The three spec documents don't count."""
    found: set[str] = set()
    for match in _TOKEN_RE.finditer(text):
        token = match.group(0).rstrip("./-").removeprefix("./")
        _, slash, name = token.rpartition("/")
        ending = _FILENAME_RE.match(name)
        if ending and (slash or (ending.group(1).lower() in _BARE_EXTENSIONS and name not in DOCUMENTS)):
            found.add(token)
    return frozenset(found)


@dataclass
class Spec:
    root: Path  # the folder that is checked
    folder: str  # the spec's folder from there: specs/012-late-fees
    settings: Settings = field(default_factory=Settings)
    state: str = "draft"  # the one that counts, which isn't always what the front matter says
    text: dict[str, str] = field(init=False, default_factory=dict)  # by document name
    unreadable: dict[str, str] = field(init=False, default_factory=dict)  # why a document isn't in `text`

    def __post_init__(self) -> None:
        for name in DOCUMENTS:
            path = self.root / self.folder / name
            if any((self.root / part).is_symlink() for part in [f"{self.folder}/{name}", *map(str, Path(self.folder, name).parents)]):
                self.unreadable[name] = "is a link, or in a linked folder"
            elif not inside(self.root, f"{self.folder}/{name}"):
                self.unreadable[name] = "is missing"
            else:
                try:
                    self.text[name] = path.read_text(encoding="utf-8")
                except UnicodeDecodeError as error:
                    self.unreadable[name] = f"is not valid UTF-8 (byte {error.start})"

    @property
    def name(self) -> str:
        return self.folder.rpartition("/")[2]

    def finding(self, rule: str, level: str, message: str, fix: str = "", doc: str = SPEC, line: int | None = None,
                key: str | None = None) -> Finding:
        return Finding(rule, level, message, fix, f"{self.folder}/{doc}", line, key)

    def cannot_read(self, rule: str, doc: str, why: str) -> Finding:
        wrong = self.unreadable[doc]
        fix = f"Write {doc}" if wrong == "is missing" else f"Save {doc} as UTF-8 text" if "UTF-8" in wrong else f"Put an ordinary file at {doc}"
        return self.finding(rule, "refusal", f"{doc} {wrong}; {why}", fix + ".", doc)

    @cached_property
    def front(self) -> dict[str, Any]:
        return front_matter(self.text.get(SPEC, ""))

    @property
    def stale(self) -> str:
        """The level of a finding that only matters while the spec can still be built."""
        return "refusal" if self.state in ("draft", "ready") else "advisory"

    @cached_property
    def _read(self) -> tuple[list[Requirement], list[Problem]]:
        return read_spec(self.text.get(SPEC, ""))

    @property
    def requirements(self) -> list[Requirement]:
        """Empty if any of them can't be read: half a spec is not checked as if it were whole."""
        return [] if self._read[1] else self._read[0]

    @property
    def problems(self) -> list[Problem]:
        return self._read[1]

    @property
    def stories(self) -> list[Requirement]:
        return [r for r in self.requirements if r.is_story]

    @cached_property
    def phases(self) -> dict[str, tuple[int, int]]:
        """Story key -> the lines of its phase in tasks.md, (first, after the last) from 0."""
        found = {}
        for story in self.stories:
            names = re.compile(rf"\bUser Story\s+{story.key[2:]}(?!\d)")
            if at := sections(self.text.get(TASKS, ""), lambda _, title: names.search(title) is not None):
                found[story.key] = at[0]
        return found

    def phase(self, key: str) -> str:
        start, end = self.phases.get(key, (0, 0))
        return "\n".join(self.text.get(TASKS, "").splitlines()[start:end])

    @cached_property
    def files(self) -> dict[str, frozenset[str]]:
        """Story key -> the files its phase in tasks.md names. A story without a phase is left out."""
        return {key: named_files(self.phase(key)) for key in self.phases}

    def body(self) -> Iterator[tuple[str, str]]:
        """Each document without front matter."""
        for name, text in self.text.items():
            yield name, body(text) if name == SPEC else text
