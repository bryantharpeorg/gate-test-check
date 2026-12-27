"""The `frontmatter` rule: the YAML between the `---` lines at the top of spec.md."""
from __future__ import annotations

import re
from collections.abc import Iterator

from .git import inside
from .graph import find_path
from .markdown import prose
from .report import Finding
from .spec import SPEC, STATES, BadYaml, Spec, front_matter, load_yaml, quoted, shown, split_front_matter

RULE = "frontmatter"
KEYS = ("state", "depends_on_landed")
_IGNORED = ("fixes", "slice_contention")  # accepted so that existing specs stay valid
_KEY_RE = re.compile(rf"^(?:{'|'.join(KEYS)})\s*:", re.MULTILINE)
_STATUS_LINE_RE = re.compile(rf"^\*\*Status\*\*:\s*\**({'|'.join(STATES)})\b", re.IGNORECASE)


def _opening(text: str) -> str | None:
    """The text from the first fence on, if nothing but blanks or a byte-order mark comes before it."""
    opened = text.lstrip("\ufeff \t\r\n")
    return opened if opened.partition("\n")[0].strip() == "---" else None


def applies(spec: Spec) -> bool:
    return _opening(spec.text.get(SPEC, "")) is not None


def check(spec: Spec) -> Iterator[Finding]:
    text = spec.text[SPEC]
    block, _ = split_front_matter(text)
    if block is None:
        yield from _fence(spec, text)
        return
    line, message, fix = _shape(block)
    if message:
        yield spec.finding(RULE, "refusal", message, fix, line=line)
    else:
        yield from _dependencies(spec)
    if spec.front.get("state") in STATES:
        yield from _status_line(spec)


def _line(block: str, key: str) -> int:
    """Where `key` stands in the file: the block starts on line 2."""
    return next((n for n, line in enumerate(block.splitlines(), 2) if re.match(rf"['\"]?{re.escape(key)}\b", line)), 1)


def _shape(block: str) -> tuple[int, str, str]:
    """(line, what is wrong, how to repair it) of the first fault, or an empty message."""
    try:
        loaded = load_yaml(block)
    except BadYaml as error:
        return error.line + 2, f"front matter is not valid YAML: {error}", "Repair the YAML."
    front = {} if loaded is None else loaded
    if not isinstance(front, dict):
        return 1, f"front matter must be a mapping of {', '.join(KEYS)}, got {type(front).__name__}", "Write `key: value` lines."
    if unknown := [str(key) for key in front if key not in KEYS + _IGNORED]:
        return (_line(block, unknown[0]), f"front matter carries unknown key(s) {quoted(unknown)}; the grammar is {quoted(KEYS)}",
                "Remove them.")
    state, states = front.get("state"), quoted(sorted(STATES))
    if state is None:
        return 1, f"front matter omits 'state'; it is one of {states}", "Add it, or remove the whole block, which means 'draft'."
    if state not in STATES:
        return _line(block, "state"), f"'state' must be one of {states}, got {shown(state)}", "Use 'ready' if it may be built, else 'draft'."
    waits = front.get("depends_on_landed") or []
    if not isinstance(waits, list) or not all(isinstance(item, str) for item in waits):
        return _line(block, "depends_on_landed"), f"'depends_on_landed' must be a list of spec folders, got {shown(waits)}", "Write it as a YAML list."
    return 0, "", ""


def _dependencies(spec: Spec) -> Iterator[Finding]:
    """Only this spec's own faults: a bad spec beside it is that spec's business, and must not hide them."""
    if not spec.front.get("depends_on_landed"):
        return
    parent = spec.folder.rpartition("/")[0]
    waits: dict[str, list[str]] = {}
    for folder in (spec.root / parent).iterdir():
        path = inside(spec.root, f"{parent}/{folder.name}/{SPEC}")
        if path:
            listed = front_matter(path.read_text(encoding="utf-8", errors="replace")).get("depends_on_landed")
            waits[folder.name] = [name for name in listed if isinstance(name, str)] if isinstance(listed, list) else []
    own = waits[spec.name]
    line = _line(split_front_matter(spec.text[SPEC])[0] or "", "depends_on_landed")
    if unknown := [name for name in own if name not in waits]:
        yield spec.finding(RULE, "refusal", f"depends on {quoted(unknown)}, which no spec folder here names — an edge to nothing can "
                           "never be satisfied", "Correct the name, or remove it from `depends_on_landed`.", line=line)
        return
    back = next((path for name in own if (path := find_path(waits, name, spec.name))), None)
    if back:
        yield spec.finding(RULE, "refusal", f"these specs wait on each other and none can ever start: {' -> '.join([spec.name, *back])}",
                           "Remove one of these from `depends_on_landed`.", line=line)


def _status_line(spec: Spec) -> Iterator[Finding]:
    state = spec.front["state"]
    for number, line in enumerate(prose(dict(spec.body())[SPEC]), 1):
        if claimed := _STATUS_LINE_RE.match(line):
            if claimed.group(1).lower() != state:
                yield spec.finding(RULE, "advisory", f"the body says `{claimed.group(0)}` but the front matter says `state: {state}`, "
                                   "and only the front matter counts", "Delete the body line or make it agree.", line=number)
            return


def _fence(spec: Spec, text: str) -> Iterator[Finding]:
    opened = _opening(text) or ""
    before = text[: len(text) - len(opened)]
    if not before.strip(" \t"):
        problem, fix = "opens a front matter fence that never closes", "Add the closing `---`."
    elif _KEY_RE.search(split_front_matter(opened)[0] or re.split(r"\n\s*\n", opened, maxsplit=1)[0]):
        problem, fix = ("opens a front matter fence that is not at the very start of line 1",
                        "Delete the blank lines or the byte-order mark before it.")
    else:
        return
    yield spec.finding(RULE, "refusal", f"{problem}, so this spec counts as `draft` and every key in it is ignored, `state` and "
                       "`depends_on_landed` among them", fix, line=before.count("\n") + 1)
