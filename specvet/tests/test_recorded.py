"""The same logic as Ergane: its answers for the cases in recorded.json, written down once by parity/record.py. Rule, level, place
and order have to agree. A case with a `difference` differs on purpose; its number is the one in DIFFERENCES.md. `before` counts the
edits that are on the base already."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from support import SPEC, RepoTest, commit, edit, git  # noqa: E402

CASES = json.loads((HERE / "recorded.json").read_text(encoding="utf-8"))
NEW = ("stories", "kept_requirements", "open_questions")
BANNED = "ergane|factory|persona|epic|dispatch|roadmap|temporal|node|operator|frontmatter|corpus"


class Recorded(RepoTest):
    def answer(self, case):
        """specvet's report for one case, starting from the undamaged example."""
        for n, (path, old, new) in enumerate(case["edits"], 1):
            edit(self.repo, path, old, new)
            if n == case.get("before"):
                commit(self.repo)
                git(self.repo, "branch", "-f", "main")
        settings = self.tmp / "settings.toml"
        settings.write_text('todo_marker = "ERGANE-TODO:"\n' + ('[gates]\ntest = "python -m unittest"\n' if case.get("settings", True) else ""))
        return self.check(SPEC, base="main", settings=settings)

    def one(self, name):
        return next(case for case in CASES if case["name"] == name)


class SameLogic(Recorded):
    """One test per case, made below."""

    def same(self, case):
        report = self.answer(case)
        self.assertEqual(report.could_not_run, {})
        theirs, ours = case["ergane"], [f for f in report.findings if f.rule not in NEW]
        for channel in (["note"], ["refusal", "advisory"]):
            old, new = ([f for f in found if (f["level"] if isinstance(f, dict) else f.level) in channel] for found in (theirs, ours))
            if channel != ["note"]:  # Ergane lists its advice about evidence apart, after all else; here every rule keeps its place
                old.sort(key=lambda f: f["rule"] == "evidence")
            self.assertEqual([(f["rule"], f["level"]) for f in old], [(f.rule, f.level) for f in new])
            for f, g in zip(old, new):
                self.assertIn(f["place"], ("", f"{Path(g.path).name}:{g.line}"))
                self.assertIn(f["key"], ("", g.key))


def add(number, case):
    setattr(SameLogic, f"test_{number:02}_{'_'.join(case['name'].replace(',', '').replace('.', '_').split())}", lambda self: self.same(case))


for number, case in enumerate(CASES):
    if "difference" not in case:
        add(number, case)


class Differences(Recorded):
    """One test for each number in DIFFERENCES.md: what Ergane says, then what is said here."""

    def both(self, name, *rules):
        case = self.one(name)
        report = self.answer(case)
        self.assertEqual(report.could_not_run, {})
        return [(f["rule"], f["level"]) for f in case["ergane"] if f["rule"] in rules], [(f.rule, f.level) for f in report.findings if f.rule in rules], report

    def test_01_the_state_on_the_base_counts(self):
        for name in ("no front matter, a broken citation", "landed only on the branch"):
            with self.subTest(name):
                self.setUp()
                old, new, _ = self.both(name, "anchor_resolution")
                self.assertEqual((old, new), ([("anchor_resolution", "advisory")], [("anchor_resolution", "refusal")]))

    def test_02_only_invented_files_is_a_refusal(self):
        old, new, _ = self.both("every cited file is invented", "anchor_resolution")
        self.assertEqual((old, new), ([], [("anchor_resolution", "refusal")] * 3))

    def test_03_a_story_that_cannot_be_read_is_a_refusal(self):
        old, new, report = self.both("a story heading without a priority", "stories")
        self.assertEqual((old, new), ([], [("stories", "refusal")]))
        self.assertEqual(report.of("refusal")[0].line, 29)

    def test_03_every_fault_of_the_text_is_told_at_once(self):
        old, new, report = self.both("two requirements without MUST", "stories", "workgraph")
        self.assertEqual((old, new), ([("workgraph", "refusal")], [("stories", "refusal")] * 2))
        self.assertIn("waits until this is repaired", report.not_applicable["workgraph"])

    def test_03_what_looks_like_an_item_is_not_passed_over(self):
        old, new, report = self.both("a requirement and a story in another form", "stories")
        self.assertEqual((old, new, [(f.line, f.key) for f in report.of("refusal")]), ([], [("stories", "refusal")] * 2, [(46, "US4"), (44, "FR-004")]))
        old, new, _ = self.both("the heading of the record misspelt", "refinement_record")
        self.assertEqual((old, new), ([], [("refinement_record", "refusal")]))

    def test_03_a_line_at_the_margin_belongs_to_the_item(self):
        old, new, _ = self.both("a line at the margin under a scenario", "scenario_coverage")
        self.assertEqual((old, new), ([("scenario_coverage", "refusal")], []))

    def test_04_another_spec_cannot_hide_this_ones_fault(self):
        old, new, _ = self.both("a broken dependency beside another spec's fault", "frontmatter")
        self.assertEqual((old, new), ([], [("frontmatter", "refusal")]))

    def test_05_bad_utf8_is_a_refusal(self):
        old, new, report = self.both("spec.md is not UTF-8", "crash", "stories")
        self.assertEqual((old, new), ([("crash", "")], [("stories", "refusal")]))
        self.assertEqual(report.result, "rejected")

    def test_06_an_open_question_is_for_a_person(self):
        old, new, report = self.both("an open question in the record", "refinement_record", "open_questions")
        self.assertEqual((old, new), ([("refinement_record", "refusal")], [("open_questions", "question")]))
        self.assertEqual(report.result, "needs_person")

    def test_07_without_settings_a_shared_file_is_advice(self):
        old, new, report = self.both("two stories, one file, no settings", "slice_contention")
        self.assertEqual((old, new), ([("slice_contention", "refusal")], [("slice_contention", "advisory")]))
        self.assertEqual(report.base, self.first)

    def test_08_words_that_only_ergane_reads(self):
        rules = ("frontmatter", "workgraph", "refinement_record")
        old, new, report = self.both("words that only Ergane reads", *rules)
        self.assertEqual((old, new), ([(rule, "refusal") for rule in (*rules, rules[2])], []))
        self.assertEqual(report.result, "accepted")
        self.setUp()
        old, new, report = self.both("two stories, one file, ordered by the front matter", "slice_contention", "refinement_record")
        self.assertEqual((old, new), ([("slice_contention", "advisory")], [("slice_contention", "advisory"), ("refinement_record", "refusal")]))
        self.assertIn("are not ordered", next(f.message for f in report.findings if f.rule == "slice_contention"))

    def test_09_no_message_needs_ergane_to_be_understood(self):
        for case in CASES:
            with self.subTest(case["name"]):
                self.setUp()
                for f in self.answer(case).findings:
                    self.assertNotRegex(f"{f.message} {f.fix}".replace("ERGANE-TODO:", "").replace("yaml.parser", ""), rf"(?i)\b({BANNED})")
                    self.assertTrue(f.fix or f.level == "note", f)

    def test_10_a_requirement_that_no_story_implements(self):
        old, new, report = self.both("a requirement that no story implements", "workgraph")
        self.assertEqual((old, new, report.of("refusal")[0].key), ([], [("workgraph", "refusal")], "FR-003"))

    def test_11_nothing_outside_the_repository_is_opened(self):
        old, new, report = self.both("a citation outside the repository", "anchor_resolution")
        self.assertEqual(old, new)
        self.assertIn("line 999 is past end of file", next(f["text"] for f in self.one("a citation outside the repository")["ergane"] if f["place"]))
        self.assertIn("points outside the repository", report.of("refusal")[0].message)

    def test_12_a_review_against_a_name(self):
        """A name such as HEAD is another commit in another clone. test_check.py has the commit that nobody else has."""
        old, new, _ = self.both("a record reviewed against a name", "refinement_record")
        self.assertEqual((old, new), ([], [("refinement_record", "refusal")]))

    def test_new_the_record_cannot_be_removed(self):
        old, new, _ = self.both("the record removed", "refinement_record")
        self.assertEqual((old, new), ([], [("refinement_record", "refusal")]))


if __name__ == "__main__":
    unittest.main()
