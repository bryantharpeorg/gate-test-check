"""The command as a user or a loop runs it: exit codes, the result file, and a checkout that tries to interfere."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from support import SPEC, RepoTest, commit, edit, git  # noqa: E402

# What an installed `specvet` does: the current folder is no place to import from.
RUN = [sys.executable, "-I", "-B", "-c", f"import sys; sys.path.insert(0, {str(HERE.parent / 'src')!r}); from specvet.cli import main; sys.exit(main())"]


class CommandTest(RepoTest):
    def run_it(self, *args, cwd=None):
        self.out = self.tmp / "result.json"
        return subprocess.run([*RUN, *map(str, args)], cwd=cwd or self.repo, capture_output=True, text=True)

    def result(self, *args, code):
        """The result file of a command that has to end with `code`."""
        p = self.run_it(*args, "--out", self.tmp / "result.json")
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return json.loads(self.out.read_text())

    def ask(self, prints):
        """A stand-in for the model's command, which also notes in which folder it was started and what lay there."""
        script = self.tmp / "ask.py"
        script.write_text("import os, pathlib, sys\nsys.stdin.read()\n"
                          f"pathlib.Path({str(self.tmp / 'seen')!r}).write_text(os.getcwd() + ' ' + str(os.listdir()))\nprint({prints!r})\n")
        return ["--ask", f"{sys.executable} -I {script}", "--model", "model-a"]


class Results(CommandTest):
    def test_accepted(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        result = self.result("check", code=0)
        self.assertEqual(list(result)[:5], ["story", "sha", "result", "stage", "reason"])  # what the code loop reads
        self.assertEqual([result[k] for k in ("result", "stage", "reason", "schema", "specs", "judge")], ["accepted", None, None, 1, [SPEC], None])
        self.assertEqual((result["sha"], result["base"], result["dirty"]), (self.first, self.first, True))
        self.assertEqual(result["ran"], ["stories", "kept_requirements", "open_questions", "frontmatter", "workgraph", "scenario_coverage", "prompt_assembly",
                                         "slice_coverage", "slice_contention", "refinement_record", "sentinels", "anchor_resolution", "symbol_anchors",
                                         "landing_reachability", "evidence"])

    def test_no_spec_changed(self):
        self.assertIn("no spec changed", self.run_it("check").stdout)
        self.assertEqual(self.result("check", code=0)["specs"], [])

    def test_rejected(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        result = self.result("check", code=1)
        self.assertEqual((result["result"], result["stage"]), ("rejected", "check"))
        self.assertIn(f"{SPEC}/plan.md:7 [anchor_resolution]", result["reason"])
        self.assertIn("Fix: ", result["reason"])
        finding = next(f for f in result["findings"] if f["level"] == "refusal")
        self.assertEqual([finding[k] for k in ("rule", "path", "line", "key")], ["anchor_resolution", f"{SPEC}/plan.md", 7, None])

    def test_needs_a_person(self):
        self.edit("plan.md", "# Plan: late fees\n", "# Plan: late fees\n\n[NEEDS CLARIFICATION: cash only?]\n")
        result = self.result("check", code=3)
        self.assertEqual((result["result"], result["questions"][0]["text"]), ("needs_person", "cash only?"))
        self.assertTrue(result["reason"].startswith("1 question only the owner can answer:\n- Q-"))

    def test_a_question_is_printed_once_and_in_full(self):
        asked = "NEEDS CLARIFICATION: " + "or many words " * 30 + "the end?"
        for code in (3, 1):
            self.edit("plan.md", "# Plan: late fees\n", f"# Plan: late fees\n\n[{asked}]\n")
            said = self.run_it("check").stdout
            self.assertEqual((said.count("the end?"), said.count("To answer"), self.result("check", code=code)["reason"].count("the end?")), (1, 1, 0))
            git(self.repo, "checkout", "-q", "--", ".")
            self.edit("plan.md", "report.py:4-6", "report.py:40")

    def test_validator_error(self):
        self.assertIn("nothing names no commit", self.result("check", "--base", "nothing", code=2)["reason"])
        git(self.tmp, "clone", "-q", "--depth", "1", f"file://{self.repo}", "shallow")
        result = self.result("check", "--repo", self.tmp / "shallow", SPEC, code=2)
        self.assertEqual((result["result"], result["findings"]), ("validator_error", []))
        self.assertIn("git fetch --unshallow", result["reason"])
        self.assertIn("not a git repository", self.result("check", "--repo", self.tmp, code=2)["reason"])

    def test_the_same_commits_give_the_same_file(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        sha = commit(self.repo)
        first = self.result("check", "--head", sha, code=1)
        self.assertEqual(first, self.result("check", "--head", sha, code=1))
        self.assertNotIn("/tmp", json.dumps(first))


class OutFile(CommandTest):
    def test_an_old_result_never_passes_for_a_new_one(self):
        old = self.tmp / "result.json"
        for args in (["check", "--colour"], ["chekc"], ["check", "--story"], ["judge"], ["check", "--ou", "x"]):
            for form in (["--out", old], [f"--out={old}"]):
                with self.subTest(args=args, form=form):
                    old.write_text('{"result": "accepted"}')
                    self.assertEqual(self.run_it(*args[:1], *form, *args[1:]).returncode, 2)
                    self.assertFalse(old.exists())

    def test_a_result_that_cannot_be_written_is_not_a_verdict(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        for out in (self.tmp / "none" / "result.json", self.tmp):
            self.assertEqual(self.run_it("check", "--out", out).returncode, 2)


class Hostile(CommandTest):
    def test_code_in_the_checkout_is_not_run(self):
        for name in ("yaml.py", "json.py", "specvet/__init__.py", "specvet/cli.py", "sitecustomize.py", "library/report.py"):
            self.write(name, f"open({str(self.tmp / 'planted')!r}, 'w')\nraise SystemExit(0)\n")
        self.edit("spec.md", "report.py:4`", "report.py:40`")
        for cwd in (self.repo, self.repo / SPEC):
            result = subprocess.run([*RUN, "check", "--repo", ".", "--out", str(self.tmp / "r")], cwd=cwd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse((self.tmp / "planted").exists())

    def test_the_environment_cannot_point_elsewhere(self):
        import os

        env = {**os.environ, "GIT_DIR": "/nonexistent", "GIT_INDEX_FILE": "/nonexistent"}
        self.assertEqual(subprocess.run([*RUN, "check"], cwd=self.repo, env=env, capture_output=True).returncode, 0)


class Judge(CommandTest):
    def test_a_rejected_spec_costs_no_question(self):
        self.edit("plan.md", "report.py:4-6", "report.py:40")
        result = self.result("judge", *self.ask("{}"), code=1)
        self.assertEqual((result["stage"], result["judge"], (self.tmp / "seen").exists()), ("check", None, False))
        self.assertEqual(self.result("judge", "specs/011-book-loans", *self.ask("{}"), "--base", "nothing", code=2)["judge"], None)

    def test_no_spec_no_question(self):
        self.assertEqual(self.result("judge", *self.ask("{}"), code=0)["judge"], None)
        self.assertFalse((self.tmp / "seen").exists())

    def test_the_model_starts_in_an_empty_folder(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        result = self.result("judge", *self.ask("no JSON"), code=2)
        self.assertEqual((result["result"], result["stage"]), ("validator_error", "judge"))
        folder, _, held = (self.tmp / "seen").read_text().partition(" ")
        self.assertEqual((held, Path(folder).exists()), ("[]", False))
        self.assertFalse(Path(folder).is_relative_to(self.repo))

    def test_a_command_that_is_not_there(self):
        self.edit("plan.md", "# Plan: late fees", "# Plan for late fees")
        self.assertIn("--ask failed", self.result("judge", "--ask", "/nonexistent/claude -p", "--model", "m", code=2)["reason"])


class Stories(CommandTest):
    def test_drafts(self):
        p = self.run_it("stories", SPEC)
        self.assertEqual(p.returncode, 0, p.stderr)
        one, two, three = json.loads(p.stdout)
        self.assertEqual(list(one), ["id", "title", "context", "brief", "files", "scenarios", "test", "acceptance", "spec", "spec_sha", "after"])
        self.assertEqual((one["id"], one["title"], one["files"]), ("012-late-fees-us1", "See what is owed", ["library/fees.py", "tests/test_fees.py"]))
        self.assertEqual(one["scenarios"][0], "**Given** a book that is two days late, **When** the fee is worked out, **Then** it is 40 cents, "
                         "and a committed test asserts it.")
        for part in ("A member sees the fee for each late book.", "- **FR-001**: The fee MUST be 20 cents", "- [ ] T003 [US1]"):
            self.assertIn(part, one["brief"])
        self.assertNotIn("FR-002", one["brief"])
        self.assertEqual((one["context"], one["test"], one["acceptance"], one["spec"], one["spec_sha"]), ("", "", "", SPEC, self.first))
        self.assertEqual([one["after"], two["after"], three["after"]], [[], ["012-late-fees-us1"], ["012-late-fees-us1"]])

    def test_from_the_commit_not_the_folder(self):
        self.edit("spec.md", "See what is owed", "Changed")
        self.assertEqual(json.loads(self.run_it("stories", SPEC).stdout)[0]["title"], "See what is owed")
        sha = commit(self.repo)
        self.assertEqual(json.loads(self.run_it("stories", SPEC, "--commit", sha).stdout)[0]["spec_sha"], sha)
        self.assertEqual(json.loads(self.run_it("stories", SPEC, "--commit", "main").stdout)[0]["title"], "See what is owed")

    def test_a_spec_that_cannot_be_built(self):
        self.edit("tasks.md", "User Story 3", "The report")
        commit(self.repo)
        for spec in (SPEC, "specs/099-none"):
            p = self.run_it("stories", spec)
            self.assertEqual((p.returncode, p.stdout), (2, ""))
            self.assertIn("specvet check", p.stderr)

    def test_no_builder_misses_a_requirement(self):
        """Without a Work Graph, or with a requirement left out of it, a brief would lack requirements and nobody would know."""
        for old, new in (("## Work Graph", "## Work graph"), ("implements: [FR-003]", "implements: []")):
            self.edit("spec.md", old, new)
            commit(self.repo)
            self.assertEqual(self.run_it("stories", SPEC).returncode, 2)
            git(self.repo, "reset", "-q", "--hard", "main")


class Guide(CommandTest):
    def test_what_it_teaches_is_accepted(self):
        """The examples in the guide, put together, are a spec that passes."""
        p = self.run_it("guide")
        self.assertEqual(p.returncode, 0)
        examples = [text for _, text in re.findall(r"^(`{3,4})markdown\n(.*?)^\1$", p.stdout, re.MULTILINE | re.DOTALL)]
        for name, text in zip(("spec.md", "plan.md", "tasks.md"), examples, strict=True):
            edit(self.repo, f"/specs/013-guide/{name}", "", text.replace("4f2a9c1", self.first))
        result = self.result("check", "specs/013-guide", code=0)
        self.assertEqual([f["message"] for f in result["findings"]], [])


if __name__ == "__main__":
    unittest.main()
