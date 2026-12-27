"""What is checked and against what: which specs, the first version, questions, decisions, settings, and a hostile branch."""
import json
import os
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import SPEC, RepoTest, commit, git  # noqa: E402

from specvet.report import CheckerError  # noqa: E402

CONFLICT = "the branch conflicts with the base; run `git merge origin/main`, resolve the conflict and commit"
FR3 = "- **FR-003**: The report MUST list open fees only, one per line, as `library/report.py:4` does for late books today.\n"
FR1 = "- **FR-001**: The fee MUST be 20 cents for each day after the due day.\n"
ASK = "[NEEDS CLARIFICATION: 30 or 60 days?]"


class CheckTest(RepoTest):
    def story(self, **fields):
        path = self.tmp / "story.json"
        path.write_text(json.dumps({"id": "SPEC-012", **fields}))
        return path

    def remove_fr3(self):
        self.edit("spec.md", FR3, "")
        self.edit("spec.md", "implements: [FR-003]", "implements: []")
        self.edit("tasks.md", ", FR-003", "")


class WhichSpecs(CheckTest):
    def test_nothing_changed(self):
        self.write("README.md", "hello\n")
        report = self.check()
        self.assertEqual((report.result, report.specs, report.ran), ("accepted", [], []))

    def test_only_what_changed_uncommitted_and_new_files_included(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        self.assertEqual(self.check().specs, [SPEC])
        self.commit()
        self.write("specs/013-fines/spec.md", "# Fines\n")
        report = self.check()
        self.assertEqual(report.specs, [SPEC, "specs/013-fines"])
        self.assertTrue(report.dirty)

    def test_what_the_base_changed_since_is_not_this_branchs(self):
        git(self.repo, "checkout", "-q", "main")
        self.edit("/specs/011-book-loans/plan.md", "One table.", "Two tables.")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual(self.check().specs, [])
        self.assertEqual(self.check(head="work").specs, [])

    def test_a_setup_that_finds_no_spec_never_passes(self):
        with self.assertRaisesRegex(CheckerError, "no file of the story is in a spec folder"):
            self.check(story=self.story(files=["docs/specs/012-late-fees/spec.md"]))
        self.write("specvet.toml", 'specs = "spec"\n')
        with self.assertRaisesRegex(CheckerError, "there is no folder `spec`"):
            self.check()

    def test_the_storys_files_and_named_folders(self):
        story = self.story(files=["README.md", f"{SPEC}/spec.md", f"{SPEC}/tasks.md"])
        report = self.check(story=story)
        self.assertEqual((report.story, report.specs), ("SPEC-012", [SPEC]))
        self.assertEqual(self.check("specs/011-book-loans", story=story).specs, ["specs/011-book-loans"])
        self.assertEqual(self.check(str(self.repo / SPEC)).specs, [SPEC])

    def test_a_folder_that_is_not_there_is_refused(self):
        self.assertEqual(self.rows(self.check("specs/099-none"), "stories"), [("stories", "refusal", "spec.md:None", None)])
        self.write("specs/013-fines/notes.md", "later\n")
        self.assertEqual(self.check().result, "rejected")

    def test_a_folder_outside_is_not_looked_at(self):
        for name in ("../repo2/specs/x", "/etc"):
            with self.assertRaises(CheckerError):
                self.check(name)

    def test_a_link_as_a_new_folder_is_not_passed_over(self):
        (self.repo / "specs/013-copy").symlink_to("012-late-fees")
        (self.repo / "specs/README.md").symlink_to("../README.md")
        for options in ({}, {"head": self.commit()}):
            report = self.check(**options)
            self.assertEqual((report.specs, report.result), (["specs/013-copy"], "rejected"))

    def test_a_name_that_is_no_utf8(self):
        folder = os.fsencode(self.repo / "specs") + b"/013-\xff"
        os.mkdir(folder)
        open(folder + b"/spec.md", "w").close()
        self.assertEqual(self.check().result, "rejected")

    def test_a_removed_folder_that_never_was_a_spec(self):
        self.write("specs/013-notes/notes.md", "later\n")
        self.commit()
        git(self.repo, "branch", "-f", "main")
        git(self.repo, "rm", "-rq", "specs/013-notes")
        self.assertEqual(self.check().result, "accepted")

    def test_a_storys_folder_with_a_new_name(self):
        story = self.story(files=[f"{SPEC}/spec.md"])
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        report = self.check(story=story)
        self.assertEqual((report.result, report.of("refusal")[0].message), ("rejected", "the story's spec folder is gone; keep its name"))

    def test_a_landed_spec_that_is_opened_again(self):
        """Advice only if both sides say landed or deferred. test_recorded.py has the branch that says it alone."""
        self.edit("spec.md", "state: ready", "state: landed")
        self.commit()
        git(self.repo, "branch", "-f", "main")
        self.edit("spec.md", "report.py:4`", "report.py:40`")
        self.assertEqual(self.rows(self.check(), "anchor_resolution")[0][1], "advisory")
        for state, level in (("deferred", "advisory"), ("ready", "refusal"), ("[landed]", "refusal")):
            self.edit("spec.md", (self.repo / SPEC / "spec.md").read_text().splitlines()[1], f"state: {state}")
            self.assertEqual(self.rows(self.check(), "anchor_resolution")[0][1], level)

    def test_what_is_no_citation(self):
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n`localhost:8080`, `redis:7`, `09:30`, `16:9`, `Host: evil.example:8097`, `http://a.example:80`\n")
        self.assertEqual(self.check().result, "accepted")
        for cited in ("none.py:3", "nope/none:3"):
            self.edit("plan.md", "`redis:7`", f"`redis:7`, `{cited}`")
            self.assertIn(cited, self.check().reason)

    def test_a_folder_that_starts_with_a_dot(self):
        self.write("specs/.013-x/spec.md", "nothing\n")
        self.assertEqual(self.check().result, "rejected")

    def test_a_fence_that_never_closes(self):
        """In plan.md the next block would close it, in tasks.md nothing does."""
        for name in ("plan.md", "tasks.md"):
            text = (self.repo / SPEC / name).read_text()
            self.write(f"{SPEC}/{name}", "```\n\nSee `nope/none.py:3`.\n\n" + text)
        self.assertEqual(self.rows(self.check(), "stories"), [("stories", "refusal", "plan.md:1", None), ("stories", "refusal", "tasks.md:1", None)])

    def test_specs_may_live_elsewhere(self):
        git(self.repo, "mv", "specs", "docs")
        self.write("specvet.toml", 'specs = "docs"\n')
        self.assertEqual(self.check().specs, ["docs/011-book-loans", "docs/012-late-fees"])

    def test_case_knows_the_files_of_each_story(self):
        from specvet.check import open_case

        with open_case(self.repo, [SPEC]) as case:
            self.assertEqual(case.specs, [SPEC])
            self.assertEqual(case.files[SPEC]["US2"], ["library/fees.py", "tests/test_payments.py"])
            self.assertEqual(case.story["decisions"], {})

    def test_each_spec_without_a_rule_is_named(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        self.edit("/specs/011-book-loans/plan.md", "One table.", "Two tables.")
        report = self.check()
        self.assertIn("refinement_record", report.ran)
        self.assertEqual(report.not_applicable, {"refinement_record": "specs/011-book-loans: the plan has no Refinement Record"})

    def test_nothing_is_written(self):
        self.edit("spec.md", "state: ready", "state: ready\nfixes: [abc]")
        before = {path: path.stat().st_mtime_ns for path in self.repo.rglob("*")}
        self.check()
        self.assertEqual({path: path.stat().st_mtime_ns for path in self.repo.rglob("*")}, before)


class KeptRequirements(CheckTest):
    def kept(self, *specs, **options):
        report = self.check(*specs, **options)
        self.assertIn("kept_requirements", report.ran, "or the test says nothing")
        self.assertEqual(report.could_not_run, {})
        return [(f.level, f.key) for f in report.findings if f.rule == "kept_requirements"], [c.key for c in report.changed], report

    def test_an_id_that_is_gone(self):
        self.remove_fr3()
        found, changed, report = self.kept()
        self.assertEqual((found, changed, report.result), ([("refusal", "FR-003")], [], "rejected"))
        self.assertIn("[NEEDS CLARIFICATION: should FR-003 go? why]", report.of("refusal")[0].fix)
        self.assertEqual(report.first_version, {SPEC: self.first})

    def test_only_the_owners_yes_lets_it_go(self):
        """The refusal names the id of the loss, which is about these words and no others."""
        self.remove_fr3()
        lost = re.search(r"a yes to (Q-\w+)", self.check().reason)[1]
        for said, level, result in (("yes", "note", "accepted"), ("Yes, drop it.", "note", "accepted"), ("no, it stays", "refusal", "rejected")):
            found, _, report = self.kept(story=self.story(decisions={lost: said}))
            self.assertEqual((found, report.result, [q.decision for q in report.questions]), ([(level, "FR-003")], result, [said]))
        self.assertIn("The owner decided: no, it stays", report.reason)
        self.assertEqual([f for f in report.findings if f.rule == "open_questions"], [])
        self.edit("spec.md", "- **FR-001**: The fee MUST be 20 cents for each day after the due day.\n", "")
        self.assertEqual(self.kept(story=self.story(decisions={lost: "yes"}))[0], [("refusal", "FR-001"), ("note", "FR-003")])

    def test_what_is_no_answer(self):
        for decisions in ({"FR-003": "No. It stays."}, {"Q-1f3a9c": " "}, {"Q-1f3a9c": 30}, None, ["yes"]):
            with self.subTest(decisions), self.assertRaisesRegex(CheckerError, "`decisions`"):
                self.check(story=self.story(decisions=decisions))

    def test_commented_out_is_gone(self):
        good = (self.repo / SPEC / "spec.md").read_text()
        for before, after in (("<!--\n", "-->\n"), ("<!-- ", " -->\n"), ("```\n<!--\n```\n<!--\n", "-->\n"), ("x <!-- y\n", "-->\n")):
            with self.subTest(before):
                self.write(f"{SPEC}/spec.md", good.replace(FR3, before + FR3.rstrip() * (before == "<!-- ") + FR3 * (before != "<!-- ") + after))
                self.assertEqual(self.kept()[0], [("refusal", "FR-003")])

    def test_a_comment_mark_as_text_hides_nothing(self):
        self.edit("spec.md", "Members who bring", "The mark `<!--` is only text.\n\n```\n<!--\n```\n\nMembers who bring")
        self.assertEqual(self.kept()[:2], ([], []))

    def test_a_section_that_disappears_counts_item_by_item(self):
        self.edit("spec.md", "## Success Criteria\n\n- **SC-001**: Nobody at the desk works out a fee by hand.\n", "")
        self.edit("spec.md", "2. **Given** a book that is not late, **When** the fee is worked out, **Then** it is zero,\n   and a committed test asserts it.\n", "")
        self.assertEqual(self.kept()[0], [("refusal", "US1-S2"), ("refusal", "SC-001")])

    def test_an_item_without_words_is_gone(self):
        self.edit("spec.md", "Nobody at the desk works out a fee by hand.", ASK)
        self.assertEqual(self.kept()[0], [("refusal", "SC-001")])

    def test_two_items_with_one_number(self):
        """The cheapest way to repair a doubled number would be to delete the second one."""
        for line in ("- **FR-002**: A member MUST get a receipt.\n", "- **SC-001**: Nobody waits.\n"):
            with self.subTest(line):
                self.setUp()
                self.edit("spec.md", "## Work Graph", line + "\n## Work Graph")
                self.assertEqual(self.rows(self.check(), "stories")[0][3], line[4:10])
                self.commit()
                self.edit("spec.md", line, "")
                self.assertEqual(self.kept()[0], [("refusal", line[4:10])])

    def test_a_line_at_the_margin_is_kept_too(self):
        self.edit("spec.md", ", and the fee MUST NOT go below zero.", ",\nand the fee MUST NOT go below zero.")
        self.commit()
        self.edit("spec.md", ",\nand the fee MUST NOT go below zero.", ".")
        self.assertEqual(self.kept()[0], [("refusal", "FR-002")])

    def test_an_item_in_another_form_is_kept_too(self):
        for line in ("- **FR-004:** Fees are low.", "FR-004 Fees MUST be low.", "| FR-004 | Fees MUST be low. |", "* NFR-004: Fees are low.", "- **FR-004a**: Fees are low.",
                     "- [ ] **FR-004**: Fees are low.", "- **FR004**: Fees are low.", "- **FR 004**: Fees are low.", "- **FR_004 (new)**: Fees are low.", "* **FR-002**: Fees MUST be low."):
            with self.subTest(line):
                self.setUp()
                self.edit("spec.md", "## Success Criteria", line + "\n\n## Success Criteria")
                (found,) = self.check().of("refusal")
                self.assertEqual((found.rule, found.line), ("stories", 44))
                self.commit()
                self.edit("spec.md", line + "\n", "")
                self.assertEqual(len(self.kept()[0]), 1)

    def test_renumbered_is_no_loss(self):
        for path, count in (("spec.md", 2), ("tasks.md", 1)):
            for _ in range(count):
                self.edit(path, "FR-003", "FR-007")
        self.assertEqual(self.kept()[:2], ([], []))

    def test_a_number_given_to_another_requirement_hides_nothing(self):
        fr2 = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        self.edit("spec.md", fr2 + FR3, fr2.replace("FR-002", "FR-003"))
        self.edit("spec.md", "implements: [FR-002]", "implements: []")
        self.assertEqual(self.kept()[0], [("refusal", "FR-003")])

    def test_reworded_is_listed(self):
        self.edit("spec.md", "The fee MUST be 20 cents", "The fee MUST be 10 cents")
        found, changed, report = self.kept()
        self.assertEqual((found, changed, report.result), ([], ["FR-001"], "accepted"))
        self.assertIn("10 cents", report.changed[0].now)
        self.commit()
        self.edit("spec.md", "The fee MUST be 10 cents", "The fee MUST be 5 cents")
        (change,) = self.check().changed
        self.assertEqual(([text[16:24] for text in change.was], change.now[16:23], change.allowed), (["20 cents", "10 cents"], "5 cents", False))

    def test_kept_words_in_a_new_sentence_are_listed_too(self):
        self.edit("spec.md", "- **FR-003**: The report", "- **FR-003**: It is no longer needed that: The report")
        self.assertEqual(self.kept()[:2], ([], ["FR-003"]))
        self.edit("spec.md", "- **FR-003**: It is no longer needed that:", "  Also:")
        found, changed, report = self.kept()
        self.assertEqual((found, changed), ([], ["FR-002"]))
        self.assertTrue(report.changed[0].was[1].startswith("The report MUST"))

    def test_fewer_musts(self):
        self.edit("spec.md", "and the fee MUST NOT go below zero", "and the fee should not go below zero")
        self.assertEqual(self.kept()[0], [("refusal", "FR-002")])
        lost = re.search(r"a yes to (Q-\w+)", self.check().reason)[1]
        found, changed, report = self.kept(story=self.story(decisions={lost: "yes"}))
        self.assertEqual((found, changed, report.changed[0].allowed), ([], ["FR-002"], True))
        self.edit("spec.md", "and the fee should not go below zero", "and the fee may be anything")  # that wasn't what was allowed
        found, _, report = self.kept(story=self.story(decisions={lost: "yes"}))
        self.assertEqual(found, [("question", "FR-002")])
        self.assertIn("You decided before: yes (about the same", report.reason)

    def scenario(self, number):
        text = (self.repo / SPEC / "spec.md").read_text()
        start = text.index(f"{number}. **Given**")
        return text[start:text.index("\n", text.index("asserts it", start)) + 1]

    def ask_about(self, item, question):
        """Puts a question behind an item, commits it and gives the question's id."""
        self.edit("spec.md", item, f"{item.rstrip()} [NEEDS CLARIFICATION: {question}]\n")
        self.commit()
        return next(q.id for q in self.check().questions if q.text == question)

    def test_an_answer_that_lets_an_item_go(self):
        """The owner has said so once, but only the owner knows whether this is what was meant: yes, or what to do instead."""
        decisions = {self.ask_about(FR3, "should FR-003 go?"): "Drop it."}
        self.assertIn("Make FR-003 say so, or drop it if that was the decision, and remove the marker.", self.check(story=self.story(decisions=decisions)).reason)
        self.edit("spec.md", " [NEEDS CLARIFICATION: should FR-003 go?]", "")
        self.remove_fr3()
        found, _, report = self.kept(story=self.story(decisions=decisions))
        lost = report.questions[0].id
        self.assertEqual((found, report.result), ([("question", "FR-003")], "needs_person"))
        self.assertIn(f"- {lost}: may FR-003 go? Answer \"yes\", or \"no,\" and what to do instead. You decided before: Drop it (about \"should FR-003 go?\"). Before: \"The report", report.reason)
        for said, result in (("yes", "accepted"), ("No, list them by name", "rejected")):
            self.assertEqual(self.check(story=self.story(decisions={**decisions, lost: said})).result, result)

    def test_an_answer_that_asks_for_less(self):
        """The rule says put it back and the answer says otherwise, so an agent alone would never get out of it."""
        item = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        decisions = {self.ask_about(item, "may he pay more?"): "yes, as a credit"}
        self.edit("spec.md", "and the fee MUST NOT go below zero. [NEEDS CLARIFICATION: may he pay more?]", "below zero too, as a credit.")
        found, _, report = self.kept(story=self.story(decisions=decisions))
        self.assertEqual((found, report.result), ([("question", "FR-002")], "needs_person"))
        self.assertRegex(report.of("question")[0].message, "may FR-002 promise less.*as a credit.*Before: .*MUST NOT.* Now: .*as a credit")
        self.assertEqual(self.check(story=self.story(decisions={**decisions, report.questions[0].id: "yes"})).result, "accepted")

    def test_an_answer_that_is_neither_yes_nor_no(self):
        """`Drop it` must not put the requirement back, and `yes we need it` must not let it go."""
        self.remove_fr3()
        lost = re.search(r"a yes to (Q-\w+)", self.check().reason)[1]
        for said in ("ok, drop it", "Drop it.", "no longer needed", "yes we need it", "sure", "no-one reads it", "No. 3 may go", "yes/no", "yes?"):
            found, _, report = self.kept(story=self.story(decisions={lost: said}))
            self.assertEqual((found, report.result, len(report.questions)), ([("question", "FR-003")], "needs_person", 1), said)
            self.assertIn(f"{lost}: may FR-003 go? Answer \"yes\", or \"no,\" and what to do instead. You wrote: {said.rstrip('.')}. It has to begin with", report.reason)
        report = self.check(story=self.story(decisions={lost: "yes, but name who owes most"}))
        self.assertEqual(report.result, "accepted")
        self.assertIn("as the owner allowed: yes, but name who owes most", report.of("note")[0].message)

    def test_an_answer_about_a_whole_story(self):
        story = re.search(r"(?s)### User Story 3.*?(?=\n## )", (self.repo / SPEC / "spec.md").read_text())[0]
        self.edit("spec.md", story, story.replace("**Acceptance Scenarios**:", "[NEEDS CLARIFICATION: is this story needed?]\n\n**Acceptance Scenarios**:"))
        self.commit()
        asked = self.check().questions[0]
        self.assertEqual((asked.key, asked.text), ("US3", "is this story needed?"))
        text = (self.repo / SPEC / "spec.md").read_text()
        self.write(f"{SPEC}/spec.md", text.replace(re.search(r"(?s)### User Story 3.*?(?=\n## )", text)[0], ""))
        found = self.kept(story=self.story(decisions={asked.id: "No, leave it out."}))[0]
        self.assertEqual({level for level, _ in found}, {"question"})

    def test_the_owner_sees_all_that_a_yes_would_let_go(self):
        long = "The desk is told, " * 60
        self.edit("spec.md", "and the fee MUST NOT go below zero.", f"and {long}and the fee MUST NOT go below zero.")
        self.commit()
        self.edit("spec.md", f"and {long}and the fee MUST NOT go below zero.", f"and {long}in cash, and the fee MUST NOT go below zero.")
        decisions = {self.ask_about((self.repo / SPEC / "spec.md").read_text().split("- **FR-002**")[1].split("\n")[0], "in cash?"): "any way"}
        self.edit("spec.md", "in cash, and the fee MUST NOT go below zero. [NEEDS CLARIFICATION: in cash?]", "and that is all.")
        message = self.check(story=self.story(decisions=decisions)).of("question")[0].message
        before, now = message.split(" Now: ")
        self.assertEqual((before.count("MUST NOT go below zero"), before.count("in cash"), "MUST NOT" in now, now.endswith('that is all."')), (3, 2, False, True))

    def test_a_yes_holds_for_what_was_shown_and_no_more(self):
        softer = "- **FR-002**: A payment MUST lower the fee.\n"
        text = (self.repo / SPEC / "spec.md").read_text()
        old = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        self.edit("spec.md", old, softer)
        yes = {re.search(r"a yes to (Q-\w+)", self.check().reason)[1]: "yes"}
        self.commit()
        self.edit("spec.md", softer, softer.replace("lower the fee", "lower the fee at once"))  # compared with what was allowed, not with the first
        found, changed, report = self.kept(story=self.story(decisions=yes))
        self.assertEqual((found, changed, len(report.changed[0].was), report.changed[0].allowed), ([], ["FR-002"], 1, False))
        self.edit("spec.md", "lower the fee at once", "lower the fee, and it MUST be one euro or more")
        self.commit()
        self.write(f"{SPEC}/spec.md", text.replace(old, softer))  # the very words that a yes once allowed, but this is another loss
        self.assertEqual(self.kept(story=self.story(decisions=yes))[0], [("refusal", "FR-002")])

    def test_a_number_that_the_owner_has_set_free(self):
        last = self.scenario(2)
        self.edit("spec.md", FR3, "")
        self.edit("spec.md", last, "")
        yes = dict.fromkeys(re.findall(r"a yes to (Q-\w+)", self.check().reason), "yes")
        self.commit()
        self.edit("spec.md", "## Success Criteria", "- **FR-003**: Members MUST be told by letter.\n\n## Success Criteria")
        self.edit("spec.md", self.scenario(1), self.scenario(1) + "2. **Given** a lost book, **When** it is reported, **Then** it is listed, and a committed test asserts it.\n")
        self.assertEqual(self.kept(story=self.story(decisions=yes))[:2], ([("note", "US1-S2"), ("note", "FR-003")], []))

    def test_an_answered_loss_that_was_made_good(self):
        """The answer keeps its question, or nobody could tell later what the no was about."""
        self.remove_fr3()
        lost = re.search(r"a yes to (Q-\w+)", self.check().reason)[1]
        self.commit()
        git(self.repo, "checkout", "-q", "main", "--", SPEC)
        self.edit("spec.md", "pay a small fee", "pay a fee")
        found, _, report = self.kept(story=self.story(decisions={lost: "no, never without asking"}))
        self.assertEqual((found, report.result, [q.id for q in report.questions]), ([], "accepted", [lost]))
        self.assertNotIn("no question about this spec", str(report.findings))

    def test_a_no_to_a_loss_that_only_the_judge_saw(self):
        self.edit("spec.md", "The report MUST list open fees only", "The report MUST list fees")
        (change,) = self.check().changed
        found, _, report = self.kept(story=self.story(decisions={change.id: "no, open fees only"}))
        self.assertEqual(found, [("refusal", "FR-003")])
        self.assertIn("FR-003 promises less than in", report.reason)
        self.assertIn("The owner decided: no, open fees only.\n   Fix: Put it back, changed only as the owner said.", report.reason)

    def test_both_sides_of_a_merge_add_the_same_number(self):
        """What came with the base was never in the branch's own commits, so those didn't reword it. Only the merge can lose something."""
        ours, theirs = ("- **FR-004**: The desk MUST get a receipt.\n", "- **FR-004**: The desk MUST be told each evening.\n")
        end = "\n## Success Criteria"
        self.edit("spec.md", end, ours + end)
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("spec.md", end, theirs + end)
        self.commit()
        git(self.repo, "checkout", "-q", "-")
        good = (self.repo / SPEC / "spec.md").read_text()
        for merged, lost in ((theirs + ours.replace("FR-004", "FR-005"), None), (ours + theirs.replace("FR-004", "FR-005"), None), (ours, "told each"), (theirs, "a receipt")):
            with self.subTest(merged):
                git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "main")
                self.write(f"{SPEC}/spec.md", good.replace(ours, merged))
                self.commit()
                found, changed, report = self.kept()
                self.assertEqual((len(found), changed), (0 if lost is None else 1, []), report.reason)
                self.assertIn(lost or "", report.reason or "")
                git(self.repo, "reset", "-q", "--hard", "HEAD~")

    def test_both_sides_of_a_merge_reword_the_same_requirement(self):
        """However the merge settles it, FR-001 is there, and nobody took it out. All that it ever said is shown, the base's words too."""
        ours, theirs = FR1.replace("The fee", "The late fee"), FR1.replace("due day", "due day, holidays too")
        both = ours.replace("due day", "due day, holidays too")
        self.edit("spec.md", FR1, ours)
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("spec.md", FR1, theirs)
        self.edit("spec.md", "it is 40 cents", "it is 0.40 euros")  # that is the base's doing, so the branch has nothing to tell about it
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        good = (self.repo / SPEC / "spec.md").read_text().replace("it is 40 cents", "it is 0.40 euros")
        for how in ("merge", "squash"):
            for merged, was in ((both, [FR1, ours, theirs]), (ours, [FR1, theirs]), (theirs, [FR1, ours])):
                with self.subTest(how, merged=merged):
                    git(self.repo, "merge", "-q", "-X", "ours", *(["--squash"] if how == "squash" else ["--no-commit"]), "main")
                    self.write(f"{SPEC}/spec.md", good.replace(ours, merged))
                    self.commit()
                    self.edit("spec.md", "Nobody at the desk works", "Nobody at the desk ever works")  # and the work goes on
                    self.commit()
                    found, changed, report = self.kept()
                    self.assertEqual((found, sorted(changed)), ([], ["FR-001", "SC-001"] + ["US1-S1"] * (how == "squash")))
                    if how == "merge":
                        words = next(c.was for c in report.changed if c.key == "FR-001")
                        self.assertEqual({*words}, {text[14:].strip() for text in was})
                    git(self.repo, "reset", "-q", "--hard", "HEAD~2")

    def test_a_branch_goes_on_after_it_was_merged_as_one_commit(self):
        """What the branch made in two steps is in the base now, as one commit that the branch doesn't know. It is one requirement all the same."""
        end, text = "\n## Success Criteria", "- **FR-004**: The desk MUST get a receipt for each fee, and the member MUST get one too.\n"
        for old, new in ((end, text.replace("receipt", "slip") + end), ("slip", "receipt")):
            self.edit("spec.md", old, new)
            self.commit()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--squash", "work")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.assertEqual(self.kept()[:2], ([], ["FR-004"]))
        self.edit("spec.md", text, "")
        self.commit()
        found, _, report = self.kept()
        self.assertEqual(found, [("refusal", "FR-004")])
        yes = {re.search(r"a yes to (Q-\w+)", report.reason)[1]: "yes"}
        self.assertEqual(self.kept(story=self.story(decisions=yes))[0], [("note", "FR-004")])

    def test_what_came_with_the_base_is_reworded_before_the_merge(self):
        """The branch took the base's changes over as one commit, so git doesn't know it."""
        end, text = "\n## Success Criteria", "- **FR-004**: The desk MUST get a receipt for each fee that is paid.\n"
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("spec.md", end, text + end)
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        git(self.repo, "merge", "-q", "--squash", "main")
        self.commit()
        self.edit("spec.md", "for each fee that is paid", "for each paid fee, at once")
        self.commit()
        git(self.repo, "merge", "-q", "--no-edit", "-X", "ours", "main")
        self.assertEqual(self.kept()[:2], ([], ["FR-004"]))

    def test_two_clones_of_the_branch_reword_the_same_requirement(self):
        ours, theirs = FR1.replace("The fee", "The late fee"), FR1.replace("due day", "due day, holidays too")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "checkout", "-q", "-b", "other")
        self.edit("spec.md", FR1, theirs)
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.edit("spec.md", FR1, ours)
        self.commit()
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "other")
        self.edit("spec.md", ours, ours.replace("due day", "due day, holidays too"))
        self.commit()
        found, changed, report = self.kept()
        self.assertEqual((found, changed, len(report.changed[0].was)), ([], ["FR-001"], 3))

    def test_what_the_base_brings_makes_no_loss_good(self):
        """The branch has lost US1-S2, and gets another one from the base: as one commit and then with a merge, or only with that."""
        two = self.scenario(2)
        other = "2. **Given** a book back on the due day, **When** the fee is worked out, **Then** nothing is due, and a committed test asserts it.\n"
        self.edit("spec.md", two, "")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("spec.md", two, two + other.replace("2. ", "3. ", 1))
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        gone = (self.repo / SPEC / "spec.md").read_text()
        for ways in (["--squash", "--no-commit"], ["--no-commit"]):
            with self.subTest(ways):
                git(self.repo, "checkout", "-q", "-B", "take", "work")
                for how in ways:
                    git(self.repo, "merge", "-q", "-X", "ours", how, "main")
                    self.write(f"{SPEC}/spec.md", gone.replace("asserts it.\n\n### User Story 2", "asserts it.\n" + other + "\n### User Story 2"))
                    self.commit()
                self.assertEqual(self.kept(head="take")[0], [("refusal", "US1-S2")])

    def on_main(self, *edits):
        """The base goes on, also with nothing but a file elsewhere."""
        git(self.repo, "checkout", "-q", "main")
        for old, new in edits:
            self.edit("spec.md", old, new)
        self.write("NEWS.md", f"{len(git(self.repo, 'rev-list', 'main').split())}\n")
        self.commit()
        git(self.repo, "checkout", "-q", "work")

    def both(self, **options):
        """In the working folder and as a merge with the base."""
        here, there = self.kept(**options)[:2], self.kept(head="work", **options)[:2]
        self.assertEqual(here, there)
        return here

    def test_a_merge_that_leaves_out_what_the_base_has(self):
        """It is the same loss after the base has gone on, although git then lists that merge no more."""
        end, text = "\n## Success Criteria", "- **FR-004**: The desk MUST get a receipt for each fee that is paid.\n"
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        self.on_main((end, text + end))
        git(self.repo, "merge", "-q", "--no-commit", "main")
        self.edit("spec.md", text, "")
        self.assertEqual(self.kept()[0], [("refusal", "FR-004")], "before the merge is committed")
        self.commit()
        self.assertEqual(self.both()[0], [("refusal", "FR-004")])
        self.on_main()
        self.assertEqual(self.both()[0], [("refusal", "FR-004")])

    def test_what_the_base_takes_back_is_not_the_branchs_doing(self):
        """The base's owner drops or softens what the branch has reworded, or has added and merged as one commit."""
        end, text = "\n## Success Criteria", "- **FR-004**: The desk MUST get a receipt for each fee, and the member MUST get one too.\n"
        self.edit("spec.md", end, text + end)
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--squash", "work")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.edit("spec.md", "and the member MUST", "and each member MUST")
        self.edit("spec.md", "The report MUST list open", "The report MUST show open")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        self.on_main((", and the member MUST get one too", ""), (FR3, ""))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "main")
        self.edit("spec.md", ", and each member MUST get one too", "")
        self.edit("spec.md", FR3.replace("list open", "show open"), "")
        self.assertEqual(self.kept()[0], [], "before the merge is committed")
        self.commit()
        self.assertEqual(self.both()[0], [])
        self.on_main((text.replace(", and the member MUST get one too", ""), ""))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.both()[0], [])

    def test_the_base_gives_the_spec_folder_another_name(self):
        self.edit("spec.md", FR1, FR1.replace("The fee", "The late fee"))
        self.edit("spec.md", FR3, "")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual(self.both(), ([("refusal", "FR-003")], ["FR-001"]))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.both(), ([("refusal", "FR-003")], ["FR-001"]))

    def test_the_branch_and_the_base_have_merged_each_other(self):
        """Each before it saw the other's merge. What the base dropped before that is not the branch's loss."""
        self.edit("spec.md", FR1, FR1.replace("The fee", "The late fee"))
        self.commit()
        self.on_main((FR3, ""))
        git(self.repo, "branch", "seen", "main")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--no-edit", "work")
        git(self.repo, "checkout", "-q", "work")
        git(self.repo, "merge", "-q", "--no-edit", "seen")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        self.assertEqual((self.kept()[0], self.kept(head="work")[:2]), ([], ([], [])))
        self.edit("spec.md", self.scenario(2), "")
        self.commit()
        self.assertEqual((self.kept()[0], self.kept(head="work")[0]), ([("refusal", "US1-S2")],) * 2)

    def test_a_requirement_that_is_lost_in_another_spec(self):
        """The story names one spec. FR-003 moves to another, which is then as it was on main again."""
        other = "specs/011-book-loans"
        story = self.story(files=[f"{SPEC}/spec.md"])
        loans = (self.repo / other / "spec.md").read_text()
        self.remove_fr3()
        self.write(f"{other}/spec.md", loans.replace("\n## Work Graph", FR3.replace("FR-003", "FR-009") + "\n## Work Graph"))
        self.commit()
        self.assertEqual(self.kept(story=story)[0], [])
        self.write(f"{other}/spec.md", loans)
        self.commit()
        self.assertEqual(self.both(story=story)[0], [("refusal", "FR-003")])

    def test_two_requirements_in_one_sentence(self):
        """They go on together, also when a word of that sentence changes later."""
        two = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        both = FR1.rstrip() + " " + two[14:]
        self.edit("spec.md", FR1 + two, both)
        self.edit("spec.md", "implements: [FR-002]", "implements: [FR-001]")
        self.commit()
        self.assertEqual(self.kept()[:2], ([], ["FR-001"]))
        self.edit("spec.md", "A payment MUST lower", "Each payment MUST lower")
        self.commit()
        found, changed, report = self.kept()
        self.assertEqual((found, changed, report.changed[0].was[:2]), ([], ["FR-001"], (FR1[14:].strip(), two[14:].strip())))
        self.edit("spec.md", re.search(r"(?<=- \*\*FR-001\*\*: ).*", (self.repo / SPEC / "spec.md").read_text())[0], "The fee MUST be fair.")
        report = self.check()
        self.assertIn(f'That yes would also let go: "{FR1[14:].strip()}"', report.reason)
        (lost,) = re.findall(r"a yes to (Q-\w+)", report.reason)  # one sentence, one question
        self.assertEqual(self.check(story=self.story(decisions={lost: "yes"})).result, "accepted")

    def test_an_answer_counts_where_its_question_goes(self):
        """The scenario goes with its requirement, so one visit to the owner is enough. A later loss has nothing to do with that answer."""
        decisions = {self.ask_about(FR3, "should FR-003 go?"): "Drop the report."}
        story = re.search(r"(?s)### User Story 3.*?(?=\n## )", (self.repo / SPEC / "spec.md").read_text())[0]
        self.edit("spec.md", " [NEEDS CLARIFICATION: should FR-003 go?]", "")
        self.remove_fr3()
        self.edit("spec.md", story, "")
        found, _, report = self.kept(story=self.story(decisions=decisions))
        self.assertEqual(found, [("question", "US3-S1"), ("question", "FR-003")])
        self.assertEqual(report.reason.count("You decided before: Drop the report"), 2)
        self.commit()
        self.edit("spec.md", self.scenario(2), "")
        self.assertEqual(self.kept(story=self.story(decisions=decisions))[0], [("refusal", "US1-S2"), ("question", "US3-S1"), ("question", "FR-003")])

    def test_an_answer_whose_marker_goes_after_the_loss(self):
        """The agent has written the answer in but forgot the marker, and takes it out as it is told to."""
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n[NEEDS CLARIFICATION: may a fee go below zero?]\n")
        self.commit()
        story = self.story(decisions={self.check().questions[0].id: "yes, that is a credit"})
        self.edit("spec.md", ", and the fee MUST NOT go below zero", "")
        self.commit()
        self.assertEqual(self.kept(story=story)[0], [("refusal", "FR-002")])
        self.edit("plan.md", "[NEEDS CLARIFICATION: may a fee go below zero?]", "A fee may go below zero.")
        self.assertEqual(self.kept(story=story)[0], [("question", "FR-002")])
        self.commit()
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.assertEqual(self.kept(story=story)[0], [("question", "FR-002")])

    def test_a_yes_after_the_earlier_words_have_changed(self):
        """The base rewords it, or the branch's commits become one. The owner is asked once more and sees the earlier yes; nobody has to put it back."""
        self.edit("spec.md", FR3, FR3.replace("open fees", "unpaid fees"))
        self.commit()
        self.edit("spec.md", FR3.replace("open fees", "unpaid fees"), "")
        self.commit()
        story = self.story(decisions={re.search(r"a yes to (Q-\w+)", self.check().reason)[1]: "yes, drop it"})
        self.assertEqual(self.kept(story=story)[0], [("note", "FR-003")])
        git(self.repo, "checkout", "-q", "-b", "one")
        git(self.repo, "reset", "-q", "--soft", "main")
        self.commit()
        found, _, report = self.kept(story=story)
        self.assertEqual(found, [("question", "FR-003")])
        self.assertIn("You decided before: yes, drop it (about FR-003 in other words)", report.of("question")[0].message)
        git(self.repo, "checkout", "-q", "work")
        self.on_main((FR3, FR3.replace("one per line", "one on each line")))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "main")
        self.write(f"{SPEC}/spec.md", git(self.repo, "show", f"work:{SPEC}/spec.md") + "\n")
        self.commit()
        found, _, report = self.kept(story=story)
        self.assertEqual(found, [("question", "FR-003")])
        self.assertIn("You decided before: yes, drop it (about the same, but the base has changed it since)", report.of("question")[0].message)

    def test_a_yes_counts_once(self):
        """The requirement came back, so letting it go again is a new question."""
        self.edit("spec.md", FR3, "")
        self.commit()
        yes = {re.search(r"a yes to (Q-\w+)", self.check().reason)[1]: "yes"}
        self.edit("spec.md", "## Success Criteria", FR3 + "\n## Success Criteria")
        self.commit()
        self.assertEqual(self.kept(story=self.story(decisions=yes))[:2], ([], []))
        self.edit("spec.md", FR3, "")
        found, _, report = self.kept(story=self.story(decisions=yes))
        self.assertEqual(found, [("refusal", "FR-003")])
        yes[re.search(r"a yes to (Q-\w+)", report.reason)[1]] = "yes"
        self.assertEqual(self.kept(story=self.story(decisions=yes))[0], [("note", "FR-003")])

    def test_other_words_after_a_no(self):
        self.edit("spec.md", FR3, "")
        self.commit()
        no = self.story(decisions={re.search(r"a yes to (Q-\w+)", self.check().reason)[1]: "no, the report stays"})
        for words, level in (("The report MUST list open fees only, one on each line, as `library/report.py:4` does for late books today.", "note"),
                             ("The desk MUST see a clock on the wall.", "note")):
            with self.subTest(words):
                self.edit("spec.md", "## Success Criteria", f"- **FR-003**: {words}\n\n## Success Criteria")
                found, _, report = self.kept(story=no)
                self.assertEqual(found, [(level, "FR-003")])
                self.assertIn("The owner decided: no, the report stays", report.findings[0].message)
                git(self.repo, "checkout", "-q", ".")

    def test_an_open_question_that_moves_to_another_spec(self):
        self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\n{ASK}\n")
        self.commit()
        story, asked = self.story(files=[f"{SPEC}/spec.md"]), self.check().questions[0].id
        self.edit("plan.md", f"{ASK}\n", "")
        plan = "specs/011-book-loans/plan.md"
        self.write(plan, (self.repo / plan).read_text() + f"\n{ASK}\n")
        report = self.check(story=story)
        self.assertEqual((report.result, [(q.id, q.path) for q in report.questions]), ("needs_person", [(asked, plan)]))

    def test_a_question_that_the_base_has_settled_itself(self):
        plain = "# Plan: late fees\n"
        git(self.repo, "checkout", "-q", "main")
        self.edit("plan.md", plain, f"{plain}\n{ASK}\n")
        self.commit()
        git(self.repo, "checkout", "-q", "-B", "work")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("plan.md", f"{plain}\n{ASK}\n", f"{plain}\n30 days.\n")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual((len(self.check().questions), len(self.check(head="work").questions)), (1, 0))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual((len(self.check().questions), len(self.check(head="work").questions)), (0, 0))

    def test_a_question_that_a_merge_keeps(self):
        """The base has dropped the requirement with its question, and the branch keeps both. From then on it is the branch's own question."""
        asked = FR3.rstrip() + " [NEEDS CLARIFICATION: how many lines?]\n"
        git(self.repo, "checkout", "-q", "main")
        self.edit("spec.md", FR3, asked)
        self.commit()
        git(self.repo, "checkout", "-q", "-B", "work")
        self.edit("spec.md", "The report MUST list open", "The report MUST show open")
        self.commit()
        self.on_main((asked, ""))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "main")
        self.write(f"{SPEC}/spec.md", git(self.repo, "show", f"work:{SPEC}/spec.md") + "\n")
        self.commit()
        self.assertEqual(self.check(head="work").result, "needs_person")
        self.edit("spec.md", " [NEEDS CLARIFICATION: how many lines?]", "")
        self.commit()
        self.assertIn("(It was removed without an answer.)", self.check(head="work").reason)

    def test_a_new_folder_and_new_words_in_one_commit(self):
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        path = "specs/013-late-fees/spec.md"
        self.write(path, (self.repo / path).read_text().replace("MUST be 20 cents for each day", "MUST be 20 cents a day").replace(FR3, ""))
        self.commit()
        self.assertEqual(self.both(), ([("refusal", "FR-003")], ["FR-001"]))

    def test_a_join_that_is_undone(self):
        """Both are there again in their own words, so nothing of the joined sentence is lost."""
        two = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        self.edit("spec.md", FR1 + two, FR1.rstrip() + " " + two[14:])
        self.commit()
        git(self.repo, "revert", "--no-edit", "HEAD")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.assertEqual(self.kept()[0], [])
        self.edit("spec.md", ", and the fee MUST NOT go below zero", "")
        self.assertEqual(self.kept()[0], [("refusal", "FR-002")])

    def lose(self, item, key, **options):
        """Goes on, takes the item out in a commit of its own, and expects to be told."""
        self.assertEqual(self.kept(head="work", **options)[0], [], "before the loss")
        self.edit("spec.md", item, "")
        self.commit()
        self.assertEqual(self.both(**options)[0], [("refusal", key)])

    def test_the_branch_brings_back_what_the_base_has_dropped(self):
        """From then on it is the branch's own, so losing it again is a loss."""
        softer = "- **FR-002**: A payment MUST lower the fee by the amount paid.\n"
        harder = softer.replace(".", ", and the fee MUST NOT go below zero.")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        self.on_main((FR3, ""), (harder, softer))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.both(), ([], []))
        git(self.repo, "revert", "--no-edit", "main")
        self.assertEqual(self.both(), ([], ["FR-002"]))
        self.edit("spec.md", harder, softer)
        self.edit("spec.md", FR3, "")
        self.commit()
        self.assertEqual(self.both()[0], [("refusal", "FR-002"), ("refusal", "FR-003")])

    def test_two_that_change_places_in_two_commits(self):
        """In between, one has the other's number. Nothing is lost, and after that each is still watched."""
        one, two = FR1[14:], "A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        self.edit("spec.md", FR1, f"- **FR-001**: {two}")
        self.edit("spec.md", f"- **FR-002**: {two}", "")
        self.commit()
        self.assertEqual(self.kept()[0], [("refusal", "FR-001")])
        self.edit("spec.md", f"- **FR-001**: {two}", f"- **FR-001**: {two}- **FR-002**: {one}")
        self.commit()
        self.assertEqual(self.both(), ([], []))
        self.lose(f"- **FR-002**: {one}", "FR-002")

    def test_a_new_requirement_over_an_old_one_that_comes_back(self):
        """The usual repair: the old one gets its number again, and the new one the next free number."""
        new = "Members MUST get a reminder by mail, and it MUST name the book.\n"
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "branch", "start")
        for over, back in ((f"- **FR-003**: {new}", f"{FR3}- **FR-004**: {new}"), (f"- **FR-003**: {new}", f"- **FR-003**: {new}{FR3.replace('FR-003', 'FR-004')}")):
            for lost in back.splitlines(keepends=True):
                with self.subTest(back=back, lost=lost):
                    self.edit("spec.md", FR3, over)
                    self.commit()
                    self.assertEqual(self.both(), ([], ["FR-003"]))
                    self.edit("spec.md", over, back)
                    self.commit()
                    self.lose(lost, lost[4:10])
                    git(self.repo, "reset", "-q", "--hard", "start")

    def test_both_sides_add_a_requirement_in_like_words(self):
        """They are two, however alike they are and whatever numbers they get. A spec that is the base's in every word is never refused."""
        end = "\n## Success Criteria"
        ours = "- **FR-004**: The desk MUST print the list of late books every evening before it closes.\n"
        theirs = ours.replace("late books", "open fees").replace("closes", "closes, and it MUST be signed")
        self.edit("spec.md", end, ours + end)
        self.commit()
        self.on_main((end, theirs + end))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "main")
        self.write(f"{SPEC}/spec.md", git(self.repo, "show", f"work:{SPEC}/spec.md") + "\n")
        self.commit()
        self.assertEqual(self.both()[0], [("refusal", "FR-004")])
        self.on_main((theirs, theirs + ours.replace("FR-004", "FR-005")))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "theirs", "main")
        self.write(f"{SPEC}/spec.md", git(self.repo, "show", f"main:{SPEC}/spec.md") + "\n")
        self.commit()
        self.lose(theirs, "FR-004", story=self.story(files=[f"{SPEC}/spec.md"]))

    def test_a_loss_after_the_base_has_reworded_it(self):
        """The branch has merged the base's new words and then loses them. It stays a loss when the base goes on elsewhere."""
        self.on_main((FR3, FR3.replace("open fees", "unpaid fees")))
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "main")
        self.edit("spec.md", FR3.replace("open fees", "unpaid fees"), "")
        self.commit()
        for step in ("dropped", "the base goes on", "and is merged"):
            with self.subTest(step):
                self.assertEqual(self.both()[0], [("refusal", "FR-003")])
            self.on_main(("Nobody at the desk ", "Nobody at the desk ever ")) if step == "dropped" else git(self.repo, "merge", "-q", "--no-edit", "main")

    def test_the_base_rewords_what_a_merge_has_taken_from_it(self):
        """In that merge the branch's own words went, with a MUST that the base never had. What the base does later makes that no better."""
        more = FR1.replace("after the due day", "after the due day, and the desk MUST print it")
        self.edit("spec.md", FR1, more)
        self.commit()
        self.on_main((FR1, FR1.replace("The fee", "The late fee")))
        git(self.repo, "merge", "-q", "--no-commit", "-X", "theirs", "main")
        self.write(f"{SPEC}/spec.md", git(self.repo, "show", f"main:{SPEC}/spec.md") + "\n\nPaid at the desk.\n")
        self.commit()
        self.assertEqual(self.both()[0], [("refusal", "FR-001")])
        self.on_main(("The late fee MUST", "The late fee for a book MUST"))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.both()[0], [("refusal", "FR-001")])

    def test_a_copy_of_the_spec_hides_nothing(self):
        """The next spec often starts as a copy."""
        for document in ("spec.md", "plan.md", "tasks.md"):
            self.write(f"specs/013-fines/{document}", (self.repo / SPEC / document).read_text().replace("012-late-fees", "013-fines"))
        self.commit()
        self.edit("spec.md", "and the fee MUST NOT go below zero", "and the fee may go below zero")
        self.commit()
        self.assertEqual(self.both(story=self.story(files=[f"{SPEC}/spec.md"]))[0], [("refusal", "FR-002")])

    def test_the_base_moves_a_requirement_to_a_new_folder(self):
        """The branch loses it there, and the story names the old folder."""
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.write("specs/013-report/spec.md", "# Report\n\n## Requirements\n\n### Functional Requirements\n\n" + FR3)
        self.on_main((FR3, ""))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        story = self.story(files=[f"{SPEC}/spec.md"])
        self.assertEqual(self.both(story=story)[0], [])
        self.write("specs/013-report/spec.md", "# Report\n\n## Requirements\n\n### Functional Requirements\n")
        self.commit()
        self.assertEqual(self.both(story=story)[0], [("refusal", "FR-003")])

    def test_the_base_renames_the_folder_after_the_branch_has_renumbered(self):
        self.edit("spec.md", FR3, "- **FR-003**: Members MUST get a reminder by mail.\n")
        self.commit()
        self.edit("spec.md", "\n## Success Criteria", FR3.replace("FR-003", "FR-004") + "\n## Success Criteria")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual(self.both(), ([], []))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        self.assertEqual(self.both(), ([], []))

    def test_a_number_that_is_free_again_goes_to_something_else(self):
        """First a loss, then another item with that number: the loss stays. Who puts it back over the other one loses that."""
        payment = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        moved = FR3.replace("FR-003", "FR-002").replace("open fees", "unpaid fees")
        self.edit("spec.md", payment, "")
        self.commit()
        self.edit("spec.md", FR3, moved)
        self.commit()
        found, _, report = self.kept()
        self.assertEqual(found, [("refusal", "FR-002")])
        self.assertIn("FR-002 says something else now, so put this back under a free number.", report.reason)
        self.edit("spec.md", moved, payment)
        self.commit()
        found, _, report = self.kept()
        self.assertEqual((found, "unpaid fees" in report.reason), ([("refusal", "FR-002")], True))
        self.edit("spec.md", payment, payment + moved.replace("FR-002", "FR-003"))
        self.assertEqual(self.kept()[:2], ([], ["FR-003"]))

    def test_one_yes_after_the_same_loss_twice(self):
        """Lost, put back with a question as the text says, and dropped when the owner agreed."""
        self.edit("spec.md", FR3, "")
        self.commit()
        self.edit("spec.md", "\n## Success Criteria", FR3 + "\n## Success Criteria")
        decisions = {self.ask_about(FR3, "should FR-003 go? nobody reads it"): "yes, drop it"}
        self.edit("spec.md", FR3.rstrip() + " [NEEDS CLARIFICATION: should FR-003 go? nobody reads it]\n", "")
        self.commit()
        found, _, report = self.kept(story=self.story(decisions=decisions))
        self.assertEqual(found, [("question", "FR-003")])
        decisions[re.search(r"(Q-\w{12}):", report.reason)[1]] = "yes"
        self.assertEqual(self.kept(story=self.story(decisions=decisions))[0], [("note", "FR-003")])

    def test_after_a_yes_it_comes_back_in_two_forms(self):
        self.edit("spec.md", "pay a small fee", "pay a fee")
        self.edit("spec.md", FR3, "")
        self.commit()
        story = self.story(decisions={re.search(r"a yes to (Q-\w+)", self.check().reason)[1]: "yes"})
        other = FR3.replace("one per line", "one on each line")
        for old, new in (("\n## Success Criteria", other + "\n## Success Criteria"), (other, FR3), (FR3, other)):
            self.edit("spec.md", old, new)
            self.commit()
            self.assertEqual([level for level, _ in self.kept(story=story)[0] if level != "note"], [])
        self.edit("spec.md", other, "")
        self.assertIn(("refusal", "FR-003"), self.kept(story=story)[0])

    def test_a_refusal_shows_all_that_its_yes_would_do(self):
        self.edit("spec.md", "20 cents", "2 cents")
        self.commit()
        self.edit("spec.md", FR1.replace("20 cents", "2 cents"), "- **FR-001**: The fee is 1 cent.\n")
        (finding,) = [f for f in self.check().of("refusal") if f.rule == "kept_requirements"]
        for text in ("2 cents", "20 cents", 'It would let this stand: "The fee is 1 cent."'):
            self.assertIn(text, finding.message + finding.fix)

    def test_two_that_were_one_for_a_while(self):
        """Joined with "and", parted again, and then one goes while the other is joined with a third. They are still two."""
        payment = "- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.\n"
        joined = FR1.replace("due day.", "due day, and a payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.")
        self.edit("spec.md", "pay a small fee", "pay a fee")
        for old, new in ((FR1 + payment, joined), (joined, FR1 + payment)):
            self.edit("spec.md", old, new)
            self.commit()
            self.assertEqual(self.both()[0], [])
        self.edit("spec.md", FR1 + payment, FR1.replace("due day.", "due day; the report MUST list open fees only, one per line, as `library/report.py:4` does for late books today."))
        self.edit("spec.md", FR3, "")
        self.commit()
        self.assertEqual(self.both()[0], [("refusal", "FR-002")])

    def test_another_item_with_that_number_while_the_base_renames_the_folder(self):
        """In the new folder all is new, but the other item is the branch's own and was never FR-003."""
        self.edit("spec.md", FR3, "")
        self.commit()
        self.edit("spec.md", "\n## Success Criteria", "- **FR-003**: Members MUST get a reminder by mail, and it MUST name the book.\n\n## Success Criteria")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual(self.both(), ([("refusal", "FR-003")], []))

    def test_an_answer_long_ago_is_no_reason(self):
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n[NEEDS CLARIFICATION: files or a database?]\n")
        self.commit()
        decisions = {self.check().questions[0].id: "files"}
        two = self.scenario(2)
        self.edit("spec.md", two, "")
        self.assertEqual(self.kept(story=self.story(decisions=decisions))[0], [("refusal", "US1-S2")], "and none while its question stands")
        git(self.repo, "checkout", "-q", ".")
        self.edit("plan.md", "[NEEDS CLARIFICATION: files or a database?]", "In files.")
        self.commit()
        self.edit("spec.md", two, "")
        self.assertEqual(self.kept(story=self.story(decisions=decisions))[0], [("refusal", "US1-S2")])

    def test_the_last_of_two_answers_about_a_requirement(self):
        decisions = {}
        for asked, said in (("in cash?", "any way"), ("one per line?", "drop it all")):
            decisions[self.ask_about(FR3, asked)] = said
            self.edit("spec.md", f" [NEEDS CLARIFICATION: {asked}]", "")
            self.commit()
        self.remove_fr3()
        message = self.kept(story=self.story(decisions=decisions))[2].of("question")[0].message
        self.assertIn("You decided before: drop it all (about \"one per line?\"). Before", message)

    def test_every_wording_is_part_of_the_question(self):
        """A yes to the last wording is none to an earlier one that asked for more."""
        ids = []
        for middle in ("A payment MUST lower the fee.", "A payment MUST lower the fee, and nobody MUST wait for it."):
            git(self.repo, "checkout", "-q", "-B", "work", "main")
            for text in (middle, "A payment MUST lower it now.", "A payment MUST lower the fee at once."):
                self.write(f"{SPEC}/spec.md", re.sub(r"(?<=- \*\*FR-002\*\*: ).*", text, (self.repo / SPEC / "spec.md").read_text()))
                self.commit()
            ids.append(re.search(r"a yes to (Q-\w+)", self.check().reason)[1])
        self.assertNotEqual(*ids)

    def test_a_number_that_another_item_had_before(self):
        """US1-S2 is reworded, moves down, and then goes: the yes is about its words, whatever numbers there were."""
        self.edit("spec.md", "a book that is not late", "a book that is back in time")
        self.commit()
        self.edit("spec.md", "1. **Given**", "1. **Given** a lost book, **When** it is reported, **Then** it is in the list, and a committed test asserts it.\n2. **Given**")
        self.commit()
        text = (self.repo / SPEC / "spec.md").read_text()
        start = text.rindex("2. **Given**", 0, text.index("back in time"))
        last = text[start:text.index("asserts it.\n", start) + 12]
        decisions = {self.ask_about(last, "should this one go?"): "yes"}
        self.edit("spec.md", last.rstrip() + " [NEEDS CLARIFICATION: should this one go?]\n", "")
        found, _, report = self.kept(story=self.story(decisions=decisions))
        self.assertEqual([level for level, _ in found], ["question"])
        self.assertIn("back in time", report.questions[0].text)
        found, changed, _ = self.kept(story=self.story(decisions={**decisions, report.questions[0].id: "yes"}))
        self.assertEqual(([level for level, _ in found], changed), (["note"], []))

    def test_one_goes_and_the_next_moves_up_with_new_words(self):
        """Both in one commit, as the owner decided. The second isn't gone."""
        one, two = self.scenario(1), self.scenario(2)
        decisions = {self.ask_about(one, "should this one go?"): "yes", self.ask_about(two, "zero, or nothing at all?"): "nothing at all"}
        text = (self.repo / SPEC / "spec.md").read_text()
        start, end = text.index("1. **Given**"), text.index("[NEEDS CLARIFICATION: zero, or nothing at all?]\n")
        self.write(f"{SPEC}/spec.md", text[:start] + two.replace("2. ", "1. ", 1).replace("it is zero", "nothing is shown") + text[end + 48:])
        found, changed, report = self.kept(story=self.story(decisions=decisions))
        self.assertEqual((found, changed), ([("question", "US1-S1")], ["US1-S1"]))
        self.assertIn("nothing is shown", report.changed[0].now)

    def test_a_loss_beside_a_new_item(self):
        """A new requirement that isn't nearly the same doesn't pass for the one that is gone."""
        self.edit("spec.md", FR3, "- **FR-004**: The report MUST list all books that are lent.\n")
        self.assertEqual(self.kept()[0], [("refusal", "FR-003")])

    def test_nearly_the_same_words_as_something_else(self):
        """A criterion isn't a requirement, and another spec's requirement isn't this one's."""
        nearly = FR3.replace("late books", "all books")
        self.edit("spec.md", FR3, "")
        self.edit("spec.md", "- **SC-001**", nearly.replace("FR-003", "SC-002") + "- **SC-001**")
        self.write("specs/013-report/spec.md", "# Report\n\n## Requirements\n\n" + nearly)
        self.assertEqual(self.kept()[0], [("refusal", "FR-003")])

    def test_a_list_that_only_names_requirements(self):
        """Refused, because it looks like one. Taking it out again loses nothing."""
        for line in ("- FR-001: User Story 1", "### FR-001: why 20 cents"):
            with self.subTest(line):
                self.setUp()
                self.edit("spec.md", "## Success Criteria", line + "\n\n## Success Criteria")
                self.assertEqual([f.rule for f in self.check().of("refusal")], ["stories"])
                self.commit()
                self.edit("spec.md", line + "\n", "")
                self.assertEqual(self.check().result, "accepted")

    def test_a_split_requirement_is_told_what_to_do(self):
        self.edit("spec.md", ", and the fee MUST NOT go below zero.", ".\n- **FR-004**: The fee MUST NOT go below zero.")
        self.edit("spec.md", "implements: [FR-002]", "implements: [FR-002, FR-004]")
        self.assertEqual(self.kept()[:2], ([], []))  # each word is still there
        self.edit("spec.md", "The fee MUST NOT go below zero.", "It MUST NOT go below zero.")
        self.assertIn("If you split it, keep the whole sentence under FR-002.", self.check().reason)

    def test_a_scenario_in_another_form_is_kept_too(self):
        one, two = self.scenario(1), self.scenario(2)
        for marker, first, second in (("**Acceptance Scenarios:**", "1. ", "2. "), ("#### Acceptance Scenarios", "1. ", "2. "), ("**Acceptance scenarios**:", "1. ", "2. "),
                                      ("Acceptance Scenarios:", "1. ", "2. "), ("**Acceptance Scenarios**:", "1) ", "2) "), ("**Acceptance Scenarios**:", "- ", "- "),
                                      ("**Acceptance Scenarios**:", "  1. ", "  2. "), ("**Acceptance Scenarios**:", "1. ", "- "),
                                      ("**Acceptance Scenarios**:\n\nThese hold:", "1. ", "2. "), ("**Acceptance Scenarios**:", "", "\n")):
            with self.subTest(marker=marker, first=first):
                self.setUp()
                self.edit("spec.md", "**Acceptance Scenarios**:", marker)
                self.edit("spec.md", one, first + one[3:])
                self.edit("spec.md", two, f"{second}{two[3:]}\n{second.replace('2', '3')}**Given** a lost book, **When** it is reported, **Then** it is in the list.")
                self.assertEqual(self.check().result, "rejected")
                self.commit()
                git(self.repo, "checkout", "-q", "main", "--", SPEC)
                self.edit("spec.md", "pay a small fee", "pay a fee")
                self.assertEqual(self.kept()[:2], ([("refusal", "US1-S3")], []))

    def test_what_only_speaks_of_an_item_is_prose(self):
        for line in ("- FR-012 of 011-book-loans already covers reminders.", "| FR-019 | 011-book-loans |", "- **FR-001/FR-002**: both are built first.", "1. FR-001 comes first.",
                     "FR-002 and FR-009 MUST agree.", "```foo``` is only code.", "### User Story map", "### Story of the desk", "### What US1 to US3 share"):
            with self.subTest(line):
                self.setUp()
                self.edit("spec.md", "## Work Graph", f"{line}\n\n## Work Graph")
                self.assertEqual(self.check().result, "accepted")
                self.commit()
                self.edit("spec.md", line, "Said differently.")
                self.assertEqual(self.kept()[:2], ([], []))

    def test_a_second_section_is_not_passed_over(self):
        record = (self.repo / SPEC / "plan.md").read_text().partition("## Refinement Record")[2]
        for path, text, rule in (("plan.md", "\n## Refinement Record, second pass" + record, "refinement_record"),
                                 ("spec.md", "\n## The work-graph, again\n\n```yaml\nUS9: {depends_on: [], implements: [FR-999]}\n```\n", "workgraph")):
            with self.subTest(path):
                self.setUp()
                self.write(f"{SPEC}/{path}", (self.repo / SPEC / path).read_text() + text)
                self.assertIn(rule, [f.rule for f in self.check().of("refusal")])

    def test_a_story_in_another_form_is_not_passed_over(self):
        for line in ("### **User Story 4 - More (Priority: P1)**", "### Story 4 - More", "### US4 - More", " ### User Story 4 - More (Priority: P1)",
                     "#### User-Story 4", "###User Story 4 - More (Priority: P1)", "User Story 4 - More (Priority: P1)\n---", "### US 4 - More",
                     "### Optional User Story 4 - More (Priority: P1)", "### More (User Story 4)"):
            with self.subTest(line):
                self.setUp()
                self.edit("spec.md", "## Requirements", line + "\n\nMore.\n\n## Requirements")
                self.assertEqual(self.rows(self.check(), "stories"), [("stories", "refusal", "spec.md:38", "US4")])

    def test_moved_to_another_spec(self):
        self.remove_fr3()
        self.write("specs/013-report/spec.md", f"# Report\n\n## Requirements\n\n{FR3}")
        self.assertEqual(self.kept()[0], [])

    def test_the_same_words_elsewhere_all_along_keep_nothing(self):
        self.write("specs/013-report/spec.md", f"# Report\n\n## Requirements\n\n{FR3}")
        self.commit()
        git(self.repo, "branch", "-f", "main")
        self.edit("/specs/013-report/spec.md", "# Report", "# The report")
        self.remove_fr3()
        self.assertEqual(self.kept()[0], [("refusal", "FR-003")])

    def test_a_removed_spec(self):
        git(self.repo, "rm", "-rq", SPEC)
        found, _, report = self.kept()
        self.assertEqual((len(found), report.result, report.specs), (8, "rejected", []))
        git(self.repo, "checkout", "-q", "HEAD", "--", ".")
        git(self.repo, "mv", SPEC, "specs/013-late-fees")
        self.assertEqual(self.kept()[0], [])

    def new_spec(self):
        """A spec that only the branch has: first a template, then written. Returns the commit of the template."""
        text = (self.repo / SPEC / "spec.md").read_text()
        self.write("specs/013-fines/spec.md", "# Fines\n")
        self.assertIn("kept_requirements", self.check("specs/013-fines").not_applicable)
        first = self.commit()
        self.write("specs/013-fines/spec.md", text)
        for name in ("plan.md", "tasks.md"):
            self.write(f"specs/013-fines/{name}", (self.repo / SPEC / name).read_text())
        self.commit()
        return first

    def test_a_new_spec_is_compared_with_each_commit(self):
        first = self.new_spec()
        self.edit("/specs/013-fines/spec.md", FR3, "")
        self.commit()
        for options in ({}, {"head": "work"}):
            found, _, report = self.kept(**options)
            self.assertEqual((found, report.first_version), ([("refusal", "FR-003")], {"specs/013-fines": first}))

    def test_a_new_name_loses_nothing(self):
        self.new_spec()
        self.edit("/specs/013-fines/spec.md", "The fee MUST be 20 cents", f"{ASK} The fee MUST be 20 cents")
        self.commit()
        git(self.repo, "mv", "specs/013-fines", "specs/014-fines")
        self.edit("/specs/014-fines/spec.md", f"{ASK} The fee MUST be 20 cents", "The fee MUST be 20 cents")
        self.edit("/specs/014-fines/spec.md", FR3, "")
        plan = (self.repo / "specs/014-fines/plan.md").read_text()
        self.write("specs/014-fines/plan.md", plan[:plan.index("## Refinement Record")])
        self.commit()
        report = self.check()
        self.assertEqual((report.specs, [q.text for q in report.questions]), (["specs/014-fines"], ["30 or 60 days?"]))
        self.assertLessEqual({("kept_requirements", "FR-003"), ("refinement_record", None)}, {(f.rule, f.key) for f in report.of("refusal")})

    def test_what_the_base_dropped_is_not_this_branchs_doing(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.remove_fr3()
        self.edit("spec.md", "US3:\n  depends_on: []\n  depends_on_merged: [US1]\n  implements: []\n", "US3:\n  depends_on: []\n  depends_on_merged: [US1]\n  implements: [FR-001]\n")
        self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.assertEqual(self.kept(head="work")[:2], ([], []))
        git(self.repo, "merge", "-q", "--no-edit", "main")
        for options in ({}, {"head": "work"}):
            self.assertEqual(self.kept(SPEC, **options)[:2], ([], []))


class Questions(CheckTest):
    def ask(self):
        self.edit("spec.md", "for each day after the due day.", f"for each day after the due day. {ASK}")

    def test_a_question_goes_to_a_person(self):
        self.ask()
        report = self.check()
        (q,) = report.questions
        self.assertEqual((report.result, q.key, q.text, q.line, q.decision), ("needs_person", "FR-001", "30 or 60 days?", 40, None))
        self.assertRegex(q.id, "^Q-[0-9a-f]{6}$")
        self.assertIn(q.id, report.reason[:600])

    def test_the_answer_goes_to_the_agent(self):
        self.ask()
        name = self.check().questions[0].id
        report = self.check(story=self.story(decisions={name: "30 days"}))
        self.assertEqual((report.result, report.questions[0].decision), ("rejected", "30 days"))
        self.assertIn("The owner decided: 30 days.", report.reason)
        self.assertIn("Make FR-001 say so, or drop it", report.reason)

    def test_a_question_cannot_vanish(self):
        self.ask()
        name = self.check().questions[0].id
        self.commit()
        self.edit("spec.md", " " + ASK, " Free after 30 days.")
        self.commit()
        report = self.check()
        self.assertEqual((report.result, [q.id for q in report.questions]), ("needs_person", [name]))
        report = self.check(story=self.story(decisions={name: "30 days"}))
        self.assertEqual((report.result, [(q.id, q.decision) for q in report.questions]), ("accepted", [(name, "30 days")]))  # for the judge
        git(self.repo, "checkout", "-q", "main", "--", ".")
        self.commit()
        report = self.check()
        self.assertEqual((report.result, report.specs, [q.id for q in report.questions]), ("needs_person", [], [name]))

    def test_the_same_words_about_two_things_are_two_questions(self):
        for path, old in (("spec.md", "after the due day."), ("spec.md", "go below zero."), ("plan.md", "# Plan: late fees\n\n")):
            self.edit(path, old, f"{old} {ASK}")
        one, two, three = self.check().questions
        self.assertEqual([one.key, two.key, three.key], ["FR-001", "FR-002", None])
        report = self.check(story=self.story(decisions={one.id: "30 days"}))
        self.assertEqual([(f.level, f.key) for f in report.findings if f.rule == "open_questions"], [("refusal", "FR-001"), ("question", "FR-002"), ("question", None)])

    def test_a_question_about_a_story(self):
        self.edit("spec.md", "The desk prints who still owes something.", f"The desk prints who still owes something. {ASK}")
        self.edit("tasks.md", "## Phase 4: User Story 3", f"## Phase 4: User Story 3 {ASK}")
        self.assertEqual([(q.key, q.id) for q in self.check().questions], [("US3", self.check().questions[0].id)] * 2)

    def test_a_marker_without_words(self):
        for marker in ("[NEEDS CLARIFICATION]", "[NEEDS CLARIFICATION: ...]", "**Amount**: NEEDS CLARIFICATION", "with: **NEEDS CLARIFICATION**."):
            with self.subTest(marker):
                self.setUp()
                self.edit("tasks.md", "Agree the amount with the desk", f"Agree {marker}")
                report = self.check()
                self.assertEqual((report.questions, self.rows(report, "open_questions")), ([], [("open_questions", "refusal", "tasks.md:5", None)]))

    def test_a_question_in_the_record_counts_in_any_form(self):
        for form in ('"May he pay in parts: yes or no?"', "[May he pay in parts: yes or no?]", '[{question: "May he pay in parts: yes or no?", owner: desk}]', '["May he pay in parts: yes or no?"',
                     "\n      - 'May he pay in parts: yes or no?'", "May he pay in parts: yes or no?", "\n    - May he pay in parts: yes or no?\n    - Cap: [", ">\n      May he pay\n      in parts: yes or no?"):
            with self.subTest(form):
                self.setUp()
                self.edit("plan.md", "    open_questions: []", f"    open_questions: {form}")
                found = {(q.key, q.text) for q in self.check().questions}
                self.assertIn(("US1", "May he pay in parts: yes or no?"), found)
                self.commit()
                git(self.repo, "checkout", "-q", "main", "--", ".")
                self.commit()
                self.assertEqual(self.check().result, "needs_person")

    def test_what_is_no_question(self):
        for text in ("No NEEDS CLARIFICATION markers are left.", "All NEEDS CLARIFICATION items were resolved.", "This needs clarification later."):
            with self.subTest(text):
                self.setUp()
                self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\n{text}\n")
                self.assertEqual((self.check().questions, self.check().result), ([], "accepted"))
        for form in ("[]  # none", "none", "{}", "[]\n    # open_questions: list what is open"):
            with self.subTest(form):
                self.setUp()
                self.edit("plan.md", "    open_questions: []", f"    open_questions: {form}")
                self.assertEqual(self.check().questions, [])

    def test_a_marker_without_brackets_ends_with_its_question(self):
        """What stands behind it is still a promise."""
        self.edit("spec.md", "- **FR-002**: ", "- **FR-002**: NEEDS CLARIFICATION: up to 5.50 euros? ")
        self.assertEqual([q.text for q in self.check().questions], ["up to 5.50 euros?"])
        self.commit()
        self.edit("spec.md", "NEEDS CLARIFICATION: up to 5.50 euros? A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.", "A payment MUST lower the fee.")
        self.assertIn(("kept_requirements", "FR-002"), [(f.rule, f.key) for f in self.check().of("refusal")])

    def test_an_answer_that_nobody_wrote_in(self):
        """No script can tell, so it says what to look for."""
        self.ask()
        self.commit()
        story = self.story(decisions={self.check().questions[0].id: "60 days."})
        self.edit("spec.md", " " + ASK, "")
        report = self.check(story=story)
        self.assertEqual(report.result, "accepted")
        self.assertIn("the owner decided: 60 days. No script can tell whether FR-001 says so. The question was: 30 or 60 days?", str([f.message for f in report.of("note")]))

    def test_an_answer_that_fits_nothing_is_told(self):
        self.ask()
        report = self.check(story=self.story(decisions={"Q-000000": "30 days"}))
        self.assertEqual(report.result, "needs_person")
        self.assertEqual(report.reason.splitlines()[2], "`decisions` names Q-000000, which is no question about this spec (unless the judge asked it)")

    def test_a_name_that_is_there_twice(self):
        path = self.tmp / "story.json"
        for text in ('{"decisions": {"Q-1f3a9c": "30 days"}, "decisions": {}}', '{"decisions": {"Q-1f3a9c": "30 days", "Q-1f3a9c": "60 days"}}'):
            path.write_text(text)
            with self.subTest(text), self.assertRaisesRegex(CheckerError, "twice"):
                self.check(story=path)

    def test_questions_come_first_and_short(self):
        for n in range(3):
            self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\n[NEEDS CLARIFICATION: {n} {'or many words ' * 30}?]\n")
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        report = self.check()
        self.assertEqual(report.result, "rejected")
        self.assertRegex(report.reason[:800], r"^3 questions only the owner can answer:\n(- Q-.*\n){3}To answer, .*decisions.*\nTo repair:\n1\. ")

    def test_more_questions_than_are_shown(self):
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n" + "".join(f"[NEEDS CLARIFICATION: how many of kind {n}?]\n\n" for n in range(23)))
        self.assertRegex(self.check().reason, r"^23 questions only the owner can answer:\n(- Q-.*\n){20}and 3 more, see `questions` in the result\nTo answer, ")

    def test_markers_as_spec_kit_writes_them(self):
        for text, asked in (("(files or a database?)", "(files or a database?)"), ("- files, or a database", "- files, or a database"), ("whether files. Or not", "whether files.")):
            self.setUp()
            self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\n**Storage**: NEEDS CLARIFICATION {text}\n**Testing**: unittest\n")
            self.assertEqual([q.text for q in self.check().questions], [asked])

    def test_markers_in_any_shape(self):
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n```\n[needs clarification: a [b] c?]\n```\n\n[NEEDS CLARIFICATION: never closed\n\nNext.\n")
        self.assertEqual([q.text for q in self.check().questions], ["a [b] c?", "never closed"])

    def test_markers_in_any_spelling(self):
        for marker in ("[NEEDS\n  CLARIFICATION: 30 or 60 days?]", "[NEEDS  CLARIFICATION: 30 or 60 days?]", "[**NEEDS CLARIFICATION**: 30 or 60 days?]", "[NEEDS-CLARIFICATION: 30 or 60 days?]",
                       "[NEEDS\u00a0CLARIFICATION: 30 or 60 days?]", "[ NEEDS CLARIFICATION: 30 or 60 days?]", "NEEDS CLARIFICATION: 30 or 60 days?", "**Needs clarification:** 30 or 60 days?"):
            with self.subTest(marker):
                self.setUp()
                self.edit("spec.md", "for each day after the due day.", f"for each day after the due day. {marker}")
                self.assertEqual([(q.key, q.text) for q in self.check().questions], [("FR-001", "30 or 60 days?")])


class SettingsFile(CheckTest):
    def test_faults_are_never_the_specs(self):
        for text in ("colour = 1", "specs = 3", 'specs = "../x"', 'specs = "."', 'contention = "maybe"', 'require = ["nothing"]', "gates = 3", "[gates]\ntest = 3", "= broken"):
            with self.subTest(text), self.assertRaises(CheckerError):
                self.write("specvet.toml", text)
                self.check(SPEC)

    def test_a_required_rule_runs_without_its_section(self):
        self.edit("/specs/011-book-loans/plan.md", "One table.", "Two tables.")
        self.assertEqual(self.check().result, "accepted")
        self.write("specvet.toml", 'require = ["refinement_record"]')
        self.assertEqual(self.rows(self.check(), "refinement_record"), [("refinement_record", "refusal", "plan.md:None", None)])

    def test_a_link_is_not_passed_over(self):
        (self.tmp / "settings.toml").write_text('require = ["refinement_record"]')
        (self.repo / "specvet.toml").unlink(missing_ok=True)
        (self.repo / "specvet.toml").symlink_to(self.tmp / "settings.toml")
        with self.assertRaisesRegex(CheckerError, "no ordinary file"):
            self.check()

    def test_order_from_the_settings(self):
        """The front matter still says `slice_contention: advise`, which has no effect: a branch can't overrule the owner's setting."""
        self.edit("spec.md", "US2:\n  depends_on: []\n  depends_on_merged: [US1]\n", "US2:\n  depends_on: []\n")
        self.assertEqual([f.rule for f in self.check().of("refusal")], ["refinement_record"])
        self.write("specvet.toml", 'contention = "order"')
        report = self.check()
        self.assertEqual(report.result, "accepted")
        self.assertIn("inferred, not declared", next(f.message for f in report.findings if f.rule == "slice_contention"))

    def test_with_a_commit_only_a_named_settings_file_counts(self):
        self.write("specvet.toml", "colour = 1")
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        sha = self.commit()
        report = self.check(head=sha)
        self.assertEqual((report.result, report.not_applicable["evidence"]), ("accepted", f"{SPEC}: the settings name no gates"))


class Head(CheckTest):
    def test_the_merge_is_checked_not_the_folder(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        bad = self.commit()
        git(self.repo, "checkout", "-q", "main")
        before = git(self.repo, "count-objects", "-v"), git(self.repo, "status", "--porcelain")
        report = self.check(head=bad)
        self.assertEqual((report.result, report.sha, report.base, report.dirty), ("rejected", bad, self.first, False))
        self.assertEqual((git(self.repo, "count-objects", "-v"), git(self.repo, "status", "--porcelain")), before)

    def test_what_landed_meanwhile_counts(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        sha = self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.write("library/report.py", "pass\n")
        self.commit()
        self.assertEqual({f.rule for f in self.check(head=sha).of("refusal")}, {"anchor_resolution"})

    def test_a_conflict(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        sha = self.commit()
        git(self.repo, "checkout", "-q", "main")
        self.edit("plan.md", "# Plan: late fees", "# The plan")
        self.commit()
        report = self.check(head=sha)
        self.assertEqual((report.result, [f.message for f in report.findings]), ("rejected", [CONFLICT]))

    def test_a_branch_cannot_hide_files_from_the_merge(self):
        self.write(".gitattributes", f"{SPEC}/spec.md export-ignore\n")
        self.edit("spec.md", "report.py:4`", "report.py:40`")
        self.assertEqual(self.rows(self.check(head=self.commit()), "anchor_resolution"), [("anchor_resolution", "refusal", "spec.md:42", None)])

    def test_a_bare_repository(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        sha = self.commit()
        git(self.tmp, "clone", "-q", "--bare", str(self.repo), "bare")
        from specvet.check import check

        self.assertEqual(check(self.tmp / "bare", head=sha, base="main").result, "rejected")


class Surroundings(CheckTest):
    def test_a_shallow_clone(self):
        self.commit()
        git(self.tmp, "clone", "-q", "--depth", "1", f"file://{self.repo}", "shallow")
        from specvet.check import check

        with self.assertRaisesRegex(CheckerError, "git fetch --unshallow"):
            check(self.tmp / "shallow", [SPEC])

    def test_a_review_against_a_commit_that_nobody_else_has(self):
        git(self.repo, "checkout", "-q", "-b", "gone")
        gone = self.commit()
        git(self.repo, "checkout", "-q", "work")
        self.edit("plan.md", 'reviewed_revision: "', f'reviewed_revision: "{gone}" # "')
        (found,) = self.check().of("refusal")
        self.assertEqual(found.rule, "refinement_record")
        self.assertIn("Review again against a commit on the base", found.fix)

    def test_a_folder_without_all_files(self):
        git(self.repo, "sparse-checkout", "set", "specs")
        with self.assertRaisesRegex(CheckerError, "sparse checkout"):
            self.check(SPEC)
        self.assertEqual(self.check(SPEC, head="work").result, "accepted")

    @unittest.skipIf(os.geteuid() == 0, "root may read everything")
    def test_a_cited_file_that_cannot_be_read(self):
        (self.repo / "library/report.py").chmod(0)
        report = self.check(SPEC)
        self.assertEqual((report.result, list(report.could_not_run)), ("validator_error", ["anchor_resolution"]))

    def test_broken_surroundings(self):
        for options in ({"base": "nothing"}, {"head": "nothing"}, {"story": self.tmp / "none.json"}, {"settings": self.tmp / "none.toml"}):
            with self.subTest(options), self.assertRaises(CheckerError):
                self.check(SPEC, **options)
        git(self.repo, "checkout", "-q", "--orphan", "alone")
        commit(self.repo, "another beginning")
        with self.assertRaisesRegex(CheckerError, "no commit in common"):
            self.check(SPEC, base="main")

    def test_without_any_base(self):
        git(self.repo, "branch", "-D", "main")
        with self.assertRaisesRegex(CheckerError, "no base"):
            self.check()
        report = self.check(SPEC)
        self.assertEqual((report.result, report.base, report.not_applicable["landing_reachability"]), ("accepted", "", f"{SPEC}: there is no base"))


class Hostile(CheckTest):
    def setUp(self):
        super().setUp()
        self.secret = self.tmp / "secret.md"
        self.secret.write_text("# hunter2\n\n[NEEDS CLARIFICATION: hunter2?]\n")

    def refused(self, *rules):
        report = self.check(SPEC)
        self.assertEqual((report.result, report.could_not_run), ("rejected", {}))
        self.assertNotIn("hunter2", json.dumps(report.as_dict("t")))
        return report

    def test_a_link_in_place_of_a_document(self):
        for name in ("spec.md", "plan.md", "tasks.md"):
            for target in (self.secret, self.repo / "specs/011-book-loans" / name, self.tmp / "nowhere"):
                with self.subTest(name=name, target=target.name):
                    path = self.repo / SPEC / name
                    path.unlink()
                    path.symlink_to(target)
                    self.assertIn(f"{name} is a link", self.refused().reason)
            git(self.repo, "checkout", "-q", "--", ".")

    def test_a_link_in_place_of_a_folder(self):
        outside = self.tmp / "outside"
        (self.repo / "specs").rename(outside)
        (self.repo / "specs").symlink_to(outside)
        self.assertIn("spec.md is a link, or in a linked folder", self.refused().reason)

    def test_cited_files_outside(self):
        (self.repo / "library/link.md").symlink_to(self.secret)
        up = os.path.relpath(self.secret, self.repo)
        self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\nSee `{self.secret}:2`, `{up}:2`, `library/link.md:2` and `.git/config:2`.\n")
        messages = [f.message for f in self.refused().of("refusal") if f.rule == "anchor_resolution"]
        self.assertEqual(len(messages), 4)
        self.assertFalse([m for m in messages if "is blank" in m or "past end" in m])

    def test_strange_files(self):
        path = self.repo / SPEC / "tasks.md"
        path.unlink()
        os.mkfifo(path)
        self.refused()
        path.unlink()
        path.mkdir()
        self.refused()

    def test_names_that_mean_something_to_git(self):
        text = (self.repo / SPEC / "spec.md").read_text().replace("library/report.py:4", ":(top)x.py:1")
        for name in ("spec.md", "plan.md", "tasks.md"):
            self.write(f"specs/013-[a]*?/{name}", text if name == "spec.md" else (self.repo / SPEC / name).read_text())
        first = self.commit()
        self.write("specs/013-[a]*?/spec.md", text.replace(FR3.replace("library/report.py:4", ":(top)x.py:1"), ""))
        self.write(":(top)x.py", "x = 1\n")
        report = self.check()
        self.assertEqual((report.could_not_run, report.first_version), ({}, {"specs/013-[a]*?": first}))
        self.assertIn(("kept_requirements", "FR-003"), [(f.rule, f.key) for f in report.of("refusal")])
        self.edit("plan.md", "`library/report.py:4-6`", "`:(top)x.py:1`")
        self.assertIn("landing_reachability", [f.rule for f in self.check(SPEC).of("refusal")])
        self.write(".gitignore", "?(top)x.py\n")
        self.assertNotIn("landing_reachability", [f.rule for f in self.check(SPEC).of("refusal")])

    def test_yaml_that_grows_or_builds_objects(self):
        bomb = "".join(f"  b{n}: &b{n} [{', '.join([f'*b{n - 1}'] * 9)}]\n" if n else "  b0: &b0 [x, x, x]\n" for n in range(9))
        self.edit("spec.md", "US1:\n  depends_on: []\n", f"US0:\n{bomb}US1:\n  depends_on: *b8\n")
        self.assertLess(len(self.refused().reason), 6001)
        self.edit("spec.md", "state: ready", "state: !!python/object/apply:os.system [echo hunter2]")
        self.refused()

    def test_yaml_that_cannot_be_printed(self):
        number = "0x" + "f" * 5000
        for path, old, new in (("spec.md", "state: ready", 'state: ready\n"\\ud800": x'), ("spec.md", "state: ready", f"state: {number}"),
                               ("spec.md", "US1:\n", f"US1:\n  timeout: {number}\n"), ("plan.md", "open_questions: []", 'open_questions: ["\\ud800"]')):
            with self.subTest(old=old, new=new[:40]):
                self.edit(path, old, new)
                self.refused()
                git(self.repo, "checkout", "-q", "--", ".")

    def test_numbers_and_commands_that_take_forever(self):
        self.edit("tasks.md", "- [ ] T001", f"- [ ] T001 [US{'9' * 5000}] FR-{'9' * 5000} to FR-{'9' * 5001}")
        self.edit("spec.md", "**Then** the fee is zero,", "**Then** `" + 'CI="1" ' * 27 + "./build` passes and the fee is zero,")
        self.write("specvet.toml", '[gates]\ntest = "make"')
        start = time.monotonic()
        self.assertEqual(self.check(SPEC).could_not_run, {})
        self.assertLess(time.monotonic() - start, 5)

    def test_yaml_that_holds_itself(self):
        for path, old in (("plan.md", "    preserved_behavior:\n"), ("spec.md", "US1:\n"), ("spec.md", "state: ready\n")):
            with self.subTest(path=path, old=old):
                self.edit(path, old, f"{' ' * (len(old) - len(old.lstrip()))}loop: &a [*a]\n{old}")
                self.refused()
                git(self.repo, "checkout", "-q", "--", ".")


if __name__ == "__main__":
    unittest.main()
