"""What became of every sentence that a spec ever had: each scenario, requirement and criterion, through git's own history.

A sentence is known by its words and its folder, not by its number. It stands, or it has become other sentences, or it is lost. Two that ever
stood side by side under two numbers are two requirements, so neither can have become the other. What the base did with a sentence is never the
branch's doing, as long as the branch hasn't put the sentence back. What is known at a commit comes only from those that led to it."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import reduce
from operator import and_, or_
from typing import NamedTuple

ALIKE = 0.8  # how much of their words two sentences must share to be the same one under another number
BASE, SAID = "base", "said"
_OBLIGATION_RE = re.compile(r"\b(?:MUST|SHALL)\b")

Folders = Mapping[str, Mapping[str, str]]  # spec folder -> document -> text


@dataclass(frozen=True, eq=False)
class Version:
    commit: str  # empty for the one that is checked
    folders: Folders
    parents: Sequence[Version] | None = None  # None: the one before it in the list
    theirs: bool = False  # the base has this commit


class Sentence(NamedTuple):
    folder: str
    text: str
    aim: bool = False  # a success criterion: no builder is told to meet it, so nothing else can become one


@dataclass(frozen=True)
class Mark:
    """What one version knows of a sentence."""

    key: str  # the number it has, or had last
    event: int  # number of the version where it went, or where more was learned about that
    stands: bool = True
    became: tuple[Sentence, ...] = ()  # none: it is lost
    free: str = ""  # why nobody has to keep it: BASE (dropped or reworded there), SAID (what it became says all of it), or the id of a question answered with yes
    less: int = 0  # so many obligations has the base taken out of what it was made from
    returns: int = 0  # how often it was brought back
    decision: str = ""  # the owner's last answer about it
    reason: str = ""  # an answer that was written in when it was lost or changed, wherever its question stood
    kept: bool = False  # the owner said no to losing it


Marks = dict[Sentence, Mark]


class Fate(NamedTuple):
    """Sentences that have become one, or were lost as one."""

    end: Sentence  # the one that stands now, or the last that was lost
    was: list[Sentence]  # those that still count, the oldest first
    let_go: list[Sentence]  # those that the owner let go
    fewer: list[Sentence]  # those of which what stands now has fewer obligations


class _Line(NamedTuple):
    end: Sentence  # what stands now, the strongest if there are several, or what was there last
    less: int  # how many obligations that may lack
    let: bool  # on the way there something that said as much was free to go
    all: set[Sentence]


def obligations(text: str) -> int:
    return len(_OBLIGATION_RE.findall(text))


def alike(one: str, other: str) -> float:
    a, b = set(one.lower().split()), set(other.lower().split())
    return 2 * len(a & b) / (len(a) + len(b))


def newest(versions: Iterable[Version]) -> list[Version]:
    """The base as it is now, or as far as the branch has it. More than one only if they have met several times."""
    theirs = [v for v in versions if v.theirs]
    old = {parent for v in theirs for parent in v.parents or ()}
    return [v for v in theirs if v not in old]


class History:
    """`order`: all versions, parents first and the base's before the branch's. Each must be given to `step` in this order."""

    def __init__(self, versions: Sequence[Version], read: Callable[[Version], dict[Sentence, str]]):
        self.parents = {v: list(v.parents) if v.parents is not None else [before] * bool(before) for before, v in zip([None, *versions], versions)}
        self.order: list[Version] = []
        waiting, done = [*reversed(versions)], set()
        while waiting:
            v = waiting[-1]
            ahead = [p for p in self.parents.setdefault(v, list(v.parents or ())) if p not in done]
            if not ahead:
                waiting.pop()
                self.order += [v] * (v not in done)
                done.add(v)
            waiting += ahead
        self.order.sort(key=lambda v: not v.theirs)
        self.now = {v: read(v) for v in self.order}  # each sentence that stands there, with its number
        self._number = {v: i for i, v in enumerate(self.order)}
        self.marks: dict[Version, Marks] = {}
        self.first: dict[Sentence, str] = {}  # the commit where it stood first
        self._stood: dict[Sentence, dict[int, str]] = {}  # number of each version where it stands -> its number there
        for v, i in self._number.items():
            for s, key in self.now[v].items():
                self.first.setdefault(s, v.commit)
                self._stood.setdefault(s, {})[i] = key
        self._age = {s: i for i, s in enumerate(self.first)}
        tips = [self.now[v].keys() for v in newest(self.order)]
        self._still = reduce(and_, tips) if tips else set()  # what the base has today, it hasn't let go
        self._from: dict[Sentence, dict[Sentence, int]] = {}  # what it was made from -> a bit for each version where that was seen
        self._seen: dict[Version, int] = {}  # a bit for each version that led to this one, itself included
        self._here = 0  # the same of the version in hand

    def number(self, version: Version) -> int:
        return self._number[version]

    def is_from_base(self, s: Sentence) -> bool:
        return any(self.order[i].theirs and self._here >> i & 1 for i in self._stood[s])

    def made_from(self, s: Sentence, other: Sentence | None = None) -> dict[Sentence, None]:
        """It and all that has become it. With `other` only as far back as it isn't another requirement than that: two that were joined and
        parted again are still two."""
        found, waiting = dict[Sentence, None](), [s]
        while waiting:
            if (one := waiting.pop()) not in found and not (other and self.two(one, other)):
                found[one] = None
                waiting += [s for s, seen in self._from.get(one, {}).items() if seen & self._here]
        return found

    def two(self, one: Sentence, other: Sentence) -> bool:
        """Whether they ever stood side by side under two numbers."""
        a, b = self._stood[one], self._stood[other]
        return any((one.folder, a[i]) != (other.folder, b[i]) for i in a.keys() & b.keys() if self._here >> i & 1)

    def same(self, one: Sentence, other: Sentence) -> bool:
        """Whether history shows that one was made from the other, or both from a third."""
        return not self.made_from(one, other).keys().isdisjoint(self.made_from(other, one))

    def step(self, version: Version) -> Marks:
        i, now, parents = self._number[version], self.now[version], self.parents[version]
        held = [self.marks[p] for p in parents]
        self._here = self._seen[version] = reduce(or_, (self._seen[p] for p in parents), 1 << i)
        marks: Marks = {}
        for s in dict.fromkeys(s for m in held for s in m):
            if s not in now:
                marks[s] = self._gone(s, parents, held, version, i)
        for s, key in now.items():
            before = [m[s] for m in held if s in m]
            there = next((m for m in before if m.stands), None)
            # Brought back, also if a merge kept it from the side that never heard of the owner's yes.
            again = bool(before) and (not there or any(m.free not in ("", BASE, SAID) for m in before))
            marks[s] = Mark(key, i, returns=max((m.returns for m in before), default=0) + again, reason=there.reason if there else "",
                            decision=next((m.decision for m in before if m.decision), ""))
        for s, others in self._became(marks, version, held).items():
            said = _made_of(s.text, [o.text for o in others]) or version.theirs and any(_holds(o.text, s.text) for o in others)
            all_ = tuple(dict.fromkeys((*marks[s].became, *others)))
            if all_ != marks[s].became:
                marks[s] = replace(marks[s], became=all_, event=i, free=SAID if said and marks[s].free in ("", BASE) else marks[s].free)
            for other in others:
                if not marks[other].decision:
                    marks[other] = replace(marks[other], decision=marks[s].decision)
        self.marks[version] = marks
        return marks

    def _gone(self, s: Sentence, parents: list[Version], held: list[Marks], version: Version, i: int) -> Mark:
        """What the parents know of a sentence that doesn't stand here. What one knows is out of date if another has seen that and knows more."""
        known = [(p, m[s]) for p, m in zip(parents, held) if s in m]
        later = [mark for _, mark in known if not mark.stands
                 and not any(other.event != mark.event and self._seen[q] >> mark.event & 1 for q, other in known)]
        less, free = self._base_took(s, [p for p, mark in known if not (mark.free or mark.became)], parents, held)
        if len({*later}) == 1 and less <= later[0].less and (later[0].free or not free):
            return later[0]  # as it is: when it went is not when others heard of it
        marks = [mark for _, mark in known]
        frees = {m.free: None for m in later}
        dropped = free == BASE or any(m.free == BASE and not m.became for m in later)  # by the base, whatever the branch has made of it since
        free = BASE if dropped else SAID if [*frees] == [SAID] else BASE if version.theirs else next((f for f in frees if f not in ("", SAID)), "")
        became = () if dropped else tuple(dict.fromkeys(o for m in later for o in m.became))
        return Mark(marks[0].key, i, False, became, free, max([less, *(m.less for m in later)]), max(m.returns for m in marks),
                    next((m.decision for m in marks if m.decision), ""), next((m.reason for m in later if m.reason), ""), any(m.kept for m in later))

    def _base_took(self, s: Sentence, mine: list[Version], parents: list[Version], held: list[Marks]) -> tuple[int, str]:
        """How many obligations the base has taken out of what the branch made this from, or BASE if it has dropped it, since the branch last knew."""
        less, made = 0, self.made_from(s)
        for p in mine:
            for q, marks in zip(parents, held):
                for old in made:
                    mark = marks.get(old)
                    if not mark or mark.stands or not self.order[mark.event].theirs or self._seen[p] >> mark.event & 1:
                        continue
                    end = self._line(marks, old).end
                    if not marks[end].stands and not any(self.two(one, other) for one in made for other in made):
                        return 0, BASE
                    less = max(less, obligations(old.text) - marks[end].stands * obligations(end.text))
        return less, ""

    def _became(self, marks: Marks, version: Version, held: list[Marks]) -> dict[Sentence, list[Sentence]]:
        """Finds what the sentences that just went, or were lost before, have become here."""
        now, parents, folders = self.now[version], self.parents[version], version.folders
        stood = {s for m in held for s, mark in m.items() if mark.stands}
        # What came from a parent was made from nothing here, also if its folder has a new name.
        old = {(s.folder, s.text) for s in stood} | {(folder, s.text) for s in stood if s.folder not in folders for folder in folders}
        found: dict[Sentence, list[Sentence]] = {}
        taken: dict[Sentence, list[Sentence]] = {}
        open_, pairs = [], []

        def became(s: Sentence, others: list[Sentence]) -> None:
            found[s] = others
            for o in others:
                links = self._from.setdefault(o, {})
                links[s] = links.get(s, 0) | 1 << self._number[version]
                taken.setdefault(o, []).append(s)

        texts = {s.text for s in now}
        for s in sorted((s for s, mark in marks.items() if not mark.stands), key=lambda s: s.text not in texts):  # what only moved comes first
            mark, just = marks[s], [p for p, m in zip(parents, held) if s in m and m[s].stands]
            if not just and (mark.free or mark.became):
                continue
            words = {one.text for one in self.made_from(s, s)}

            def near(o: Sentence) -> bool:
                """In its folder, or in a new one if its own is gone."""
                return o.folder == s.folder or s.folder not in folders and not any(o.folder in p.folders for p in just or parents)

            fit = [o for o in now if s.aim or not o.aim]
            here = [o for o in fit if near(o)]
            parts = [o for o in here if _holds(s.text, o.text)]
            if _made_of(s.text, [o.text for o in parts]):
                became(s, parts)
                continue
            rank = {o: (now[o] == mark.key, max(alike(text, o.text) for text in words)) for o in here}
            sure = [o for o in here if _holds(o.text, s.text) and not self.two(s, o)]
            if not sure and not any(own and much >= ALIKE for own, much in rank.values()):  # else what stands elsewhere is a copy
                sure = [o for o in fit if _made_of(s.text, [o.text]) and not (self.is_from_base(o) and self.two(s, o))]
            if sure := sure or sorted((o for o in here if self.same(s, o)), key=rank.__getitem__)[-1:]:
                became(s, sure)
            else:
                open_.append((s, mark, just, rank))
        for s, mark, just, rank in open_:  # only now is it known what all the others were made from
            for o, (own, much) in rank.items():
                if ((o.folder, o.text) not in old and (just or not self.is_from_base(o))
                        and (own and (just or mark.kept) or much >= ALIKE and _kind(now[o]) == _kind(mark.key))
                        and not any(self.two(one, other) for one in self.made_from(s, s) for other in self.made_from(o, o))):
                    pairs.append((much, own, s, o))
        for _, _, s, o in sorted(pairs, key=lambda pair: pair[:2], reverse=True):
            if s not in found and all(self.same(s, other) for other in taken.get(o, ())):
                became(s, [o])
        return found

    def _line(self, marks: Marks, s: Sentence) -> _Line:
        """Follows what a sentence became, but never into another requirement that it was joined with for a while."""
        best, much, free, seen, waiting = (s, marks[s].less), None, False, set[Sentence](), [(s, 0)]
        while waiting:
            one, less = waiting.pop(0)
            if one in seen:
                continue
            seen.add(one)
            mark, said = marks[one], obligations(one.text)
            free = free or one != s and self._free(marks, one) not in ("", SAID) and said + less >= obligations(s.text)
            less += mark.less
            if mark.stands and (much is None or said + less > much):
                best, much = (one, less), said + less
            elif much is None:
                best = one, less
            for o in mark.became:
                if self.two(s, o) and not _holds(o.text, s.text):
                    continue
                # The other parts of a split keep their own share, and what was joined with it has brought its own.
                others: list[Sentence] = []
                for t in sorted((t for t, seen_ in self._from.get(o, {}).items() if seen_ & self._here), key=lambda t: -obligations(t.text)):
                    if all(self.two(t, other) for other in (one, *others)):
                        others.append(t)
                waiting.append((o, less + max(0, said - obligations(o.text)) * (mark.free == SAID) - sum(obligations(t.text) for t in others)))
        return _Line(*best, free, seen)

    def _free(self, marks: Marks, s: Sentence) -> str:
        return "" if marks[s].free == BASE and s in self._still else marks[s].free

    def fates(self, version: Version) -> list[Fate]:
        """All that is lost or has become something else in this version."""
        marks = self.marks[version]
        lines = {s: self._line(marks, s) for s, mark in marks.items() if not mark.stands}

        def answers(s: Sentence) -> bool:
            """Whether nobody has to ask any more what became of those that became this."""
            return marks[s].stands or self._free(marks, s) != SAID

        def said_by_others(s: Sentence) -> bool:
            """Whether what stands says all of it after all, as when a merge takes one side's split; or whether it was only joined from others, word
            for word, and each of these is followed by itself or was let go."""
            there = [o.text for o in self.now[version] if (o.folder == s.folder or s.folder not in version.folders) and (s.aim or not o.aim)]
            joined = [t.text for t, seen in self._from.get(s, {}).items() if seen & self._here and not (
                marks[t].free == SAID or marks[t].free == BASE and (marks[t].became or s in self._still))]
            return _made_of(s.text, there) or _made_of(s.text, joined)

        found: dict[Sentence, Fate] = {}
        for s in sorted(lines, key=self._age.__getitem__):
            (end, less, let, line), free = lines[s], self._free(marks, s)
            if free in (BASE, SAID) and (not marks[s].became or any(answers(one) for one in line - {s})) or said_by_others(s):
                continue
            stands, yes = marks[end].stands, free not in ("", BASE, SAID)
            if let and not yes and not stands and s not in self._still:
                continue
            if not stands:
                end = next((e for e in found if not marks[e].stands and self.same(e, end)), end)
            fate = found.setdefault(end, Fate(end, [], [], []))
            (fate.let_go if yes else fate.was).append(s)
            if not yes and stands and obligations(end.text) + less < obligations(s.text):
                fate.fewer.append(s)
        # What it was joined with for a while is not what was lost.
        return [f if marks[f.end].stands else f._replace(end=(f.was or f.let_go)[-1]) for f in found.values()]


def _kind(key: str) -> str:
    return key.rpartition("-")[0]


def _word_for_word(part: str) -> str:
    """Matches it without its full stop, wherever it stands: its first letter may be a small one there. Everything else counts, also MUST or must."""
    bare = part.strip(" .;,")
    return rf"(?<!\w)(?i:{re.escape(bare[:1])}){re.escape(bare[1:])}(?!\w)"


def _holds(text: str, part: str) -> bool:
    """Whether it says this word for word, whatever stands around it: "A must b, and c must d." holds "C must d." """
    return re.search(_word_for_word(part), text) is not None


def _made_of(text: str, parts: Iterable[str]) -> bool:
    """Whether these say all of it, with nothing but `and` between them."""
    for part in sorted(parts, key=len, reverse=True):
        text = re.sub(_word_for_word(part), " ", text)
    return re.fullmatch(r"(?:\band\b|[\s.,;])*", text) is not None
