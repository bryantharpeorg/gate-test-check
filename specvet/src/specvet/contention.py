"""The `slice_contention` rule: two stories that may run at the same time and whose tasks name the same file."""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from .graph import ONLY_UNBUILT, Graph, find_path, merge_ordered, reachable
from .report import Finding
from .spec import PLAN, TASKS, Spec

RULE = "slice_contention"
_TEST_FOLDERS = frozenset({"specs", "tests", "test", "__tests__", "e2e"})
_TEST_NAME_RE = re.compile(r"test_.*|conftest\.py|.*_test\.\w+|.*\.(?:test|spec)\.[cm]?[jt]sx?")


@dataclass(frozen=True)
class Overlap:
    first: str
    second: str
    files: str
    circle: str = ""  # the edges that already make `first` wait for `second`, so `second` can't be put after it


@dataclass(frozen=True)
class Writes:
    """What a story's entry in the Refinement Record says it writes."""

    paths: frozenset[str] = frozenset()
    nothing: bool = False
    shared: frozenset[tuple[str, str]] = frozenset()  # (path, the other story)


def overlaps(spec: Spec, graph: Graph) -> list[Overlap]:
    """Every pair that shares a file and that nothing orders or waives. Each one found counts as ordered for the next."""
    waits = {key: node.waits for key, node in graph.items()}
    merged = {key: list(node.depends_on_merged) for key, node in graph.items()}
    order, found = list(graph), []
    for position, later in enumerate(order):
        for earlier in reversed(order[:position]):
            shared = spec.files.get(earlier, frozenset()) & spec.files.get(later, frozenset())
            one, other = graph[earlier], graph[later]
            if (not shared or earlier in [*other.waits, *other.concurrent_with] or later in [*one.waits, *one.concurrent_with]
                    or merge_ordered(waits, merged, later, earlier) or merge_ordered(waits, merged, earlier, later)):
                continue
            files = ", ".join(f"`{name}`" for name in sorted(shared))
            if circle := find_path(waits, earlier, later):
                found.append(Overlap(earlier, later, files, " → ".join(circle)))
                continue
            waits[later].append(earlier)
            merged[later].append(earlier)
            found.append(Overlap(earlier, later, files))
    return found


def _circle(overlap: Overlap) -> tuple[str, str]:
    one, two = overlap.first, overlap.second
    return (f"{one} and {two} both name {overlap.files} in their task phases, so whichever lands second is rejected for the other's "
            f"change. {one} already waits on {two} ({overlap.circle}), but on its *verification*, which is not its merge — so the "
            f"collision stands, and the edge that would fix it ({two} after {one}) would close a cycle",
            f"Three fixes, the first usually right: make that edge `depends_on_merged` so {one} waits for {two} to land; move the "
            f"shared file into one story; or declare `concurrent_with: [{one}]` on {two} if they touch it safely")


def order(spec: Spec, graph: Graph) -> tuple[Graph | None, list[Finding]]:
    """With `order`: the graph with an edge added for each overlap, or the refusals if that closes a cycle."""
    if spec.settings.contention != "order":
        return graph, []
    found = overlaps(spec, graph)
    if stuck := [spec.finding("workgraph", "refusal", *_circle(o), key=o.second) for o in found if o.circle]:
        return None, stuck
    added = dict(graph)
    for o in found:
        added[o.second] = replace(added[o.second], depends_on_merged=[*added[o.second].depends_on_merged, o.first])
    return added, []


def check(spec: Spec, declared: Graph, graph: Graph, writes: Mapping[str, Writes], unfilled: bool) -> Iterator[Finding]:
    """`declared` is the graph as written, `graph` the one `order` made of it."""
    for o in overlaps(spec, declared):
        if spec.settings.contention == "order":
            yield spec.finding(
                RULE, "advisory", f"inferred, not declared: {o.second}'s task phase and {o.first}'s both name {o.files}, and the spec "
                "declares no ordering between them. Raced, whichever lands second is rejected for the other's change, so "
                f"{o.second} — the later-declared of the two — waits for {o.first} to merge",
                f"Declare `concurrent_with: [{o.first}]` on {o.second} to run them together anyway", TASKS, key=o.second)
        elif o.circle:
            message, fix = _circle(o)
            yield spec.finding(RULE, "advisory", f"not ordered, because slice contention is advice here: {message}", fix, TASKS, key=o.second)
        else:
            yield spec.finding(
                RULE, "advisory", f"{o.first} and {o.second} both name {o.files} in their task phases and are not ordered: slice contention is "
                "advice here. They run in parallel. If they collide, the second to land is rebased, or rerun on the new head",
                "Declare `depends_on_merged` to order them, or `concurrent_with` to silence this", TASKS, key=o.second)
    if spec.state != "landed" and not unfilled:
        yield from _silent(spec, graph, writes)


def _is_production(path: str) -> bool:
    *folders, name = path.split("/")
    return not _TEST_NAME_RE.fullmatch(name) and _TEST_FOLDERS.isdisjoint(folders)


def _silent(spec: Spec, graph: Graph, writes: Mapping[str, Writes]) -> Iterator[Finding]:
    """A story whose tasks name no file overlaps with nothing, which is not the same as being clear. What the Refinement
    Record says it writes is compared instead."""
    waits = {key: node.waits for key, node in graph.items()}
    upstream = {key: reachable(waits, key) for key in graph}
    for key, named in spec.files.items():
        own = writes.get(key, Writes())
        if key not in graph or own.nothing or any(map(_is_production, named)):
            continue
        beside = [other for other in graph if other not in upstream[key] and key not in upstream[other]
                  and other not in graph[key].concurrent_with and key not in graph[other].concurrent_with]
        opening = f"{key}'s tasks name no production file"
        if not own.paths:
            if beside:
                yield spec.finding(
                    RULE, "advisory", f"{opening}, so this check cannot see whether it collides with {_listed(beside)}, which may run at "
                    "the same time", "Name the file in one of its tasks, or declare it in the Refinement Record's `writes`", TASKS, key=key)
            continue
        for other in beside:
            theirs = writes.get(other, Writes())
            shared = sorted(path for path in own.paths & (spec.files.get(other, frozenset()) | theirs.paths)
                            if (path, other) not in own.shared and (path, key) not in theirs.shared)
            if shared:
                yield spec.finding(
                    RULE, "advisory", f"{opening}, but its Refinement Record writes {', '.join(f'`{path}`' for path in shared)}, and so "
                    f"does {other}, which may run at the same time",
                    f"Order them with `depends_on_merged`, or declare the pair in `shared_writes`. {ONLY_UNBUILT}", PLAN, key=key)


def _listed(keys: Sequence[str]) -> str:
    return f"{', '.join(keys[:-1])} and {keys[-1]}" if len(keys) > 1 else keys[0]
