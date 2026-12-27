"""The rules `open_questions` and `kept_requirements`: what only a person can decide, and that nobody repairs a spec by
deleting what it asks for. Both compare with every earlier version of all the spec folders that the branch has touched."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import replace
from functools import cache
from typing import Any

from .follow import Fate, Folders, History, Marks, Sentence, Version, newest, obligations
from .markdown import mask_fences, promises, story_sections
from .report import ANSWER, Change, Finding, Question, asks, may_it, yes_or_no
from .spec import PLAN, SPEC, BadYaml, load_yaml

# In brackets up to the closing one, one pair inside allowed, or to the end of the paragraph. Without brackets only before a colon, because
# "this needs clarification" may be plain prose, and up to the first question mark or full stop; or, in capitals, as all that stands behind
# after one, as Spec Kit's plans have it: **Storage**: NEEDS CLARIFICATION (files or a database?)
_MARKER_RE = re.compile(
    r"\[[\W_]{0,9}NEEDS[\W_]+CLARIFICATION\b[\s*_:]*((?:(?!\n\s*\n)[^\[\]]|\[[^\[\]]*\])*)\]?"
    r"|\bNEEDS[\W_]+CLARIFICATION[*_\s]*:[\s*_:]*((?:(?!\n\s*(?:\n|[-*+#]|\d+[.)]\s))[^?.]|\.(?=\S))*[?.]?)"
    r"|(?<=:)[ \t*_]*(?-i:NEEDS CLARIFICATION)\b(?![*_\s]*:)((?:[^?.\n]|\.(?=\S))*(?:[?.]\)?)?)", re.IGNORECASE)
# What stands below the key: a list on the same line, or the rest of the line and what is indented under it.
_RECORD_RE = re.compile(
    r"^([ \t]*)[^#\n]*?\bopen_questions['\"]?[ \t]*:([ \t]*\[.*?\](?=[ \t]*(?:[,}#]|$))|.*(?:\n(?:[ \t]*\n)*\1(?:[ \t]+\S|-\s|\]).*)*)", re.MULTILINE)

def question_id(text: str, about: str = "") -> str:
    return "Q-" + hashlib.sha256(" ".join(f"{about} {text}".split()).encode()).hexdigest()[:6]


def _texts(value: Any) -> list[str]:
    """Every text in a piece of YAML, but not `none`, or a single word beside the question such as `owner: desk`. A key of several words is a
    part of it: `Is there a cap: yes or no?`"""
    if isinstance(value, dict):
        value = [f"{key}: {item}" if " " in str(key) else item for key, item in value.items() if " " in f"{key}{item}"]
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return [] if re.fullmatch(r"(?i)\W*(?:none|nothing|n/a)?\W*", str(value or "")) else [str(value)]


@cache
def _asked(name: str, text: str) -> list[tuple[str, int, str | None]]:
    """(question, line, what it is about) of each question in one document. A marker without words is a question without text."""
    lines, numbered = text.splitlines(), [*story_sections(text), *(promises(text) if name == SPEC else ())]
    found = []
    for match in _MARKER_RE.finditer(text):
        asked, line = " ".join((match[1] or match[2] or match[3] or "").split()), text.count("\n", 0, match.start()) + 1
        found.append((asked if re.search(r"\w", asked) else "", line, next((p.key for p in reversed(numbered) if p.line <= line <= p.end), None)))
    # The record's are read from its lines, so that a question also counts while the YAML is broken.
    code = "\n".join(line if fenced else "" for line, fenced in zip(lines, mask_fences(lines))) if name == PLAN else ""
    for match in _RECORD_RE.finditer(code):
        about, below = re.findall(r"\b(US\d+)['\"]?\s*:", code[: match.start(2)]), re.sub(r"^\n+", "", match[2])
        try:
            texts = _texts(load_yaml(below))
        except BadYaml:
            texts = [text for item in re.split(r"\n\s*-\s", "\n" + below) for text in _texts(item.strip(" \n[]\"'"))]
        found += [(" ".join(asked.split()), code.count("\n", 0, match.start(2)) + 1, about[-1] if about else None)
                  for asked in texts if not _MARKER_RE.search(asked)]
    return found


def _questions(folders: Folders, decisions: Mapping[str, str]) -> dict[tuple[str, str], Question]:
    """Every question in one version, by id and document, with the owner's decision if there is one."""
    found: dict[tuple[str, str], Question] = {}
    for folder, documents in folders.items():
        for name, text in documents.items():
            for asked, line, key in _asked(name, text):
                if asked:
                    qid, path = question_id(asked, key or name), f"{folder}/{name}"
                    found.setdefault((qid, path), Question(qid, asked, path, line, key, decisions.get(qid)))
    return found


def open_questions(versions: Sequence[Version], decisions: Mapping[str, str], checked: Set[str]) -> Iterator[Finding | Question]:
    """Every question that any version held in one of the `checked` folders, decided or not, wherever it stands now. The last version is the one
    that is checked."""
    folders = versions[-1].folders
    for folder, documents in folders.items():
        for name, text in documents.items() if folder in checked else ():
            for line in [line for asked, line, _ in _asked(name, text) if not asked]:
                yield Finding("open_questions", "refusal", "this marker doesn't say what the question is, so nobody can answer it",
                              "Write it like this: [NEEDS CLARIFICATION: how long may a book be kept?] If nothing is open, leave these words out.", f"{folder}/{name}", line)
    now, gone, homes = _questions(folders, decisions), {}, dict[str, set[str]]()
    for version in [*newest(versions), *(v for v in versions[:-1] if not v.theirs)]:  # one that the base itself has dropped since is settled
        before = {qid for held in (() if version.theirs else [p for p in version.parents or () if p.theirs] or version.parents or ()) for qid, _ in _questions(held.folders, decisions)}
        gone |= {qid: q for (qid, _), q in _questions(version.folders, decisions).items() if qid not in before}
        for qid, path in _questions(version.folders, decisions):
            homes.setdefault(qid, set()).add(path.rpartition("/")[0])
    for qid, _ in now:
        gone.pop(qid, None)
    for q in [*now.values(), *gone.values()]:
        folder, _, name = q.path.rpartition("/")
        if not checked & {folder, *homes.get(q.id, ())}:
            continue
        yield q
        about = (q.key or name) + f" in {folder}" * (len(folders) > 1)
        level, message, fix = "question", f"{q.id} about {about}: {q.text}", ANSWER % q.id
        if q.id in gone and q.decision:
            level, message, fix = "note", f"{q.id}: the owner decided: {q.decision.rstrip('.')}. No script can tell whether {about} says so. The question was: {q.text}", ""
        elif q.id in gone:
            message += " (It was removed without an answer.)"
        elif q.decision:
            level, message = "refusal", f"The owner decided: {q.decision.rstrip('.')}. The question was: {q.text}"
            fix = f"Make {q.key or f'{q.path}, line {q.line},'} say so, or drop it if that was the decision, and remove the marker."
        yield Finding("open_questions", level, message, fix, q.path, None if q.id in gone else q.line, q.key)


@cache
def _said(text: str) -> list[tuple[str, str, int]]:
    """(number, words, line) of every item in a spec.md that says something."""
    items = [(p.key, " ".join(_MARKER_RE.sub(" ", p.text).split()).replace(" ,", ",").replace(" .", "."), p.line) for p in promises(text)]
    return [item for item in items if re.search(r"\w", item[1])]


def _sentences(folders: Folders) -> dict[Sentence, tuple[str, int]]:
    """Each with its number and line. One that stands there twice counts once."""
    found: dict[Sentence, tuple[str, int]] = {}
    for folder, documents in folders.items():
        for key, text, line in _said(documents.get(SPEC, "")):
            found.setdefault(Sentence(folder, text, key.startswith("SC-")), (key, line))
    return found


def _loss(history: History, fate: Fate, marks: Marks, decisions: Mapping[str, str], checked: Set[str], line: int = 0) -> Question:
    """The question whether the earlier wordings may go. One half of its id is made of them and of how often they had come back, the other of what
    stands there now, so an answer is about this and no other. It is longer than that of an ordinary question, so no answer to one of those fits."""
    end, there = fate.end, marks[fate.end].stands
    if not there and end.folder not in checked:  # lost in another spec, after it had moved there
        end = next((old for s in reversed(fate.was) for old in history.made_from(s) if old.folder in checked), end)
    key, now = marks[end].key, end.text if there else None
    qid = question_id(" -> ".join(f"{s.text}{marks[s].returns or ''}" for s in fate.was)) + question_id(now or "gone", key)[2:]
    return Question(qid, may_it(key, [(marks[s].key, s.text) for s in fate.was], now), f"{end.folder}/{SPEC}", line, key, decisions.get(qid))


def kept_requirements(versions: Sequence[Version], decisions: Mapping[str, str], checked: Set[str]) -> Iterator[Finding | Change | Question]:
    """What became of every sentence that ever stood in one of the `checked` folders. The last version is the one that is checked."""
    history = History(versions, lambda v: {s: key for s, (key, _) in _sentences(v.folders).items()})
    answered: dict[str, Question] = {}  # every loss on the branch that the owner said something about, also after it was made good
    open_at: dict[Version, dict[str, Question]] = {}
    closed: dict[Version, set[str]] = {}  # questions that stood in an earlier version and don't any more
    for version in history.order:
        marks, now, parents = history.step(version), _questions(version.folders, decisions), history.parents[version]
        open_at[version] = {qid: q for (qid, _), q in now.items()}
        before, was_open = {qid for v in parents for qid in closed[v]}, {qid: q for v in parents for qid, q in open_at[v].items()}
        closed[version] = (before | was_open.keys()) - open_at[version].keys()
        if version.theirs or not decisions:
            continue
        answers = {(q.path, q.key): _about(q.text, q.decision) for q in now.values() if q.decision}
        for s, key in history.now[version].items():
            if said := answers.get((f"{s.folder}/{SPEC}", key)):
                marks[s] = replace(marks[s], decision=said)
        # An answer whose question goes may be the reason for a loss that is there then, wherever the question stood.
        reason = "; ".join(_about(q.text, q.decision) for qid, q in was_open.items() if qid in closed[version] - before and q.decision)
        for fate in history.fates(version):
            if not fate.was:
                continue
            if reason:
                marks[fate.end] = replace(marks[fate.end], reason=reason)
            loss = _loss(history, fate, marks, decisions, checked)
            if not loss.decision:
                continue
            answered[loss.id], said = loss, yes_or_no(loss.decision)
            for s in fate.was:
                less = max(marks[s].less, obligations(s.text) - obligations(fate.end.text) if marks[fate.end].stands else 0)
                marks[s] = replace(marks[s], event=history.number(version), free=loss.id, less=less) if said == "yes" else replace(
                    marks[s], decision=_about(loss.text.partition(" Before: ")[0], loss.decision), kept=said == "no")
    yield from answered.values()
    last, folders = versions[-1], versions[-1].folders
    lines = {s: line for s, (_, line) in _sentences(folders).items()}
    stale = {half: said for qid, said in decisions.items() if qid[8:] and qid not in answered for half in (qid[2:8], qid[8:])}
    for fate in history.fates(last):
        if SPEC not in folders.get(fate.end.folder, {SPEC}):  # what can't be read is refused already
            continue
        if checked & {old.folder for s in (fate.end, *fate.was, *fate.let_go) for old in history.made_from(s)}:
            yield from _told(history, fate, history.marks[last], lines, decisions, stale, checked)


def _about(asked: str, said: str | None) -> str:
    return f'{(said or "").strip().rstrip(".")} (about "{asked}")'


def _told(history: History, fate: Fate, marks: Marks, lines: Mapping[Sentence, int], decisions: Mapping[str, str], stale: Mapping[str, str],
          checked: Set[str]) -> Iterator[Finding | Change | Question]:
    end, was, let_go, fewer = fate
    there, key, texts, line = marks[end].stands, marks[end].key, [s.text for s in was], lines.get(end)
    path = f"{end.folder}/{SPEC}"
    if not there and end.folder not in checked:  # lost in another spec
        path = f"{next(s.folder for one in (*was, *let_go) for s in history.made_from(one) if s.folder in checked)}/{SPEC}"
    numbers = {(s.folder, key) for s in lines for key in [marks[s].key]}
    if not was:
        yes = marks[let_go[-1]].free
        if there:
            yield Change(key, path, tuple(s.text for s in let_go), end.text, yes, marks[end].reason or marks[end].decision, True)
        else:
            which = f'The old {key} ("{end.text}")' if (end.folder, key) in numbers else key
            yield Finding("kept_requirements", "note", f"{which} is gone, as the owner allowed: {decisions[yes]}", path=path, key=key)
        return
    loss = _loss(history, fate, marks, decisions, checked, line or 0)
    path, key = loss.path, loss.key
    said, answer = yes_or_no(loss.decision), loss.decision and f" The owner decided: {loss.decision.rstrip('.')}."
    # The base has reworded what the owner let go: ask again, but quote the yes.
    base_only = [f"{decisions[marks[old].free]} (about the same, but the base has changed it since)" for s in was if history.is_from_base(s)
                 for old in history.made_from(s) if old != s and old in marks and marks[old].free in decisions]
    before = [marks[end].reason, *(marks[s].decision for s in (*was, end))]
    if half := next((half for half in (loss.id[2:8], loss.id[8:]) if half in stale), None):
        same = there or half != loss.id[8:]  # where nothing stands, only the number may be the same
        base_only.append(f"{stale[half]} (about {'the same, but the words have changed since' if same else f'{key} in other words'})")
    decided = "; ".join(dict.fromkeys(filter(None, [before[0]] if before[0] else [*before, *base_only])))
    if there and not fewer and not loss.decision:
        yield Change(key, path, tuple(texts), end.text, loss.id, decided)
        if kept := [s.text for s in was if marks[s].kept]:
            yield Finding("kept_requirements", "note", f"{key} has other words than those the owner didn't want to lose. No script can tell whether it still says so. The owner decided: {decided}. "
                          f'Before: "{kept[-1]}" Now: "{end.text}"', "", path, line, key)
    elif decided and said != "no" or said == "" and loss.decision:  # it may be what was decided, and only the owner knows
        if not loss.decision:
            yield loss
        yield asks("kept_requirements", loss, decided)
    else:
        most = max(reversed(fewer or was), key=lambda s: obligations(s.text))
        what = "is gone. It was" if not there else "has fewer MUST or SHALL than" if fewer else "promises less than"
        taken = not there and (end.folder, key) in numbers
        name = marks[most].key if not there and path.startswith(f"{most.folder}/") else key
        asked = f"may {key} promise less" if there else f"should {name} go"
        fix = f"{key} says something else now, so put this back under a free number" if taken else "Put it back"
        fix += f"{', changed only as the owner said' if answer else ''}. If you think it must go, keep it and add behind it [NEEDS CLARIFICATION: {asked}? why]. "
        fix += f"Only the owner can let it go (a yes to {loss.id})."
        if others := [f'"{s.text}"' for s in was if s != most]:
            fix += f" That yes would also let go: {', '.join(others)}"
        if there:
            fix += f' It would let this stand: "{end.text}" If you split it, keep the whole sentence under {key}.'
        elif not taken:
            fix += " If it only has another number now, write it there in its old words first."
        yield Finding("kept_requirements", "refusal", f'{name} {what} in {history.first[most][:8]}: "{most.text}"{answer or ""}', fix, path, line, key)
