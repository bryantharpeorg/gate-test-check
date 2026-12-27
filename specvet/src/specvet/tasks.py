"""The rules that need nothing but the three documents: can the stories be read, and does tasks.md have work for each?"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from .graph import ONLY_UNBUILT, Graph
from .markdown import STORY_FORM, hidden_scenarios, mask_fences, open_fence, prose, unread
from .record import story_entry_problem
from .report import Finding
from .spec import DOCUMENTS, PLAN, SPEC, TASKS, Spec

_SCENARIO_ID_RE = re.compile(r"US\d+-S\d+")
_TASK_RE = re.compile(r"^\s*[-*]\s+(?:\[[^\]]*\]\s+)?\*{0,2}(T\d{3}[a-z]?)\b")
_STORY_NAMED_RE = re.compile(r"\[US(\d{1,9})\]|\bspec\s+US(\d{1,9})-")
_FR_RE = re.compile(r"\bFR-(\d+)((?:/(?:FR-)?\d+)*)")  # FR-001/002 names two
_FR_RANGE_RE = re.compile(r"\bFR-(\d{1,9})(?:\s*(?:to|through|[-–—]|\.{2,3})\s*FR-|[-–])(\d{1,9})\b")


def stories(spec: Spec) -> Iterator[Finding]:
    """The rule `stories`: everything the reader can't use, all at once."""
    if SPEC not in spec.text:
        yield spec.cannot_read("stories", SPEC, "there is nothing to check")
        return
    for problem in [*spec.problems, *unread(spec.text[SPEC])]:
        yield spec.finding("stories", "refusal", problem.message, problem.fix, line=problem.line, key=problem.key)
    for name, text in spec.text.items():
        if line := open_fence(text):
            yield spec.finding("stories", "refusal", "this code fence isn't closed before the next one opens or the file ends, so what follows counts as code", "Close it.", name, line)
    if not spec.problems and not spec.stories:
        yield spec.finding("stories", "refusal", "the spec holds no user story, so there is nothing to build or to judge",
                           f"Add a section headed like this: {STORY_FORM}")


def scenario_coverage(spec: Spec) -> Iterator[Finding]:
    rule = "scenario_coverage"
    for hidden in hidden_scenarios(spec.text[SPEC]):
        yield spec.finding(rule, "refusal", hidden.message, hidden.fix, line=hidden.line, key=hidden.key)
    if TASKS not in spec.text:
        yield spec.cannot_read(rule, TASKS, "cannot check scenario coverage")
        return
    named = set(_SCENARIO_ID_RE.findall(spec.text[TASKS]))
    if missing := sorted({scenario.id for story in spec.stories for scenario in story.scenarios} - named):
        yield spec.finding(rule, "advisory", f"acceptance scenarios with no task reference: {', '.join(missing)}",
                           "Name each in the task that proves it.", TASKS)


def prompt_assembly(spec: Spec, graph: Graph) -> Iterator[Finding]:
    """Whether a builder can be handed each story: its phase in tasks.md and its entry in the Refinement Record."""
    rule = "prompt_assembly"
    if spec.unreadable:
        for name in (name for name in DOCUMENTS if name in spec.unreadable):
            yield spec.cannot_read(rule, name, "no story can be handed to a builder until it is there")
        return
    for key in graph:
        if key not in spec.phases:
            yield spec.finding(rule, "refusal", f"{TASKS} declares no phase naming user story {key}, so this story has no task phase to work",
                               f"Add a heading such as `## Phase 3: User Story {key[2:]}` with its tasks under it.", TASKS, key=key)
        elif problem := story_entry_problem(spec.text[PLAN], key):
            yield spec.finding(rule, "refusal", f"the Refinement Record cannot be narrowed to {key}: {problem}",
                               "Repair that entry in the Refinement Record.", PLAN, key=key)


@dataclass(frozen=True)
class _Task:
    id: str
    line: int  # from 0
    text: str


def _tasks(text: str) -> list[_Task]:
    """Each task item with the lines indented under it."""
    lines = text.splitlines()
    in_code = mask_fences(lines)
    found: list[_Task] = []
    index = 0
    while index < len(lines):
        match = None if in_code[index] else _TASK_RE.match(lines[index])
        start = index
        index += 1
        if not match:
            continue
        while index < len(lines) and not in_code[index] and lines[index].strip() and lines[index][0].isspace() and not _TASK_RE.match(lines[index]):
            index += 1
        found.append(_Task(match.group(1), start, "\n".join(lines[start:index])))
    return found


def slice_coverage(spec: Spec, graph: Graph) -> Iterator[Finding]:
    """Tasks that sit outside the phase of the story they name, so that story's builder never sees them."""
    rule = "slice_coverage"
    phases = {key: spec.phases[key] for key in graph if key in spec.phases}
    tasks = _tasks(spec.text[TASKS])
    orphans: list[str] = []
    for task in tasks:
        within = [key for key, (start, end) in phases.items() if start <= task.line < end]
        named = [f"US{n}" for n in sorted({int(a or b) for a, b in _STORY_NAMED_RE.findall(task.text)})]
        if not named and not within:
            orphans.append(task.id)
        for key in (key for key in named if key not in within):
            if within:
                there = " and ".join(within)
                yield spec.finding(
                    rule, "refusal", f"task {task.id} names story {key}, but it sits inside the task phase of {there} — the builder of "
                    f"{key} is never shown it, and the builder of {there} is shown it instead",
                    f"Move it to {key}'s phase, or correct the story it names.", TASKS, task.line + 1, key)
            elif key in phases:
                yield spec.finding(
                    rule, "refusal", f"task {task.id} names story {key}, but it falls outside the task phase of {key} and inside no other "
                    "— no builder is shown it", f"Move it to {key}'s phase.", TASKS, task.line + 1, key)
    if orphans:
        yield spec.finding(
            rule, "note", f"task ids inside no story's phase and naming no story, so they reach no builder: {', '.join(orphans)} — expected "
            "in a setup or verification phase someone works by hand, a defect anywhere else", doc=TASKS)
    if spec.state != "landed":
        yield from _misplaced_requirements(spec, graph, phases, tasks)


def _named_requirements(text: str) -> set[str]:
    named: set[str] = set()
    for first, rest in _FR_RE.findall(text):
        named |= {f"FR-{number}" for number in [first, *re.findall(r"\d+", rest)]}
    for first, last in _FR_RANGE_RE.findall(text):
        named |= {f"FR-{number:0{len(first)}d}" for number in range(int(first), min(int(last), int(first) + 999) + 1)}
    return named


def _misplaced_requirements(spec: Spec, graph: Graph, phases: dict[str, tuple[int, int]], tasks: Sequence[_Task]) -> Iterator[Finding]:
    """Requirements assigned to one story while the only tasks that name them are another's."""
    named = {key: [(task.id, _named_requirements(task.text)) for task in tasks if start <= task.line < end]
             for key, (start, end) in phases.items()}
    owners: dict[str, list[str]] = {}
    for key, node in graph.items():
        for requirement in node.implements:
            owners.setdefault(requirement, []).append(key)
    for requirement, own in owners.items():
        elsewhere = {key: ids for key, found in named.items() if (ids := [i for i, names in found if requirement in names])}
        if not elsewhere or any(key not in named or key in elsewhere for key in own):
            continue
        assigned = " and ".join(own)
        work = " and ".join(f"{key}'s phase ({', '.join(ids)})" for key, ids in elsewhere.items())
        yield spec.finding(
            "slice_coverage", "advisory", f"{requirement} is assigned to {assigned}, but the only tasks citing it are in {work}. The judge "
            f"scores a story only on its own diff, so {assigned} cannot show {requirement} met there",
            f"Put {requirement} in the `implements` of the story whose diff will contain its code, or cite it in the task of {assigned} that "
            f"builds it. {ONLY_UNBUILT}", TASKS, key=requirement)


_CHECKBOX_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[[ xX]\]\s")
_CODE_SPAN_RE = re.compile(r"(`+).+?\1")


def unfilled(spec: Spec) -> list[tuple[str, int, str]]:
    """(document, line, text) of each blank left to fill: a line that opens with the marker, or a checkbox that has it."""
    marker = spec.settings.todo_marker
    opens = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:T\d+\s+)?(?:\[[^\[\]]+\]\s*)*" + re.escape(marker))
    return [(name, number, line.strip()) for name, text in spec.text.items() for number, line in enumerate(prose(text), 1)
            if opens.match(line) or (_CHECKBOX_RE.match(line) and marker in _CODE_SPAN_RE.sub("", line))]


def sentinels(spec: Spec, blanks: Sequence[tuple[str, int, str]]) -> Iterator[Finding]:
    for name, line, text in blanks:
        yield spec.finding("sentinels", "note", f"{text} — a blank still to fill in", doc=name, line=line)
