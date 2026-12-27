"""The `workgraph` rule: the `## Work Graph` section says which story waits for which, and what each implements."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from .markdown import body, fenced_blocks, like_headings, sections
from .report import Finding
from .spec import SPEC, BadYaml, Spec, load_yaml, named_files, quoted, shown

RULE = "workgraph"
HEADING = "Work Graph"
_REQUIRED = ("depends_on", "implements")
_OPTIONAL = ("timeout", "depends_on_merged", "concurrent_with", "consumes", "kind")
_IGNORED = ("persona",)  # accepted so that existing specs stay valid
_SYMBOL_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")

ONLY_UNBUILT = "Edit only a story that has not been built"
NO_GRAPH = (f"Write one: under the heading `## {HEADING}` a ```yaml block with an entry for each story, such as `US1: {{depends_on: [], "
            "implements: [FR-001]}`. `specvet guide` shows a whole one.")

Refuse = Callable[[str | None, str, str], None]  # story key, message, fix


@dataclass(frozen=True)
class Node:
    """One story of the graph. `depends_on` waits until a story is verified, `depends_on_merged` until it has merged."""

    key: str
    implements: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    depends_on_merged: list[str] = field(default_factory=list)
    concurrent_with: list[str] = field(default_factory=list)
    consumes: dict[str, list[str]] | None = None
    kind: str | None = None

    @property
    def waits(self) -> list[str]:
        return [*self.depends_on, *self.depends_on_merged]


Graph = dict[str, Node]  # in the order of the stories in the spec


def compile_graph(spec: Spec) -> tuple[Graph | None, list[Finding]]:
    """The declared graph, or None and every reason why it isn't one. Each stage needs the one before it."""
    text = body(spec.text[SPEC])
    at = sections(text, lambda level, title: level == 2 and title.strip() == HEADING)
    like = like_headings(text, HEADING)
    first, block = (at[0][0] + 1, []) if at else (1, [])
    refused: list[Finding] = []

    def refuse(key: str | None, message: str, fix: str, line: int | None = None) -> None:
        if key and not line:
            line = next((first + 1 + n for n, row in enumerate(block) if re.match(rf"['\"]?{re.escape(key)}['\"]?\s*:", row)), None)
        refused.append(spec.finding(RULE, "refusal", message, fix, line=line or first, key=key))

    if not at or len(like) > 1:
        refuse(None, f"the spec must declare exactly one `## {HEADING}` section; found {len(like) if at else 'no'}",
               "Keep one such section, and give other headings other words." if at else NO_GRAPH, like[-1] + 1 if like else None)
        return None, refused
    blocks = fenced_blocks(text, *at[0])
    if len(blocks) != 1:
        refuse(None, f"the `## {HEADING}` section must hold exactly one fenced YAML block declaring the graph; found "
               f"{len(blocks) or 'none'}", "Put the whole graph in one ```yaml block.")
        return None, refused
    start, block = blocks[0]
    first = start
    try:
        loaded = load_yaml("\n".join(block))
    except BadYaml as error:
        refuse(None, f"the block must be a mapping of story id → declaration, and it is not valid YAML: {error}", "Repair the YAML.",
               start + 1 + error.line)
        return None, refused
    if not isinstance(loaded, dict):
        refuse(None, f"the block must be a mapping of story id → declaration mapping, got {type(loaded).__name__}",
               "Write one `US1:` entry per story, with its keys indented under it.")
        return None, refused

    declared = {}
    for key, entry in loaded.items():
        if node := _node(str(key), entry, refuse):
            declared[node.key] = node
    requirements = [r.key for r in spec.requirements if not r.is_story]
    for stage in (_names, _both_edges, _consumption, _cycle):
        if refused:
            return None, refused
        stage(declared, [story.key for story in spec.stories], requirements, refuse)
    if refused:
        return None, refused
    graph = {story.key: declared[story.key] for story in spec.stories}
    _consumed_files(spec, graph, refuse)
    return (None, refused) if refused else (graph, [])


def _is_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _node(key: str, body: Any, refuse: Refuse) -> Node | None:
    def no(message: str, fix: str) -> None:
        refuse(key, message, fix)

    if not isinstance(body, dict):
        return no(f"declaration must be a mapping of {', '.join(_REQUIRED)} (and optionally {', '.join(_OPTIONAL)}), got "
                  f"{type(body).__name__}", "Write the keys indented under the story id.")
    if unknown := [str(name) for name in body if name not in (*_REQUIRED, *_OPTIONAL, *_IGNORED)]:
        return no(f"declaration carries unknown key(s) {quoted(unknown)}; the grammar is {quoted([*_REQUIRED, *_OPTIONAL])}",
                  "Remove or rename them.")
    complete = True
    for name in _REQUIRED:
        if name not in body:
            no(f"declaration omits required key '{name}'", "Add it. It is a list, which may be empty: `[]`.")
        elif not _is_list(body[name]):
            no(f"'{name}' must be a list of ids, got {shown(body[name])}", "Write it as a YAML list.")
        else:
            continue
        complete = False
    timeout = body.get("timeout")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0):
        return no(f"'timeout' must be a positive integer of seconds, got {shown(timeout)}", "Correct it or remove it.")
    if not complete:
        return None
    for name in ("depends_on_merged", "concurrent_with"):
        if not _is_list(body.get(name, [])):
            return no(f"'{name}' must be a list of ids, got {shown(body[name])}", "Write it as a YAML list.")
    consumes = body.get("consumes")
    if "consumes" in body and (wrong := _bad_consumes(consumes)):
        return no(*wrong)
    kind = body.get("kind")
    if "kind" in body and kind != "contract":
        return no(f"'kind' must be the string 'contract', got {shown(kind)}", "Correct it or remove it.")
    return Node(key, body["implements"], body["depends_on"], body.get("depends_on_merged", []), body.get("concurrent_with", []), consumes, kind)


def _bad_consumes(consumes: Any) -> tuple[str, str] | None:
    if not isinstance(consumes, dict):
        return (f"'consumes' must be a mapping from story ids to non-empty lists of artifacts, got {shown(consumes)}",
                "Write `consumes: {US1: [path/file.py::name]}`, or `{}`.")
    for parent, artifacts in consumes.items():
        if not isinstance(parent, str) or not isinstance(artifacts, list) or not artifacts:
            return (f"'consumes' needs a string story id and a non-empty list of artifacts, got {shown(parent)}: {shown(artifacts)}",
                    "Write `consumes: {US1: [path/file.py::name]}`.")
        for artifact in artifacts:
            path, separator, symbol = artifact.partition("::") if isinstance(artifact, str) else ("", "", "")
            if named_files(path) != {path} or ".." in PurePosixPath(path).parts or (separator and not _SYMBOL_RE.fullmatch(symbol)):
                return (f"'consumes' from {shown(parent)} names invalid artifact {shown(artifact)}",
                        "Name exactly one file, without parent traversal, optionally followed by :: and a symbol matching "
                        "[A-Za-z_][A-Za-z0-9_.]*")
    return None


def _names(nodes: Graph, stories: Sequence[str], requirements: Sequence[str], refuse: Refuse) -> None:
    for key in nodes:
        if key not in stories:
            refuse(key, "declares a graph entry for a story this spec does not declare", "Remove the entry, or write the story.")
    for key in stories:
        if key not in nodes:
            refuse(key, f"the spec declares this story and the `## {HEADING}` section does not", "Add an entry for it.")
    for key, node in nodes.items():
        if key in stories:
            _edges(node, nodes, refuse)
            if unknown := [name for name in node.implements if name not in requirements]:
                refuse(key, f"implements {quoted(unknown)}, which this spec does not declare",
                       "Correct the id, or write the requirement as `- **FR-001**: ... MUST ...`, below a heading that isn't part of a story.")


def _edges(node: Node, nodes: Graph, refuse: Refuse) -> None:
    for waits, of, name in ((node.depends_on, "", "depends_on"), (node.depends_on_merged, "the merge of ", "depends_on_merged")):
        if node.key in waits:
            return refuse(node.key, f"depends on {of}itself, so it could never be started", f"Remove {node.key} from its `{name}`.")
        if unknown := [key for key in waits if key not in nodes]:
            refuse(node.key, f"depends on {of}{quoted(unknown)}, which no declaration names", "Correct the id, or remove it.")
    if node.key in node.concurrent_with:
        refuse(node.key, "declares itself safe to run concurrently with itself; a story never races itself, so this waives nothing",
               f"Remove {node.key} from its `concurrent_with`.")
    elif unknown := [key for key in node.concurrent_with if key not in nodes]:
        refuse(node.key, f"declares it may run concurrently with {quoted(unknown)}, which no declaration names", "Correct the id, or remove it.")


def _both_edges(nodes: Graph, _stories: Sequence[str], _requirements: Sequence[str], refuse: Refuse) -> None:
    for key, node in nodes.items():
        if both := set(node.depends_on) & set(node.depends_on_merged):
            refuse(key, f"lists {quoted(sorted(both))} in both `depends_on` and `depends_on_merged` — an edge waits for either "
                   "verification or merge, never both", "Keep `depends_on_merged` if it needs the other story's code.")


def _consumption(nodes: Graph, _stories: Sequence[str], _requirements: Sequence[str], refuse: Refuse) -> None:
    """Once one story says what its edges carry, or is a contract, every story has to."""
    if all(node.consumes is None and node.kind is None for node in nodes.values()):
        return
    for key, node in nodes.items():
        consumes = node.consumes or {}
        if node.consumes is None:
            refuse(key, f"{key} declares no consumes, and this spec names what its edges carry on other stories",
                   "Declare `consumes: {}` if it consumes nothing")
        if node.depends_on:
            parents = ", ".join(node.depends_on)
            refuse(key, f"{key} waits on {parents} with a pass-edge, which puts none of {parents}'s code in {key}'s base",
                   f"Wait on its merge (`depends_on_merged`) and name what {key} consumes from it, or remove the edge so the two "
                   "run in parallel")
        if unnamed := [parent for parent in node.depends_on_merged if parent not in consumes]:
            refuse(key, f"{key} waits on the merge of {quoted(unnamed)} and names nothing it consumes from it",
                   "Name the artifact in `consumes`, or remove the edge so the two run in parallel")
        if unrelated := [parent for parent in consumes if parent not in node.depends_on_merged]:
            refuse(key, f"{key} names {quoted(unrelated)} in `consumes`, but they are not its `depends_on_merged` edges",
                   "Add the edge, or remove it from `consumes`.")
    for key in (key for key, node in nodes.items() if node.kind == "contract"):
        consumers = {other: (node.consumes or {})[key] for other, node in nodes.items() if other != key and key in (node.consumes or {})}
        if not consumers:
            refuse(key, f"a contract story exists to be built against, and nothing consumes {key}", "Name it in a `consumes`, or drop `kind`.")
        for consumer, artifacts in consumers.items():
            for artifact in (a for a in artifacts if "::" not in a):
                refuse(consumer, f"{consumer} consumes the file {artifact} from contract {key}",
                       "A contract lands named interfaces, so name the symbol")


def _cycle(nodes: Graph, _stories: Sequence[str], _requirements: Sequence[str], refuse: Refuse) -> None:
    if cycle := find_cycle({key: node.waits for key, node in nodes.items()}):
        refuse(cycle[0], f"these stories wait on each other and none can ever start: {' → '.join(cycle)}", "Remove one of these edges.")


def _consumed_files(spec: Spec, graph: Graph, refuse: Refuse) -> None:
    for key, node in graph.items():
        for parent, artifacts in (node.consumes or {}).items():
            if parent not in spec.phases:
                continue
            for artifact in artifacts:
                path, _, symbol = artifact.partition("::")
                missing = "path" if path not in spec.files[parent] else "symbol" if symbol not in spec.phase(parent) else ""
                if missing:
                    refuse(key, f"{key} consumes path '{path}', symbol '{symbol or '(none)'}', from {parent}; that parent's task phase "
                           f"does not name the {missing}", f"Name it in one of {parent}'s tasks, or correct `consumes`.")


def merge_ordered(waits: Mapping[str, Sequence[str]], merged: Mapping[str, Sequence[str]], waiter: str, target: str) -> bool:
    """Whether `target` has merged before `waiter` starts, over any number of edges."""
    return any(target in merged.get(key, ()) for key in reachable(waits, waiter))


def unassigned(spec: Spec, graph: Graph) -> Iterator[Finding]:
    given = {name for node in graph.values() for name in node.implements}
    for r in spec.requirements:
        if not r.is_story and r.key not in given:
            yield spec.finding(RULE, "refusal", f"no story implements {r.key}, so no builder would ever see it",
                               "Add it to the `implements` of the story that builds it.", line=r.line, key=r.key)


def pass_edges(spec: Spec, graph: Graph) -> Iterator[Finding]:
    waits = {key: node.waits for key, node in graph.items()}
    merged = {key: node.depends_on_merged for key, node in graph.items()}
    for key, node in graph.items():
        for needed in node.depends_on:
            if not merge_ordered(waits, merged, key, needed):
                yield spec.finding(
                    RULE, "advisory", f"{key} waits on {needed} with a pass-edge (`depends_on`): {key} starts from the base branch once "
                    f"{needed} is verified, so it will not contain {needed}'s code unless {needed} has already merged",
                    f"If {key} imports or extends anything {needed} writes, use `depends_on_merged`. {ONLY_UNBUILT}", key=key)


def reachable(waits: Mapping[str, Sequence[str]], start: str) -> set[str]:
    seen: set[str] = set()
    stack = [start]
    while stack:
        key = stack.pop()
        if key not in seen:
            seen.add(key)
            stack.extend(waits.get(key, ()))
    return seen


def find_path(waits: Mapping[str, Sequence[str]], start: str, goal: str) -> list[str] | None:
    seen: set[str] = set()

    def walk(key: str) -> list[str] | None:
        if key == goal:
            return [key]
        if key in seen:
            return None
        seen.add(key)
        return next(([key, *found] for other in waits.get(key, ()) if (found := walk(other))), None)

    return walk(start)


def find_cycle(waits: Mapping[str, Sequence[str]]) -> list[str] | None:
    return next(([key, *back] for key in waits for other in waits[key] if (back := find_path(waits, other, key))), None)
