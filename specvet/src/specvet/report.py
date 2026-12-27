"""The types every part shares, and the result file. The file, not the exit code, is the answer."""
from __future__ import annotations

import json
import os
import re
import textwrap
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = 1
LEVELS = ("refusal", "question", "advisory", "note")
EXIT = {"accepted": 0, "rejected": 1, "validator_error": 2, "needs_person": 3}
MAX_REASON, MAX_LISTED = 6000, 20
HOW = 'To answer, fill in `decisions` in the story file: "decisions": {"Q-...": "..."}.'
ANSWER = 'Answer in the story file: "decisions": {"%s": "..."}.'


class CheckerError(Exception):
    """The surroundings are broken: never the spec's fault, so never an agent's job."""


@dataclass(frozen=True)
class Settings:
    """specvet.toml, key for key."""

    specs: str = "specs"
    contention: str = "advise"
    todo_marker: str = "TODO:"
    require: tuple[str, ...] = ()
    gates: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Finding:
    rule: str
    level: str  # one of LEVELS
    message: str  # what is wrong
    fix: str = ""  # what to do about it
    path: str | None = None  # from the repository root
    line: int | None = None
    key: str | None = None  # US1, US1-S2, FR-004


@dataclass(frozen=True)
class Change:
    """A requirement with new words."""

    key: str  # the id it has now
    path: str
    was: tuple[str, ...]  # every earlier wording, oldest first
    now: str
    id: str = ""  # of the question whether it may promise less
    decision: str = ""  # what the owner said about it before, so that it may be meant
    allowed: bool = False  # the owner said yes to that question


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    path: str
    line: int
    key: str | None = None
    decision: str | None = None


def may_it(key: str, was: Sequence[tuple[str, str]], now: str | None) -> str:
    """The question about a loss. The owner sees every wording that a yes would let go, whole, and its number if that was another."""
    before = ", then ".join(f"{number} " * (number != key) + f'"{text}"' for number, text in was)
    return f'may {key} {"go" if now is None else "promise less"}? Before: {before}' + f' Now: "{now}"' * (now is not None)


def yes_or_no(said: str | None) -> str:
    """"yes", "no" or "". `Drop it`, `no longer needed`, `no-one reads it`, `No. 3 may go` and `yes we need it` are neither: nobody but the
    owner can say which."""
    found = re.match(r"\W*(yes|no)\s*(?:$|(?![/?]|-\w|\.\s*\d)[^\w\s])", said or "", re.IGNORECASE)
    return found[1].lower() if found else ""


def asks(rule: str, q: Question, decided: str) -> Finding:
    """A loss that may follow from an earlier answer. What to say comes first, because a long text is cut."""
    may, rest = q.text.split("? ", 1)
    said = f'You wrote: {q.decision.rstrip(".")}. It has to begin with "yes" or "no", with a comma if more follows' if q.decision else f"You decided before: {decided}"
    return Finding(rule, "question", f'{q.id}: {may}? Answer "yes", or "no," and what to do instead. {said}. {rest}',
                   ANSWER % q.id, q.path, q.line or None, q.key)


@dataclass
class Report:
    story: str = ""
    sha: str = ""
    base: str = ""
    dirty: bool = False
    specs: list[str] = field(default_factory=list)
    first_version: dict[str, str] = field(default_factory=dict)
    ran: list[str] = field(default_factory=list)
    not_applicable: dict[str, str] = field(default_factory=dict)
    could_not_run: dict[str, str] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    changed: list[Change] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    judge: dict[str, Any] | None = None
    stage: str = "check"

    def of(self, level: str) -> list[Finding]:
        return [f for f in self.findings if f.level == level]

    @property
    def result(self) -> str:
        if self.could_not_run:
            return "validator_error"
        if self.of("refusal"):
            return "rejected"
        return "needs_person" if self.of("question") else "accepted"

    @property
    def reason(self) -> str | None:
        """What `told` says, short enough for a commit status and an agent's brief."""
        text = self.told(200, MAX_LISTED)
        return text if not text or len(text) <= MAX_REASON else text[: MAX_REASON - 60] + "\n[cut; run `specvet check` for the rest]"

    def told(self, width: int, listed: int) -> str | None:
        """Text for whoever acts next: the agent for a rejection, else a person. Questions come first, because a person may be shown only
        the beginning, in `width` characters each. At most `listed` of each kind."""
        result = self.result
        if result == "accepted":
            return None
        if result == "validator_error":
            return "\n".join(f"{rule} could not run: {why}" for rule, why in self.could_not_run.items())
        asked, refused = self.of("question"), self.of("refusal")
        lines = [f"{len(asked)} question{'s' * (len(asked) > 1)} only the owner can answer:"] if asked else []
        lines += [f"- {textwrap.shorten(f.message, width, placeholder=' ...')}" for f in asked[:listed]]
        lines += [f"and {len(asked) - listed} more, see `questions` in the result"] if len(asked) > listed else []
        lines += [*(f.message for f in self.of("note") if not f.path), HOW] if asked else []  # an answer that fits no question
        lines += ["To repair:"] if asked and refused else []
        for n, f in enumerate(refused[:listed], 1):
            where = f"{f.path or ''}{f':{f.line}' if f.line else ''}{f' {f.key}' if f.key else ''}".strip()
            lines.append(f"{n}. {where} [{f.rule}]\n   {f.message}" + (f"\n   Fix: {f.fix}" if f.fix else ""))
        if len(refused) > listed:
            lines.append(f"and {len(refused) - listed} more")
        if refused:
            lines.append("Do not delete or soften a requirement to make this pass, except where the owner decided so.")
        return "\n".join(lines)

    def as_dict(self, tool: str) -> dict[str, Any]:
        good = self.result == "accepted"
        head = {"story": self.story, "sha": self.sha, "result": self.result, "stage": None if good else self.stage, "reason": self.reason}
        rest = asdict(self)
        for key in ("story", "sha", "stage"):
            rest.pop(key)
        return {**head, "schema": SCHEMA, "tool": tool, **rest}

    def write(self, out: str | Path, tool: str) -> None:
        """Written last and in one step, so a crash leaves no file and no file means broken."""
        out = Path(out)
        part = out.with_name(out.name + ".part")
        part.write_text(json.dumps(self.as_dict(tool), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(part, out)
