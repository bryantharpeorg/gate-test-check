"""The `evidence` rule: whether whoever judges the code could ever see that a Then clause holds. That judge is shown a diff
and the results of the project's gates, and nothing else."""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence

from .markdown import Scenario
from .report import Finding
from .spec import Spec

RULE = "evidence"

# What only a running system shows: phrase as it is quoted back -> how to find it.
_RUNTIME = {phrase: re.compile(pattern, re.IGNORECASE) for phrase, pattern in {
    "in the browser": r"in the browser",
    "on screen": r"on(?: the)? screen",
    "on the page": r"on the (?:page|site)",
    "in the UI": r"in the (?:UI|user interface)",
    "the user sees": r"(?:the|a) (?:user|visitor|reader) (?:sees|can see|will see)",
    "looks correct": r"looks? (?:correct|right|fine|good)",
    "renders correctly": r"(?:renders?|displays?|appears?|behaves?|works?) (?:correctly|properly|as expected)",
    "visually": r"visually",
    "in production": r"in production",
    "when deployed": r"(?:once|when|after) (?:it is |they are )?deployed|after deployment",
    "at runtime": r"at runtime|in the running system|on the live \w+",
    "in CI": r"in CI\b",
    "manually verified": r"manual(?:ly)? (?:verif|check|confirm|observ|inspect|test)\w*|manual (?:verification|inspection|check)",
    "by hand": r"by (?:hand|eye|inspection)",
    "a measured duration": r"within \d+\s*(?:ms|milliseconds?|seconds?|minutes?)\b|in under \d+|faster than|no slower than|takes less than",
}.items()}

# An aim or an estimate, not a bound. The part before `~` keeps a git revision (`HEAD~1`) out.
_APPROXIMATE_RE = re.compile(r"(?:(?<![\w^~)/])~\s?|\b(?:about|around|roughly|approximately|towards?)\s+)\d[\w.]*", re.IGNORECASE)

# What a diff can carry. The word `gate` is left out on purpose: only a gate the settings name counts.
_IN_THE_DIFF_RE = re.compile(
    r"proven by|committed test|\btests?\b|\bthe diff\b|paste[ds]?|artefacts?|artifacts?|fixture|assert(?:s|ed|ing|ion|ions)?\b"
    r"|\bcommitted\b", re.IGNORECASE)

_TOOLS = ("bun cargo dotnet eslint go gradle make mvn mypy npm npx pnpm pytest python python3 ruff tox tsc uv yarn").split()
_ONE_JOB = frozenset({"eslint", "mypy", "pytest", "tox", "tsc"})  # whatever their arguments
_RUNNER_RE = re.compile(r"^(?:(?:uv(?: tool)? run|npx|python|(?:npm|pnpm|yarn|bun) exec) )+")
_SCRIPT_RUN_RE = re.compile(r"^(npm|pnpm|yarn|bun) run(?:-script)? ")
_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# `NAME=value` settings, a tool, then at least one argument: a tool named alone is a noun.
_COMMAND_RE = re.compile(rf"""(?:[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|(?:[^\s"']\S*)?)\s+)*(?P<command>(?:{'|'.join(_TOOLS)})\s+\S.*)""")

# How a clause says a command has to turn out, read with each quoted command replaced by the mark.
_MARK = "\0"
_OUTCOME_RE = re.compile(
    r"\b(?:pass(?:es|ed|ing)?|succeed(?:s|ed)?|fail(?:s|ed)?|exit(?:s|ed)?|complet(?:es|ed)|finish(?:es|ed)|builds|compiles|works"
    r"|cleanly|green|silent)\b"
    r"|\b(?:docs|must|shall|should|still|will) (?:build|compile|complete|finish|work)\b"
    r"|\b(?:is|are|be|stays?|remains?|runs?|comes? back) clean\b"
    r"|\b(?:no|without|zero|0)(?: an?| any)?(?: \w+)? (?:warning|error|failure|finding|issue|problem|violation|complaint)s?\b"
    rf"|{_MARK} (?:(?:must|shall|should|still|now) )?(?:prints?|reports?|finds?|lists?|shows?|outputs?|returns?)\b", re.IGNORECASE)

_PROVABLE = 'restate the clause as something the diff carries — e.g. "… — proven by a committed test"'


def check(spec: Spec, gates: Mapping[str, str] | None) -> Iterator[Finding]:
    """With `gates` None nothing is known about the project's checks, and only approximate figures are looked for."""
    for story in spec.stories:
        for scenario in story.scenarios:
            for step in scenario.steps:
                clause = " ".join(step.removeprefix("**Then**").split())
                if step.startswith("**Then**") and clause:
                    for level, message, fix in _clause(scenario, clause, gates):
                        yield spec.finding(RULE, level, f'"{clause}" {message}', fix, line=scenario.line, key=scenario.id)


def _clause(scenario: Scenario, clause: str, gates: Mapping[str, str] | None) -> Iterator[tuple[str, str, str]]:
    if figures := [match.group(0).rstrip(".") for match in _APPROXIMATE_RE.finditer(clause)]:
        yield ("advisory", f"gives an approximate figure ({_listed(figures)}). A judge can read an aim as a limit and fail work that met "
               "the intent", 'If the figure decides the scenario, write a bound ("at most 3 minutes", "no test at 15 s or more"); if it '
               "is an aim, move it to the Success Criteria prose.")
    if gates is None:
        return
    declared = ", ".join(sorted(gates))
    unrun = _unrun(clause, gates.values())
    if unrun and _states_an_outcome(clause) and not _IN_THE_DIFF_RE.search(_without_commands(scenario.text)):
        for command in unrun:
            yield ("advisory", f"rests on `{command}`, and no gate in the settings ({declared or 'none'}) names that command. The judge "
                   "is shown the diff and those gates' results, so unless one of them runs it indirectly, nothing will show it this "
                   "one's outcome", f"Add the command to a gate in the settings, or {_PROVABLE}")
    shown_live = [phrase for phrase, pattern in _RUNTIME.items() if pattern.search(clause)]
    if not shown_live or any(re.search(rf"\b{re.escape(gate)}\b", clause, re.IGNORECASE) for gate in gates):
        return
    message = f"asserts an outcome only a running system shows ({_listed(shown_live)})"
    if _IN_THE_DIFF_RE.search(scenario.text):
        measured = f"no gate in the settings ({declared}) measures it" if gates else "the settings name no gate that could measure it"
        yield ("advisory", f"{message}, and {measured}. Its scenario names evidence the diff will carry, but the judge will score it on "
               "that evidence and on nothing else", "The committed test has to assert what the clause claims.")
    elif gates:
        yield ("refusal", f"{message}; the judge is shown the diff and the results of the gates in the settings ({declared}), and the "
               "clause names neither — no such gate, and nothing the diff itself carries",
               f"Name a gate ({declared}) whose result will reach the judge with the diff, or {_PROVABLE}")
    else:
        yield ("refusal", f"{message}; the settings name no gates, so no gate result will reach the judge with the diff, and the clause "
               "names nothing the diff itself carries",
               f"Add to the settings a gate that measures this and name that gate in the clause, or {_PROVABLE}")


def _listed(phrases: Sequence[str]) -> str:
    return ", ".join(f'"{phrase}"' for phrase in phrases)


def _plain_words(command: str) -> list[str]:
    words = []
    for word in re.split(r"[\s\"'()]+", command):
        if word and not re.match(r"[-+\d]|\w+=", word):
            tool = re.sub(r"^python[\d.]+$", "python", word.rpartition("/")[2])
            words.append(tool if tool in _TOOLS else word)
    return words


def _job(command: str) -> tuple[str, ...]:
    """The words a gate has to run, in order, to answer for `command`: `pytest` for `uv run python -m pytest tests/x.py`."""
    words = _SCRIPT_RUN_RE.sub(r"\1 ", _RUNNER_RE.sub("", " ".join(_plain_words(command)))).split()
    for word in words:
        if word in _ONE_JOB:
            return (word,)
    return tuple(words[:2] if words and words[0] in _TOOLS else words[:1])


def _commands(text: str) -> dict[str, tuple[str, ...]]:
    """Each build or test command that `text` quotes -> the job a gate must run."""
    quoted = [span.group(2).strip() for span in _CODE_SPAN_RE.finditer(" ".join(text.split()))]
    return {q: _job(match["command"]) for q in quoted if (match := _COMMAND_RE.fullmatch(q))}


def _states_an_outcome(clause: str) -> bool:
    marked = _CODE_SPAN_RE.sub(lambda span: _MARK if _commands(span.group(0)) else "", " ".join(clause.split()))
    return _OUTCOME_RE.search(marked) is not None


def _without_commands(text: str) -> str:
    """The `test` in `cargo test --doc` names what has to be shown; it doesn't show it."""
    return _CODE_SPAN_RE.sub(lambda span: " " if _commands(span.group(0)) else span.group(0), " ".join(text.split()))


def _unrun(clause: str, gates: Iterable[str]) -> list[str]:
    declared = [_plain_words(part) for command in gates for part in re.split(r"&&|[|;\n]", command)]

    def runs(words: list[str], job: tuple[str, ...]) -> bool:
        rest = iter(words)
        return all(word in rest for word in job)

    return [quoted for quoted, job in _commands(clause).items() if not any(runs(words, job) for words in declared)]
