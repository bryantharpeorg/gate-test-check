"""Reads a spec's Markdown: headings, fences, user stories with their scenarios, and functional requirements."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field

HEADER_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}(?!.*`)|~{3,})(.*)$")
_STORY_RE = re.compile(r"^User Story\s+(\d+)\s*[-–—]\s*(.+?)\s*\(Priority:\s*(P\d+)\)$")
_NUMBERED_RE = re.compile(r"^-\s+\*\*((?:FR|SC)-\d{1,9})\*\*:\s*(.*)$")
# What an author may have meant as one of those two: a heading with "story" and a number, a line that begins with a number and goes on
# with a colon or a MUST. `aside` is what a bold label holds besides the number: **FR-001 (new)**: ...
_LIKE_STORY_RE = re.compile(
    r"^\s*(?:#{1,6}(?P<opens>[\W\d_]*user[\W_]*story)(?=\d|[\W_].*\d)|#{2,6}(?:.*?\bstory|[\W\d_]*us)(?=[\W_]*\d))[\W_]*(?P<number>\d*)", re.IGNORECASE)
_LIKE_NUMBERED_RE = re.compile(
    r"^(?:[\W_]|\d{1,9}[.)]|x(?=\]))*(?P<kind>N?FR|SC)[\W_]?(?P<number>\d+\w*)(?!\w)(?P<rest>[\W_]*:|(?!\W*(?:and |to )?(?:N?FR|SC)\W?\d).*\b(?-i:MUST|SHALL)\b"
    r"|(?P<aside>[^*:]*)(?::\*\*|\*\*\s*:))(?P<more>.*)$", re.IGNORECASE)
_UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-{2,})\s*$")
_SCENARIOS_MARKER_RE = re.compile(r"^\*\*Acceptance Scenarios\*\*:?\s*$")
_ITEM_RE = re.compile(r"^(\d{1,9})\.\s+(.*)$")  # at the left margin; what belongs to it is indented, or directly under it
_OPENS_RE = re.compile(r"(?:[-*+]|\d{1,9}[.)]|#{1,6})\s|`{3}|~{3}|[>|]|<!--|(?:[-*_]\s*){3,}$")  # a line that starts something of its own
_STEP_RE = re.compile(r"\*\*(?:Given|When|Then|And)\*\*")
_GIVEN_RE = re.compile(r"(?:\*\*|__)[\s*_]*Given\b", re.IGNORECASE)
_MARK_RE = re.compile(r"^(?:[\s>]|(?:[-*+]|\d{1,9}[.)])\s)*")  # what stands before the words of a list item
_STEP_LINE_RE = re.compile(r"^\s*(?:(?P<number>\d+[.)])\s+|[-*+]\s+)?\*\*(?:Given|When|Then|And)\*\*")

STORY_FORM = "### User Story 2 - Return a book (Priority: P2)"
NUMBERED_FORM = "- **FR-001**: The fee MUST be 20 cents a day."


@dataclass(frozen=True)
class Scenario:
    id: str  # US1-S2, counted by position
    steps: list[str]
    text: str  # the list item, word for word
    line: int


@dataclass(frozen=True)
class Requirement:
    """A user story (US1), with its scenarios, or a functional requirement (FR-001), without."""

    key: str
    title: str
    text: str
    line: int
    scenarios: list[Scenario] = field(default_factory=list)

    @property
    def is_story(self) -> bool:
        return self.key.startswith("US")


@dataclass(frozen=True)
class Problem:
    """Something the reader can't use. `line` counts from 1."""

    key: str
    line: int
    message: str
    fix: str


def split_front_matter(text: str) -> tuple[str | None, str]:
    """(the YAML between the leading `---` lines, the rest), or (None, everything) without such a pair."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                return "\n".join(lines[1:index]), "\n".join(lines[index + 1:])
    return None, text


def body(text: str) -> str:
    """`text` without front matter, whose lines are kept empty so that numbers still fit."""
    block, rest = split_front_matter(text)
    return text if block is None else "\n" * (len(text.splitlines()) - rest.count("\n") - 1) + rest


def _fences(lines: Sequence[str]) -> tuple[list[bool], int]:
    masked: list[bool] = []
    opened, at, nested = "", 0, 0
    for number, line in enumerate(lines, 1):
        match = _FENCE_RE.match(line)
        if not opened:
            opened, at = (match.group(1), number) if match else ("", 0)
            masked.append(bool(match))
            continue
        masked.append(True)
        if match and match.group(1).startswith(opened):
            if match.group(2).strip():
                nested = nested or at
            else:
                opened, at = "", 0
    return masked, nested or at


def mask_fences(lines: Sequence[str]) -> list[bool]:
    """Which lines are inside a fenced block, its fences included. An unclosed fence reaches the end of the file."""
    return _fences(lines)[0]


def open_fence(text: str) -> int:
    """The line, from 1, of a fence that is never closed, or in which one with a label opens, as if it had been. Else 0."""
    return _fences(text.splitlines())[1]


def prose(text: str) -> list[str]:
    """The lines of `text`, those in fenced blocks emptied, so numbers still fit."""
    lines = text.splitlines()
    return ["" if fenced else line for line, fenced in zip(lines, mask_fences(lines))]


def section_end(lines: Sequence[str], in_code: Sequence[bool], start: int, level: int) -> int:
    for index in range(start + 1, len(lines)):
        header = None if in_code[index] else HEADER_RE.match(lines[index])
        if header and len(header.group(1)) <= level:
            return index
    return len(lines)


def sections(text: str, names: Callable[[int, str], bool]) -> list[tuple[int, int]]:
    """(first line, line after the last), from 0, of each section whose heading level and title `names` accepts."""
    lines = text.splitlines()
    in_code = mask_fences(lines)
    headers = [(i, HEADER_RE.match(line)) for i, line in enumerate(lines) if not in_code[i]]
    return [(i, section_end(lines, in_code, i, len(h.group(1)))) for i, h in headers if h and names(len(h.group(1)), h.group(2))]


def like_headings(text: str, name: str) -> list[int]:
    """The lines, from 0, of the headings that say `name` in any spelling, `## The work-graph (new)` too."""
    like = re.compile(r"\s*#{1,6}[\W\d_]*(?:the\s+)?" + name.replace(" ", r"[\W_]*") + r"\b", re.IGNORECASE)
    return [n for n, line in enumerate(prose(text)) if like.match(line)]


def fenced_blocks(text: str, start: int, end: int) -> list[tuple[int, list[str]]]:
    """(line of the opening fence, from 1, and the lines in it) of each fenced block in a section."""
    lines = text.splitlines()
    in_code = mask_fences(lines)
    opens = [n for n in range(start, end) if in_code[n] and (n == start or not in_code[n - 1])]
    ends = [next((stop for stop in range(n, end) if not in_code[stop]), end) for n in opens]
    return [(n + 1, lines[n + 1: max(n + 1, stop - 1)]) for n, stop in zip(opens, ends)]


def item_end(lines: Sequence[str], start: int, end: int) -> int:
    """Where the list item opened at `start` stops: after its last indented line, blank lines in between included. As in
    Markdown, a line at the margin directly under it belongs to it too."""
    stop = start + 1
    for index in range(start + 1, end):
        if not lines[index].strip():
            continue
        if not lines[index][:1].isspace() and (index > stop or _OPENS_RE.match(lines[index])):
            break
        stop = index + 1
    return stop


def read_spec(text: str) -> tuple[list[Requirement], list[Problem]]:
    """Every story and requirement in order, and everything that keeps one from being read."""
    lines = text.splitlines()
    in_code = mask_fences(lines)
    found: dict[str, Requirement] = {}
    problems: list[Problem] = []
    index = 0
    while index < len(lines):
        header = None if in_code[index] else HEADER_RE.match(lines[index])
        story = header and _STORY_RE.match(header.group(2))
        bullet = None if in_code[index] or header else _NUMBERED_RE.match(lines[index])
        if story:
            end = section_end(lines, in_code, index, len(header.group(1)))
            read = _story(lines, in_code, index, end, story, problems)
        elif bullet and bullet.group(1).startswith("FR"):
            end = item_end(lines, index, len(lines))
            read = _functional(lines, in_code, index, end, bullet, problems)
        else:
            index += 1
            continue
        if read and read.key in found:
            problems.append(Problem(
                read.key, index + 1,
                f"requirement key is declared twice (first at line {found[read.key].line}); "
                "a key must identify exactly one requirement",
                "Give the second one the next free number."))
        elif read:
            found[read.key] = read
        index = end
    return list(found.values()), problems


@dataclass(frozen=True)
class Promise:
    """A scenario or a numbered requirement, found by its form alone, so that a draft the reader refuses can be compared."""

    key: str  # US1-S2, FR-004, SC-001
    text: str  # without its number, on one line
    line: int
    end: int


def story_sections(text: str) -> list[Promise]:
    """Each section headed like a user story, in any of the three documents."""
    lines = text.splitlines()
    found = sections(text, lambda level, title: bool((like := _LIKE_STORY_RE.match(f"{'#' * level} {title}")) and like["number"]))
    return [Promise(f"US{_LIKE_STORY_RE.match(lines[start])['number']}", "", start + 1, end) for start, end in found]


def _without_comments(text: str) -> list[str]:
    """The lines, without what `<!-- -->` hides from a reader. In a fence the opening mark is only text, and so is one in the middle of a
    line that is never closed."""
    lines = text.splitlines()
    text = "\n".join(line.replace("<!--", "") if fenced else line for line, fenced in zip(lines, mask_fences(lines)))
    closed, mark, rest = text.rpartition("-->")
    found = ((r"(?s)<!--.*?-->", closed + mark), (r"(?ms)^[ \t]*<!--.*", rest))
    return "".join(re.sub(comment, lambda m: "\n" * m[0].count("\n"), part) for comment, part in found).splitlines()


def promises(text: str) -> list[Promise]:
    lines = _without_comments(body(text))
    in_code = mask_fences(lines)
    found: list[tuple[str, int, int, str]] = []
    starts, counts = _scenario_starts(lines, in_code), Counter()
    for (first, story), (limit, _) in zip(starts, [*starts[1:], (len(lines), "")]):
        counts[story] += 1
        found.append((f"US{story}-S{counts[story]}", first, item_end(lines, first, limit), _MARK_RE.sub("", lines[first])))
    found += [(key, index, item_end(lines, index, len(lines)), opening) for index, key, opening, _ in _numbered(lines, in_code)]
    known = {key for _, key, _, good in _numbered(lines, in_code) if good}
    read = [Promise(key, " ".join(" ".join([opening, *lines[first + 1:stop]]).replace("*", "").split()).strip("|:_ "), first + 1, stop)
            for key, first, stop, opening in found]
    # `- FR-001: see US1` in a list beside the real one is refused, but asks for nothing that has to be kept.
    return [p for p in read if p.key not in known or _NUMBERED_RE.match(lines[p.line - 1]) or re.search(r"\b(?:MUST|SHALL)\b", p.text)]


def _like_story(lines: Sequence[str], n: int) -> re.Match[str] | None:
    underlined = n + 1 < len(lines) and _UNDERLINE_RE.match(lines[n + 1])
    return _LIKE_STORY_RE.match(f"## {lines[n]}" if underlined else lines[n])


def _opens(lines: Sequence[str], n: int) -> bool:
    """Whether line `n`, from 0, starts something: a paragraph, a list item, a row."""
    return n == 0 or not lines[n - 1].strip() or HEADER_RE.match(lines[n - 1]) is not None or _OPENS_RE.match(lines[n].lstrip()) is not None


def _scenario_starts(lines: Sequence[str], in_code: Sequence[bool]) -> list[tuple[int, str]]:
    """(line from 0, number of its story) of each scenario: an item of a list in the right form, and what else has a bold Given. Inside
    such an item that is a part of it, except for a second Given with a number of its own."""
    starts: dict[int, str] = {}
    items: dict[int, int] = {}
    story, level, opened, last, stop = None, 0, 0, 0, 0
    for n, line in enumerate(lines):
        opened = n if _opens(lines, n) else opened
        if in_code[n]:
            continue
        header = HEADER_RE.match(line)
        if like := _like_story(lines, n):
            story, level = like["number"], len(header.group(1)) if header else 2
        elif header and len(header.group(1)) <= level and "scenario" not in line.lower():
            story = None
        elif story is not None and _SCENARIOS_MARKER_RE.match(line):
            items = dict(_items(lines, in_code, n + 1, len(lines)))
        elif n in items:
            starts[n], last, stop = story, n, items[n]
        elif story is not None and _GIVEN_RE.search(line):
            step = _STEP_LINE_RE.match(line)
            if n >= stop or step and step["number"] and _GIVEN_RE.search("\n".join(lines[last:n])):
                starts[opened], last = story, opened
    return sorted(starts.items())


def _numbered(lines: Sequence[str], in_code: Sequence[bool]) -> list[tuple[int, str, str, bool]]:
    """(line from 0, number, first words, whether its form is right) of each FR-, NFR- and SC- item. A line in another form that goes on
    with the text above it, or whose label says more, only speaks of an item if there is one in the right form with that number."""
    found = [(n, *m.groups(), True) for n, line in enumerate(lines) if not in_code[n] and (m := _NUMBERED_RE.match(line))]
    good, known = {n for n, *_ in found}, {key for _, key, *_ in found}
    for n, line in enumerate(lines):
        if not in_code[n] and n not in good and (m := _LIKE_NUMBERED_RE.match(line)):
            key, opens = f"{m['kind'].upper()}-{m['number']}", _opens(lines, n) or line.lstrip().startswith(("**", "__"))
            if opens and m["aside"] is None or key not in known and (opens or not line[0].isspace()):
                found.append((n, key, m["rest"] + m["more"], False))
    return sorted(found)


def unread(text: str) -> Iterator[Problem]:
    """What looks like a story, a requirement or a criterion and isn't read as one: nobody would build it, or miss it."""
    lines = body(text).splitlines()
    in_code = mask_fences(lines)
    read = {item.line: item.key for part in read_spec(text) for item in part}
    known = set(read.values())
    for n, line in enumerate(lines):
        header = HEADER_RE.match(line)
        like = None if in_code[n] or header and _STORY_RE.match(header.group(2)) else _like_story(lines, n)
        if like and (like["opens"] or f"US{like['number']}" not in known):
            yield Problem(f"US{like['number']}", n + 1, "this heading looks like a user story and can't be read as one, so the story would "
                          "be left out", f"Write it like this: {STORY_FORM}. If it is none, leave out the number.")
    for n, key, _, good in _numbered(lines, in_code):
        if good and key.startswith("SC"):
            if key in known:
                yield Problem(key, n + 1, "is declared twice; a number must identify exactly one criterion", "Give the second one the next free number.")
            known.add(key)
        elif n + 1 not in read:
            yield Problem(key, n + 1, "looks like a requirement or a criterion and can't be read as one, so it would be left out",
                          f"Write it like this, below a heading that isn't part of a story: {NUMBERED_FORM} If the line only speaks of "
                          "one, don't begin it with the number.")


def _story(lines, in_code, start, end, header, problems) -> Requirement | None:
    key = f"US{header.group(1)}"
    marker = _scenarios_marker(lines, in_code, start, end)
    items = [] if marker is None else _items(lines, in_code, marker + 1, end)
    if not items:
        problems.append(Problem(
            key, (start if marker is None else marker) + 1,
            "user story declares no acceptance scenarios; a story with nothing to accept can't be checked" if marker is None
            else "user story lists no acceptance scenarios under its **Acceptance Scenarios** heading",
            "Add a line **Acceptance Scenarios**: and under it, at the left margin, `1. **Given** ..., **When** ..., **Then** ...`."))
        return None
    before = len(problems)
    scenarios = [_scenario(f"{key}-S{n}", first, lines[first:stop], in_code[first:stop], problems)
                 for n, (first, stop) in enumerate(items, 1)]
    if len(problems) > before:
        return None
    return Requirement(key, header.group(2), "\n".join(lines[start:end]).strip(), start + 1, scenarios)


def _scenarios_marker(lines, in_code, start, end) -> int | None:
    return next((i for i in range(start + 1, end) if not in_code[i] and _SCENARIOS_MARKER_RE.match(lines[i])), None)


def _items(lines, in_code, start, end) -> list[tuple[int, int]]:
    items: list[tuple[int, int]] = []
    index = start
    while index < end and not in_code[index]:
        if not lines[index].strip():
            index += 1
            continue
        if not _ITEM_RE.match(lines[index]):
            break
        stop = item_end(lines, index, end)
        items.append((index, stop))
        index = stop
    return items


def _scenario(key, start, lines, in_code, problems) -> Scenario:
    first = _ITEM_RE.match(lines[0]).group(2).strip()
    parts = [(part, fenced) for part, fenced in zip([first, *(line.strip() for line in lines[1:])], in_code) if part]
    whole = " ".join(part for part, _ in parts)
    # A keyword quoted in a fence is no step: blanked at the same width, so the offsets still fit `whole`.
    readable = " ".join(" " * len(part) if fenced else part for part, fenced in parts)
    edges = [m.start() for m in _STEP_RE.finditer(readable)]
    if not edges:
        problems.append(Problem(key, start + 1, "acceptance scenario states no **Given**/**When**/**Then** steps, so there is "
                                "nothing for the judge to score", "Write it as **Given** ..., **When** ..., **Then** ..., in bold."))
    steps = [whole[a:b].strip() for a, b in zip(edges, [*edges[1:], len(whole)])]
    return Scenario(key, steps, "\n".join(lines), start + 1)


def _functional(lines, in_code, start, end, bullet, problems) -> Requirement | None:
    parts = [bullet.group(2), *lines[start + 1:end]]
    if not any(word in part for part, fenced in zip(parts, in_code[start:end]) if not fenced for word in ("MUST", "SHALL")):
        problems.append(Problem(bullet.group(1), start + 1, "functional requirement states no obligation (MUST or SHALL), so it "
                                "cannot be passed or failed", "Say what the system MUST do."))
        return None
    return Requirement(bullet.group(1), "", "\n".join(lines[start:end]).rstrip(), start + 1)


def hidden_scenarios(text: str) -> Iterator[Problem]:
    """For each story the first scenario that is read as a part of the one above it, and the first text below the list, which nobody
    reads: a scenario, a step of one, or an item that goes on with the list's numbers."""
    lines = text.splitlines()
    in_code = mask_fences(lines)
    starts = {n for n, _ in _scenario_starts(lines, in_code)}
    for start, end in sections(text, lambda _, title: _STORY_RE.match(title) is not None):
        key = f"US{_STORY_RE.match(HEADER_RE.match(lines[start])[2])[1]}"
        marker = _scenarios_marker(lines, in_code, start, end)
        items = [] if marker is None else _items(lines, in_code, marker + 1, end)
        if not items:
            continue
        last, stop = items[-1]
        if merged := starts.intersection(range(items[0][0], stop)) - {first for first, _ in items}:
            yield Problem(key, min(merged) + 1, "opens a scenario indented into the one above it, so the two reach the judge as one",
                          "Start it at the left margin")
        after = int(_ITEM_RE.match(lines[last])[1]) + 1
        below = [n for n in range(stop, end) if n in starts or not in_code[n] and (item := _ITEM_RE.match(lines[n])) and int(item[1]) == after]
        steps = [n for n in range(stop, end) if not in_code[n] and _STEP_LINE_RE.match(lines[n])]
        if below or steps:
            count = f": the story writes {len(items) + len(below)} scenarios and only {len(items)} would reach the judge" if below else ""
            yield Problem(key, min(below + steps) + 1, f"is written after the scenario list has ended, so the judge is never shown it{count}",
                          "A scenario opens with its number and a full stop at the left margin, and everything else in it is indented "
                          "under that; anything else at the margin ends the list")
