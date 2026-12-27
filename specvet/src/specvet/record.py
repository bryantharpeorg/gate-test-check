"""The `refinement_record` rule: the YAML in plan.md under `## Refinement Record` that says, story by story, which tests
prove it, what it writes, whom it shares a file with, and what is still open."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import PurePosixPath
from typing import Any

import yaml

from .contention import Writes
from .git import inside
from .graph import Graph
from .markdown import fenced_blocks, like_headings, mask_fences, open_fence, read_spec, section_end
from .report import LEVELS, Finding
from .spec import PLAN, SPEC, BadYaml, Spec, load_yaml, shown

RULE = "refinement_record"
HEADING = "## Refinement Record"
_MAX_BYTES, _MAX_STORIES = 96 * 1024, 256
_STORY_KEYS = ("tests", "preserved_behavior", "checks", "writes", "shared_writes", "open_questions")
_STORIES_LINE_RE = re.compile(r"^stories:[ \t]*(#.*)?$")


class NoRecord(LookupError):
    pass


class _StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys: list[Any] = []
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in keys:
                raise ValueError(f"duplicate YAML key {key!r}")
            keys.append(key)
        return super().construct_mapping(node, deep=deep)


def has_section(text: str) -> bool:
    """Also with a heading in another spelling, which the rule then refuses."""
    return bool(like_headings(text, HEADING[3:]))


def _span(text: str) -> tuple[int, int]:
    """The lines of the record's YAML: (first, after the last), from 0."""
    lines = text.splitlines()
    headings = like_headings(text, HEADING[3:])
    if len(headings) > 1:
        raise ValueError(f"plan contains more than one '{HEADING}' section")
    if not headings or lines[headings[0]].strip() != HEADING:
        raise NoRecord("plan has no refinement record")
    end = section_end(lines, mask_fences(lines), headings[0], 2)
    if headings[0] < open_fence(text) <= end:
        raise ValueError("refinement record fence is not closed")
    blocks = fenced_blocks(text, headings[0], end)
    if len(blocks) != 1:
        raise ValueError(f"plan contains {len(blocks)} fenced refinement record blocks; exactly one is required")
    first, block = blocks[0]
    if lines[first - 1].strip(" \t`~").lower() not in ("yaml", "yml"):
        raise ValueError("refinement record fence must be labelled yaml")
    return first, first + len(block)


def read_record(text: str) -> dict[str, Any]:
    """The record, or NoRecord, or ValueError saying what is wrong with it."""
    first, last = _span(text)
    block = "\n".join(text.splitlines()[first:last]).strip()
    if not block:
        raise ValueError("empty refinement record")
    if (size := len(block.encode("utf-8"))) > _MAX_BYTES:
        raise ValueError(f"refinement record is {size} bytes, over the {_MAX_BYTES} byte limit")
    try:
        for event in yaml.parse(block, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
                raise ValueError("YAML anchors and aliases are not supported")
            if getattr(event, "tag", None) is not None:
                raise ValueError(f"YAML tag {event.tag} is not supported")
    except (yaml.YAMLError, RecursionError) as error:
        raise ValueError(f"invalid YAML: {BadYaml(error)}") from error
    try:
        record = load_yaml(block, _StrictLoader)
    except BadYaml as error:
        raise ValueError(str(error) if str(error).startswith("duplicate") else f"invalid YAML: {error}") from error
    if not isinstance(record, dict):
        raise ValueError("refinement record must be a mapping")
    _only_string_keys(record)
    stories = record.get("stories", {})
    if isinstance(stories, (dict, list)) and len(stories) > _MAX_STORIES:
        raise ValueError(f"refinement record has more than {_MAX_STORIES} stories")
    return record


def _only_string_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"mapping key {key!r} must be a string")
            _only_string_keys(item)
    elif isinstance(value, list):
        for item in value:
            _only_string_keys(item)


def story_entry_problem(text: str, story: str) -> str | None:
    """Why a builder can't be shown this story's entry alone, or None if he can or if there is no record. The entry is cut
    out by lines, not written anew from the YAML, so the record has to be laid out for that."""
    try:
        first, last = _span(text)
    except NoRecord:
        return None
    except ValueError as error:
        return str(error)
    lines = text.splitlines()[first:last]
    try:
        record = load_yaml("\n".join(lines))
        if not isinstance(record, dict):
            return "the record is not a mapping"
        stories = record.get("stories")
        if not isinstance(stories, dict):
            return "the record's `stories` is not a mapping"
        if story not in stories:
            return f"it has no entry for {story}"
        kept = _without_the_others(lines, story)
        if isinstance(kept, str):
            return kept
        if load_yaml("\n".join(kept)) != {**record, "stories": {story: stories[story]}}:
            return (f"the record does not cut cleanly at {story}'s entry; write `stories` as a block mapping with one entry per story")
    except BadYaml as error:
        return f"invalid YAML: {error}"
    except RecursionError:
        return "a YAML alias in it refers to itself"
    return None


def _without_the_others(lines: list[str], story: str) -> list[str] | str:
    heads = [i for i, line in enumerate(lines) if line.startswith("stories:")]
    if len(heads) != 1 or not _STORIES_LINE_RE.match(lines[heads[0]]):
        return "`stories` must be a block mapping with one entry per story, written on a line of its own"
    end = next((i for i in range(heads[0] + 1, len(lines)) if lines[i].strip() and lines[i][0] not in " \t#"), len(lines))
    entries = _entries(lines, heads[0] + 1, end)
    if not entries:
        return "`stories` holds no entry written as a block mapping"
    kept = lines[: entries[0][1]]
    for (key, at), (_, stop) in zip(entries, [*entries[1:], ("", end)]):
        if key == story:
            kept += lines[at:stop]
    return kept + lines[end:]


def _entries(lines: list[str], start: int, end: int) -> list[tuple[str, int]]:
    """(story key, its line) of each entry: the lines indented as far as the first one."""
    rows = [(len(line) - len(line.lstrip(" ")), i, line.strip()) for i, line in enumerate(lines[start:end], start)]
    rows = [row for row in rows if row[2] and not row[2].startswith("#")]
    return [(line.split(":", 1)[0].strip(" '\""), i) for indent, i, line in rows if indent == rows[0][0]]


def writes(spec: Spec) -> dict[str, Writes]:
    """What each story's entry says it writes; empty where the record can't be read."""
    try:
        stories = read_record(spec.text.get(PLAN, "")).get("stories")
    except (NoRecord, ValueError):
        return {}
    found = {}
    for key, story in stories.items() if isinstance(stories, dict) else ():
        if isinstance(story, dict):
            paths, reason, shared = (story.get(name) for name in ("writes", "no_write_reason", "shared_writes"))
            found[key.upper()] = Writes(
                frozenset(path for path in paths if isinstance(path, str)) if isinstance(paths, list) else frozenset(),
                isinstance(reason, str) and bool(reason.strip()),
                frozenset((entry["path"], entry["other_story"].upper()) for entry in shared
                          if isinstance(entry, dict) and entry.get("other_spec") == spec.name
                          and isinstance(entry.get("path"), str) and isinstance(entry.get("other_story"), str))
                if isinstance(shared, list) else frozenset())
    return found


def check(spec: Spec, graph: Graph | None, reachable: Callable[[str], bool]) -> Iterator[Finding]:
    """`graph` is None if the Work Graph doesn't compile; what depends on it then waits for that repair."""
    text = spec.text[PLAN]
    try:
        record = read_record(text)
    except (NoRecord, ValueError) as error:
        yield spec.finding(RULE, "refusal", f"record syntax: {error}", f"Keep one section with exactly the heading `{HEADING}` and one ```yaml block.", PLAN,
                           next((n + 1 for n in reversed(like_headings(text, HEADING[3:]))), None))
        return
    first, last = _span(text)
    lines = text.splitlines()[:last]
    at = {key: i + 1 for key, i in _entries(lines, next((i for i in range(first, last) if lines[i].startswith("stories:")), last) + 1, last)}

    def say(where: str, message: str, fix: str = "Correct this in the Refinement Record.", level: str = "refusal") -> None:
        story = where.partition(".")[0]
        found.append(spec.finding(RULE, level, f"{where}: {message}", fix, PLAN, at.get(story, first), story if re.fullmatch(r"US\d+", story) else None))

    found: list[Finding] = []
    _has_keys(record, ("version", "reviewed_revision", "stories"), (), "record", say)
    if record.get("version") != 1 or isinstance(record.get("version"), bool):
        say("record.version", "unsupported version; version must be integer 1", "Write `version: 1`.")
    stories = record.get("stories")
    if not isinstance(stories, dict):
        say("record.stories", "must be a mapping")
        stories = {}
    if graph is not None:
        extra, missing = sorted(set(stories) - set(graph)), sorted(set(graph) - set(stories))
        if extra or missing:
            say("record.stories", "keys must be exactly the declared stories" + (f"; missing {', '.join(missing)}" if missing else "")
                + (f"; extra {', '.join(extra)}" if extra else ""), "Give every story of the spec one entry, and no other.")
    listed = {key: _story(spec, story, key, say) for key, story in stories.items()}
    revision = record.get("reviewed_revision")
    if not isinstance(revision, str) or not revision.strip():
        say("record.reviewed_revision", "reviewed_revision must be a nonempty string", "Write the commit the record was reviewed at, in quotes.")
    elif not reachable(revision):
        say("record.reviewed_revision", f"reviewed_revision {shown(revision)} is no commit that the base or this branch contains",
            "Review again against a commit on the base and write its hash.")
    for key, (tests, _) in listed.items():
        for index, entry in enumerate(tests):
            path = entry.get("path") if isinstance(entry, dict) and entry.get("status") == "existing" else None
            where = f"{key}.tests[{index}].path"
            if isinstance(path, str) and _good_path(path, where, say) and _stays_inside(spec, path, where, say) and not inside(spec.root, path):
                say(where, "existing reference must resolve to a regular file", "Correct the path, or give the test status 'new'.")
    if graph is not None:
        for key, story in stories.items():
            for index, entry in enumerate(_list(story, "shared_writes")):
                if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                    where = f"{key}.shared_writes[{index}]"
                    if entry["path"] not in listed[key][1]:
                        say(where, f"path is not declared in {key}.writes; a shared write cannot be unowned", "Add it to `writes`.")
                    _shared_write(spec, graph, key, entry, where, say)
    yield from sorted(found, key=lambda f: LEVELS.index(f.level))


Say = Callable[..., None]  # where, message, fix, level


def _list(story: Any, name: str) -> list[Any]:
    value = story.get(name) if isinstance(story, dict) else None
    return value if isinstance(value, list) else []


def _has_keys(value: Any, required: tuple[str, ...], optional: tuple[str, ...], where: str, say: Say) -> bool:
    if not isinstance(value, dict):
        say(where, "must be a mapping")
        return False
    if missing := sorted(set(required) - set(value)):
        say(where, f"missing keys {', '.join(missing)}", "Add them.")
    if unknown := sorted(set(value) - {*required, *optional}):
        say(where, f"unsupported keys {', '.join(unknown)}", "Remove them.")
    return not missing and not unknown


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_texts(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(map(_is_text, value))


def _good_path(path: Any, where: str, say: Say) -> bool:
    fix = "Write the path from the repository root."
    if not isinstance(path, str) or not path or "\0" in path or "\\" in path or PurePosixPath(path).is_absolute():
        say(where, "path must be a nonempty repository-relative string", fix)
        return False
    if ".." in PurePosixPath(path).parts or not PurePosixPath(path).parts:
        say(where, "path must be repository-relative and concrete", fix)
        return False
    return True


def _stays_inside(spec: Spec, path: str, where: str, say: Say) -> bool:
    try:
        if (spec.root / path).resolve().is_relative_to(spec.root.resolve()):
            return True
        why = "path resolves outside the repository"
    except (OSError, RuntimeError) as error:
        why = f"unsafe path: {error}"
    say(where, why, "Name a file inside the repository.")
    return False


def _story(spec: Spec, story: Any, where: str, say: Say) -> tuple[list[Any], list[str]]:
    """Checks one entry; its tests and the paths it writes, as far as they can be used."""
    if not _has_keys(story, _STORY_KEYS, ("no_test_change_reason", "no_write_reason"), where, say):
        return [], []
    if not isinstance(story["tests"], list):
        say(f"{where}.tests", "must be a list")
    for index, entry in enumerate(_list(story, "tests")):
        _test(entry, f"{where}.tests[{index}]", say)
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            _good_path(entry["path"], f"{where}.tests[{index}].path", say)
    _list_or_reason(story, "tests", bool(_list(story, "tests")), "no_test_change_reason", where, say)
    if not _is_texts(story["preserved_behavior"]):
        say(f"{where}.preserved_behavior", "must be a nonempty list of nonempty strings")

    checks = story["checks"]
    if _has_keys(checks, ("development", "release"), ("handoff", "independent"), f"{where}.checks", say):  # the last two are ignored
        for name in ("development", "release"):
            if not _is_texts(checks[name]):
                say(f"{where}.checks.{name}", "must be a nonempty list of nonempty strings")

    paths = _list(story, "writes")
    if not isinstance(story["writes"], list) or any(not isinstance(path, str) for path in paths):
        say(f"{where}.writes", "must be a list of repository-relative strings")
        paths = []
    for index, path in enumerate(paths):
        if _good_path(path, f"{where}.writes[{index}]", say):
            _stays_inside(spec, path, f"{where}.writes[{index}]", say)
    _list_or_reason(story, "writes", bool(story["writes"]), "no_write_reason", where, say)

    if not isinstance(story["shared_writes"], list):
        say(f"{where}.shared_writes", "must be a list")
    for index, entry in enumerate(_list(story, "shared_writes")):
        at = f"{where}.shared_writes[{index}]"
        if _has_keys(entry, ("path", "other_spec", "other_story", "disposition", "reason"), (), at, say):
            for name in ("other_spec", "other_story", "reason"):
                if not _is_text(entry[name]):
                    say(f"{at}.{name}", "must be a nonempty string")
            if _good_path(entry["path"], f"{at}.path", say):
                _stays_inside(spec, entry["path"], f"{at}.path", say)
            if entry["disposition"] not in ("merge_order", "integration_owner", "concurrent"):
                say(f"{at}.disposition", "must be 'merge_order', 'integration_owner', or 'concurrent'")
    if story["open_questions"] != [] and not _is_texts(story["open_questions"]):
        say(f"{where}.open_questions", "must be a list of nonempty strings")
    return _list(story, "tests"), paths


def _list_or_reason(story: dict[str, Any], name: str, filled: bool, reason_name: str, where: str, say: Say) -> None:
    reason = story.get(reason_name, "")
    if not isinstance(reason, str):
        say(f"{where}.{reason_name}", "must be a string")
        reason = ""
    if not filled and not reason.strip():
        say(f"{where}.{name}", f"empty list requires a nonempty {reason_name}", f"List them, or say in `{reason_name}` why there are none.")
    if filled and reason.strip():
        say(f"{where}.{reason_name}", f"must be empty when {name} are declared", "Remove the reason, or the list.")


def _test(entry: Any, where: str, say: Say) -> None:
    if not _has_keys(entry, ("path", "status", "disposition", "assertion", "decision"), (), where, say):
        return
    for name in ("path", "assertion", "decision"):
        if not _is_text(entry[name]):
            say(f"{where}.{name}", "must be a nonempty string")
    status, disposition = entry["status"], entry["disposition"]
    if status not in ("existing", "new"):
        say(f"{where}.status", "must be 'existing' or 'new'")
    if disposition not in ("preserve", "replace", "add"):
        say(f"{where}.disposition", "must be 'preserve', 'replace', or 'add'")
    if status == "new" and disposition != "add":
        say(f"{where}.disposition", "a new test must pair with 'add'")
    if status == "existing" and disposition not in ("preserve", "replace"):
        say(f"{where}.disposition", "an existing test must pair with 'preserve' or 'replace'")


def _shared_write(spec: Spec, graph: Graph, key: str, entry: Mapping[str, Any], where: str, say: Say) -> None:
    disposition, other_spec, other_story = (entry.get(name) for name in ("disposition", "other_spec", "other_story"))
    if not isinstance(other_spec, str) or not isinstance(other_story, str):
        return
    if "/" in other_spec or other_spec in ("", ".", ".."):
        say(f"{where}.other_spec", "path must be repository-relative and concrete", "Write the name of the other spec's folder.")
        return
    if other_spec == spec.name:
        other = graph.get(other_story.upper())
        if not other:
            say(f"{where}.other_story", f"{other_story} is not declared in this spec", "Correct the story id.")
        elif disposition == "merge_order" and key not in other.depends_on_merged:
            say(where, "disposition merge_order has no corresponding merge edge", f"Add {key} to {other.key}'s `depends_on_merged` in the Work Graph.")
        elif disposition == "concurrent" and not (key in graph and other_story in graph[key].concurrent_with and key in other.concurrent_with):
            say(where, "disposition concurrent requires matching concurrent_with declarations and a record reason",
                f"Name {key} and {other.key} in each other's `concurrent_with` in the Work Graph.")
        elif disposition == "integration_owner" and sum(entry["path"] in files for files in spec.files.values()) != 1:
            say(where, "integration_owner requires exactly one story to declare the shared-file write", "Name the file in the tasks of one story only.")
        return
    beside = f"{spec.folder.rpartition('/')[0]}/{other_spec}"
    if not (spec.root / beside).is_dir():
        say(where, f"cross-spec shared writer {other_spec} unavailable; not checked", "", "note")
        return
    path = inside(spec.root, f"{beside}/{SPEC}")
    known, broken = read_spec(path.read_text(encoding="utf-8", errors="replace") if path else "")
    if broken or other_story not in [r.key for r in known if r.is_story]:
        say(f"{where}.other_story", f"{other_story} is not declared in {other_spec}", "Correct the story id.")
        return
    if disposition == "concurrent":
        say(where, "cross-spec concurrency is advisory only and must be resolved by final release ownership", "Agree who lands last.", "advisory")
        return
    waits = spec.front.get("depends_on_landed", []) if spec.front or not spec.text[SPEC].startswith("---") else None
    if not isinstance(waits, list) or not all(isinstance(name, str) for name in waits):
        say(where, f"cross-spec landing prerequisite {other_spec} unavailable; front matter not checked", "", "note")
    elif other_spec not in waits:
        say(where, f"{spec.name} does not declare {other_spec} in depends_on_landed", "Add it there.")
