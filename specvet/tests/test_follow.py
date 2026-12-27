"""Small histories, without git: what became of each requirement. One line per commit, the parents behind `<`, those of the base start with `m`.
The last is the one that is checked. In `1=a 2=b+c`, FR-001 says a, and FR-002 says b and c, word for word."""
from __future__ import annotations

import re
import unittest

from .support import HERE  # noqa: F401  finds the package
from specvet.follow import Version
from specvet.kept import kept_requirements

SAYS = {
    "a": "the desk MUST show every open fee",
    "a'": "the desk MUST show each open fee",
    "a*": "each open fee MUST be on the screen of the desk",
    "a-": "the desk shows every open fee",
    "a~": "the desk must show every open fee",
    "ac;": "the desk MUST show every open fee, and reminders MUST go out on Monday morning;",
    "b": "a member MUST see the last payment and the receipt MUST name the book",
    "b'": "a member MUST see the newest payment and the receipt MUST name the book",
    "b'-": "a member MUST see the newest payment",
    "b-": "a member MUST see the last payment",
    "b2": "the receipt MUST name the book",
    "c": "reminders MUST go out on Monday morning",
    "c'": "reminders MUST go out on Tuesday morning",
    "d": "nobody MUST wait for longer than ten minutes",
    "20%": "members pay a rate of 20%",
    "20": "members pay a rate of 20",
}
OLD, NEW = "specs/001-fees", "specs/002-desk"


def spec(items: str) -> dict[str, dict[str, str]]:
    """`/3=c` stands in the other folder, `S1=a` is a success criterion."""
    lines: dict[str, list[str]] = {}
    for number, says in (item.split("=") for item in items.split()):
        text = ", and ".join(SAYS[part] for part in says.split("+"))
        key = f"SC-00{number[-1]}" if "S" in number else f"FR-00{number[-1]}"
        lines.setdefault(NEW if "/" in number else OLD, []).append(f"- **{key}**: {text[0].upper()}{text[1:]}.")
    order = {"FR": "## Requirements\n\n### Functional Requirements", "SC": "## Success Criteria"}
    return {folder: {"spec.md": "# Fees\n" + "".join(f"\n{title}\n\n" + "\n".join(line for line in found if line[4:6] == kind) + "\n" for kind, title in order.items())}
            for folder, found in lines.items()}


class Follow(unittest.TestCase):
    def told(self, history: str, decisions: dict[str, str] | None = None) -> tuple[list[str], str]:
        commits: dict[str, Version] = {}
        for line in history.strip().splitlines():
            head, _, items = line.partition(":")
            name, _, parents = head.partition("<")
            commits[name.strip()] = Version(name.strip(), spec(items), [commits[p] for p in parents.split()], name.strip().startswith("m"))
        found = [*kept_requirements([*commits.values()], decisions or {}, {OLD, NEW})]
        short = {"is gone. It": "gone", "has fewer MUST": "fewer"}
        said = [f"{short.get(words[0], 'asked')} {f.key}" if (words := re.findall("|".join(short), f.message)) and f.level == "refusal" else f"{f.level} {f.key}"
                for f in found if hasattr(f, "level")] + [f"changed {f.key}" for f in found if hasattr(f, "was")]
        return sorted(said), " ".join(f"{f.message} {f.fix}" for f in found if hasattr(f, "level"))

    def test_what_is_told(self):
        for why, history, expected in HISTORIES:
            with self.subTest(why):
                self.assertEqual(self.told(history)[0], sorted(filter(None, expected.split(", "))))

    def yes(self, history: str) -> list[str]:
        """What is told after the owner has said yes to the one question that is asked."""
        ids = {*re.findall(r"a yes to (Q-\w+)", self.told(history)[1])}
        self.assertEqual(len(ids), 1)
        return self.told(history, {ids.pop(): "yes"})[0]

    def test_one_loss_is_one_question(self):
        """Half of a joined requirement goes: the owner is asked about that one, not about the joined one as well."""
        self.assertEqual(self.yes("m: 1=a 2=b\n x < m: 1=a+b\n y < x: 1=a"), ["note FR-002"])
        self.assertEqual(self.yes("m: 1=a 2=b\n x < m: 1=a\n y < x: 1=a"), ["note FR-002"])

    def test_a_no_with_something_else_to_do_can_be_obeyed(self):
        history = "m: 1=a 2=b\n x < m: 2=b\n y < x: 1=a* 2=b"
        self.assertEqual(self.told(history)[0], ["gone FR-001"])
        asked = re.search(r"a yes to (Q-\w+)", self.told("m: 1=a 2=b\n x < m: 2=b")[1])[1]
        self.assertEqual(self.told(history, {asked: "no, but it may be on the screen"})[0], ["changed FR-001", "note FR-001"])


# What the branch did, or both, then what is told about it.
HISTORIES = [
    ("a MUST in small letters is no MUST", "m: 1=a\n x < m: 1=a~", "fewer FR-001"),
    ("nor is it a mere split", "m: 1=a+c\n x < m: 1=a~ 2=c", "fewer FR-001"),
    ("a sign less is a change", "m: 1=a S1=20%\n x < m: 1=a S1=20", "changed SC-001"),
    # joined and split
    ("joined", "m: 1=a 2=b\n x < m: 1=a+b", "changed FR-001"),
    ("joined, and then one half cut off", "m: 1=a 2=b\n x < m: 1=a+b\n y < x: 1=a", "gone FR-002"),
    ("joined, and then both dropped", "m: 1=a 2=b 3=c\n x < m: 1=a+b 3=c\n y < x: 3=c", "gone FR-002"),  # with the other, as one question
    ("softened, joined, parted", "m: 1=a 2=b\n x < m: 1=a 2=b-\n y < x: 1=a+b-\n z < y: 1=a 2=b-", "fewer FR-002"),
    ("joined and parted, then reworded", "m: 1=a 2=b\n x < m: 1=a+b\n y < x: 1=a 2=b\n z < y: 1=a' 2=b", "changed FR-001"),
    ("split", "m: 1=b\n x < m: 1=b- 2=b2", ""),
    ("reworded, then split", "m: 1=b\n x < m: 1=b'\n y < x: 1=b'- 2=b2", "changed FR-001"),
    ("split into other words", "m: 1=b\n x < m: 1=b'- 2=b2", "fewer FR-001"),
    ("split, and one part dropped", "m: 1=b\n x < m: 1=b- 2=b2\n y < x: 1=b-", "gone FR-002"),
    ("said all along by another that stays", "m: 1=a+c 2=a\n x < m: 1=a+c", "gone FR-002"),
    # criteria
    ("a requirement can't become a criterion", "m: 1=a 2=b\n x < m: 2=b S1=a", "gone FR-001"),
    ("a criterion in nearly the words of a requirement is another thing", "m: 1=b S1=c\n x < m: 1=b\n y < x: 1=b 2=c'", "gone SC-001"),
    ("but a criterion can become a requirement", "m: 1=a S1=c\n x < m: 1=a 2=c", ""),
    # the base
    ("the base dropped it, and so did the branch", "m: 1=a 2=b\n x < m: 1=a\n m2 < m: 1=a\n y < x m2: 1=a", ""),
    ("the base has it back", "m: 1=a 2=b\n m2 < m: 1=a\n m3 < m2: 1=a 2=b\n x < m2: 1=a'\n y < x m3: 1=a'", "changed FR-001, gone FR-002"),
    ("the base dropped it, then took it back with the branch", "m: 1=a+c\n m2 < m: 3=d\n mx < m: 1=ac;\n m3 < mx m2: 1=ac; 3=d\n y < m3: 3=d", "gone FR-001"),
    ("the branch's own goes with one that the base dropped", "m: 1=a 2=b\n x < m: 1=a 2=b 3=c\n y < x: 1=a 2=b+c\n m2 < m: 1=a\n z < y m2: 1=a", "gone FR-003"),
    ("the base joined two, then dropped them", "m: 1=a 2=b\n m2 < m: 1=a+b\n m3 < m2: 3=c\n x < m: 1=a 2=b 3=d\n y < x m3: 2=d 3=c", ""),
    ("the base moved it, the branch softened it", "m: 1=a 2=b\n m2 < m: 1=b /1=a\n x < m: 1=a- 2=b\n y < x m2: 1=b /1=a-", "fewer FR-001"),
    ("the base rewords what the branch split, and both parts have that", "m: 1=b\n x < m: 1=b- 2=b2\n m2 < m: 1=b'\n y < x m2: 1=b' 2=b2", "changed FR-001"),
    ("merged as one commit, and the branch goes on", "m: 1=a\n x < m: 1=a 2=c\n y < x: 1=a 2=c'\n m2 < m: 1=a 2=c'\n z < y m2: 1=a' 2=c'", "changed FR-001, changed FR-002"),
    ("a loss on another line of the branch", "m: 1=a 2=b\n x < m: 1=a' 2=b\n y < m: 1=a\n z < x y: 1=a'", "changed FR-001, gone FR-002"),
    # other folders and numbers
    ("moved", "m: 1=a 2=b\n x < m: 1=a /1=b", ""),
    ("moved, then dropped there", "m: 1=a 2=b\n x < m: 1=a /1=b /2=c\n y < x: 1=a /2=c", "gone FR-001"),
    ("a copy that goes again", "m: 1=a 2=b\n x < m: 1=a 2=b /1=b /2=c\n y < x: 1=a 2=b", "gone FR-002"),
    ("moved, over a number that something else had", "m: 1=a 2=b /1=c\n x < m: 1=a /1=b", "gone FR-001"),
    ("other words that stand elsewhere all along", "m: 1=a 2=b /1=b\n x < m: 1=a /1=b", "gone FR-002"),
    ("two change places", "m: 1=a 2=c\n x < m: 1=c 2=a", ""),
    ("dropped, and the next takes its number", "m: 1=a 2=c\n x < m: 1=c", "gone FR-001"),
]
