"""`specvet check`: chooses the specs, opens the folder to look at, and runs the rules. Same commits, same answer."""
from __future__ import annotations

import json
import os
import posixpath
import re
import tomllib
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import fields
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any

from . import citations, contention, evidence, frontmatter, graph, kept, record, tasks
from .case import Case
from .follow import newest
from .git import BASES, Git, inside, merged
from .report import Change, CheckerError, Finding, Question, Report, Settings
from .spec import DOCUMENTS, PLAN, SPEC, TASKS, Spec, front_matter

SETTINGS = "specvet.toml"
RULES = ("stories", "kept_requirements", "open_questions", "frontmatter", "workgraph", "scenario_coverage", "prompt_assembly",
         "slice_coverage", "slice_contention", "refinement_record", "sentinels", "anchor_resolution", "symbol_anchors",
         "landing_reachability", "evidence")
# Word for word what validate.py says, so that an agent is told the same thing by both checks.
CONFLICT = "the branch conflicts with the base; run `git merge origin/main`, resolve the conflict and commit"


def check(repo: str | Path = ".", specs: Sequence[str] = (), base: str | None = None, head: str | None = None,
          story: str | Path | None = None, settings: str | Path | None = None) -> Report:
    with open_case(repo, specs, base, head, story, settings) as case:
        return case.report


@contextmanager
def open_case(repo: str | Path = ".", specs: Sequence[str] = (), base: str | None = None, head: str | None = None,
              story: str | Path | None = None, settings: str | Path | None = None) -> Iterator[Case]:
    """The checked case, its folder open as long as the block runs. CheckerError if the surroundings are broken."""
    start = Path(repo).resolve()
    top = Git(start).text("rev-parse", "--show-toplevel", ok=(0, 128) if head else (0,))  # none in a bare repository
    root = Path(top or start).resolve()
    git, asked = Git(root), _story(story)
    report = Report(story=str(asked.get("id") or ""), sha=_commit(git, head or "HEAD"))
    if git.text("rev-parse", "--is-shallow-repository") == "true":
        raise CheckerError("this clone is shallow, so earlier versions of a spec can't be seen; run `git fetch --unshallow`")
    base = base or next((name for name in BASES if git.commit(name)), None)
    report.base = _commit(git, base) if base else ""
    # A merge in the working folder that isn't committed yet has two sides already.
    heads = list(filter(None, [report.sha, None if head else git.commit("MERGE_HEAD")]))
    forks = git.text("merge-base", "--all", report.base, *heads, ok=(0, 1)).split() if base else []
    if base and not forks:
        raise CheckerError(f"{base} and {head or 'HEAD'} have no commit in common")
    if head and not base:
        raise CheckerError("there is no base to merge with; name one with --base")
    if not head and any(name.startswith("S ") for name in git.names("ls-files", "-t", "-z")):
        raise CheckerError("git was told to pass over some files here (a sparse checkout, or skip-worktree), so the check can't see all; use --head")

    # The working folder is compared with what it has of the base, or the base's newer specs would count as changed.
    with merged(git, report.base, report.sha) if head else nullcontext((root, None)) as opened:
        if opened is None:
            report.findings.append(Finding("merge", "refusal", CONFLICT, "Keep what both sides ask for."))
            yield Case(root, root, [], Settings(), report, asked)
            return
        folder, changed = opened
        if not head and forks:
            changed = [*set.intersection(*(set(git.changed(fork)) for fork in forks))]
        if not head and not settings and os.path.lexists(root / SETTINGS):
            settings = root / SETTINGS
            if not inside(root, SETTINGS) or settings.is_symlink():
                raise CheckerError(f"{SETTINGS} is no ordinary file")
        case = Case(folder, root, [], read_settings(settings), report, asked)
        report.dirty = not head and bool(git.text("status", "--porcelain"))
        from_repo = start.relative_to(root).as_posix() if top else "."
        chosen = [_named(root, from_repo, name) for name in specs] or _folders(asked["files"], case.settings.specs)
        if asked["files"] and not chosen:
            raise CheckerError(f"no file of the story is in a spec folder, `{case.settings.specs}/<name>/`; correct its `files`, or `specs` in the settings")
        if not chosen and changed is None:
            raise CheckerError("there is no base to compare with; name the spec folders, or a base with --base")
        run = _Run(case, git, heads, [report.base] if head else forks)
        if not chosen and not (folder / case.settings.specs).is_dir() and not any(path.startswith(f"{case.settings.specs}/") for path in run.before):
            raise CheckerError(f"there is no folder `{case.settings.specs}`; `specs` in the settings names the one that holds the spec folders")
        differs = [f"{path}/{SPEC}" if (folder / path).is_dir() else path for path in sorted(changed or [])]  # a link or submodule as a folder
        run.all(list(dict.fromkeys(chosen)), _folders(differs, case.settings.specs))
        yield case
        known, unless = {q.id for q in report.questions}, " (unless the judge asked it)" * (report.stage == "check")
        report.findings += [Finding("open_questions", "note", f"`decisions` names {name}, which is no question about this spec{unless}")
                            for name in asked["decisions"] if name not in known]


def _commit(git: Git, name: str) -> str:
    commit = git.commit(name)
    if not commit:
        raise CheckerError(f"{name} names no commit in {git.folder}")
    return commit


def _story(path: str | Path | None) -> dict[str, Any]:
    """The story file. `files` and `decisions` are always there, and `decisions` has the right form."""
    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        names = [name for name, _ in pairs]
        if twice := {name for name in names if names.count(name) > 1}:
            raise ValueError(f"it holds {', '.join(sorted(twice))} twice")
        return dict(pairs)

    try:
        story = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=once) if path else {}
    except (OSError, ValueError) as error:
        raise CheckerError(f"the story file {path} can't be read: {error}") from error
    if not isinstance(story, dict):
        raise CheckerError(f"the story file {path} must hold a JSON object")
    story = {**story, "files": story.get("files") or [], "decisions": story.get("decisions", {})}
    decisions = story["decisions"]
    if not isinstance(decisions, dict) or not all(re.fullmatch("Q-(?:[0-9a-f]{6}){1,2}", name) and isinstance(said, str) and said.strip() for name, said in decisions.items()):
        raise CheckerError(f'the story file {path} must hold its `decisions` texts by id of the question: {{"Q-1f3a9c": "30 days"}}')
    return story


def read_settings(path: str | Path | None) -> Settings:
    if path is None:
        return Settings()
    try:
        loaded = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CheckerError(f"the settings {path} can't be read: {error}") from error

    def bad(key: str, what: str) -> CheckerError:
        return CheckerError(f"the settings {path}: `{key}` {what}")

    for key in loaded:
        if key not in [f.name for f in fields(Settings)]:
            raise bad(key, "is no known key")
    for key in ("specs", "todo_marker"):
        if not isinstance(loaded.get(key, "x"), str) or not loaded.get(key, "x").strip():
            raise bad(key, "must be a text")
    if loaded.get("contention", "advise") not in ("advise", "order"):
        raise bad("contention", 'must be "advise" or "order"')
    require, gates = loaded.get("require", []), loaded.get("gates", {})
    if not isinstance(require, list) or any(name not in RULES for name in require):
        raise bad("require", f"must be a list of rules: {', '.join(RULES)}")
    if not isinstance(gates, dict) or not all(isinstance(command, str) and command.strip() for command in gates.values()):
        raise bad("gates", 'must be a table of `name = "command"`')
    if "specs" in loaded:
        loaded["specs"] = _within(loaded["specs"])
    return Settings(**{**loaded, "require": tuple(require)})


def _within(path: str) -> str:
    path = posixpath.normpath(path)
    if posixpath.isabs(path) or path in (".", "..") or path.startswith("../"):
        raise CheckerError(f"{path} is no folder inside the repository")
    return path


def _named(root: Path, prefix: str, name: str) -> str:
    """A folder named on the command line, from the repository root. A relative one starts at --repo."""
    path = Path(name)
    return _within(path.relative_to(root).as_posix() if path.is_relative_to(root) else posixpath.join(prefix, name))


def _folders(paths: Iterable[str], specs: str) -> list[str]:
    """The spec folders that hold any of these files, each once."""
    deep = len(PurePosixPath(specs).parts)
    found = [PurePosixPath(posixpath.normpath(path)).parts for path in paths if isinstance(path, str)]
    return list(dict.fromkeys("/".join(p[: deep + 1]) for p in found if "/".join(p[:deep]) == specs and len(p) > deep + 1))


class _Run:
    """`heads`: the commits that are checked. `merged`: those of the base that are in it. With --head that is the base itself, else where the
    branch left it."""

    def __init__(self, case: Case, git: Git, heads: list[str], merged: list[str]):
        self.case, self.git, self.heads, self.merged, self.report = case, git, heads, merged, case.report
        self.files = citations.Files(case.root)
        self.before = frozenset(path for commit in merged for path in git.files(commit))
        self.on_base = git.files(case.report.base) if case.report.base else None

    def all(self, chosen: list[str], changed: list[str]) -> None:
        root, report, asked, touched = self.case.root, self.report, self.case.story, []
        if report.base:  # a merge isn't listed, so what the base did meanwhile doesn't count as the branch's doing
            touched = self.git.names("log", "--format=", "--name-only", "--no-renames", "-z", *self.heads, f"^{report.base}", "--", f":(literal){self.case.settings.specs}")
        folders = list(dict.fromkeys([*chosen, *changed, *_folders(touched, self.case.settings.specs)]))
        versions = self.versions(folders)
        mine = [*newest(versions), *(v for v in versions if not v.theirs)]
        there = [folder for folder in folders if os.path.lexists(root / folder)]
        was = {folder for v in versions for folder in v.folders} | set(_folders(self.before, self.case.settings.specs))
        gone = [folder for folder in folders if folder not in there and folder in was]
        report.specs = [folder for folder in chosen or changed if folder not in gone]
        specs = [Spec(root, folder, self.case.settings) for folder in report.specs]
        for spec in specs:
            spec.state = self.state(newest(versions), spec)
        if chosen and not specs:
            self.rule("stories", lambda: [Finding("stories", "refusal", "the story's spec folder is gone; keep its name", "Give it back its name. If the base has renamed it, the story's `files` have to name the new one.", chosen[0])])
        for folder in [*report.specs, *gone]:
            if first := next((v.commit for v in mine[:-1] if SPEC in v.folders.get(folder, ())), None):
                report.first_version[folder] = first

        for spec in specs:
            why = "there is no earlier version" if not gone and spec.folder not in report.first_version else SPEC not in spec.text and f"{SPEC} can't be read"
            if why:
                self.skip("kept_requirements", spec, why)
        if gone or report.first_version:
            self.rule("kept_requirements", lambda: kept.kept_requirements(versions, asked["decisions"], {*report.specs, *gone}))
        if folders:  # a spec that is as it was again may still have lost a question
            self.rule("open_questions", lambda: kept.open_questions(versions, asked["decisions"], {*report.specs, *gone} if chosen else {*folders}))
        for spec in specs:
            old = [v.folders.get(folder, {}).get(PLAN, "") for v in mine for folder in [spec.folder, *(gone if spec.folder not in mine[0].folders else ())]]
            self.spec(spec, any(map(record.has_section, old)))
            self.case.files[spec.folder] = {key: sorted(files) for key, files in spec.files.items()}
        self.case.specs = report.specs
        report.ran.sort(key=RULES.index)

    def state(self, base: list[kept.Version], spec: Spec) -> str:
        """The base has to say `landed` or `deferred` too, or a branch could turn refusals into advice."""
        said = [spec.front.get("state"), *(front_matter(v.folders.get(spec.folder, {}).get(SPEC, "")).get("state") for v in base or [kept.Version("", {})])]
        return next((state for state, enough in (("landed", ["landed"]), ("deferred", ["landed", "deferred"])) if all(one in enough for one in said)), "draft")

    def versions(self, folders: list[str]) -> list[kept.Version]:
        """The documents of these folders in each commit that touched them: the branch's, and the base's since the two parted. Last the ones to check."""
        if not folders:
            return []

        def log(*what: str) -> list[list[str]]:  # --parents: each commit's nearest ones that are listed too
            return [line.split() for line in self.git.text("log", "--parents", "--topo-order", "--full-history", "--format=%H %P", *what,
                                                           "--", *(f":(literal){folder}" for folder in folders)).splitlines()]

        @cache
        def made(commit: str) -> kept.Version:
            found: dict[str, dict[str, str]] = {}
            for path, text in self.git.read(commit, [f"{folder}/{name}" for folder in folders for name in DOCUMENTS]).items():
                found.setdefault(path.rpartition("/")[0], {})[path.rpartition("/")[2]] = text
            return kept.Version(commit, found, [made(parent) for parent in parents.get(commit, ())], commit in theirs or commit not in parents)

        git, base, tips = self.git, self.report.base, list(dict.fromkeys([*self.heads, *self.merged]))
        parted = {line[1:] for line in git.text("rev-list", "--boundary", *self.heads, f"^{base}").splitlines() if line.startswith("-")} if base else set()
        oldest = git.text("merge-base", "--octopus", *parted, *tips, ok=(0, 1)) if base else ""
        since = [f"^{oldest}"] * bool(oldest)
        listed = log(*tips, *since)
        parents = {commit: above for commit, *above in reversed(listed)}
        theirs = {*git.text("rev-list", base, *since).splitlines()} if base else set()
        for commit in parents:  # the oldest first, so that no chain of calls gets long
            made(commit)
        ends = git.text("merge-base", "--independent", *tips).split()
        last = [made(next(iter(log("-1", tip, *since)), [oldest or tip])[0]) for tip in tips if tip in ends]
        found = [made(commit) for commit in dict.fromkeys([*[oldest] * bool(oldest), *parents])]
        there = {folder: Spec(self.case.root, folder).text for folder in folders if os.path.lexists(self.case.root / folder)}
        return [*found, kept.Version("", there, list(dict.fromkeys(last)))]

    def skip(self, name: str, spec: Spec, why: str) -> None:
        self.report.not_applicable[name] = "; ".join([*filter(None, [self.report.not_applicable.get(name)]), f"{spec.folder}: {why}"])

    def rule(self, name: str, run: Callable[[], Iterable[Finding | Question | Change] | None]) -> None:
        try:
            for item in run() or ():
                kind = {Question: self.report.questions, Change: self.report.changed}.get(type(item), self.report.findings)
                kind.append(item)
        except Exception as error:  # a fault in the rule, never the spec's; the other rules still have something to say
            self.report.could_not_run[name] = str(error) if isinstance(error, CheckerError) else f"{type(error).__name__}: {error}"
        if name not in self.report.ran:
            self.report.ran.append(name)

    def spec(self, spec: Spec, had_record: bool) -> None:
        plan, require = spec.text.get(PLAN, ""), self.case.settings.require
        no_spec = SPEC not in spec.text and f"{SPEC} can't be read"
        no_story = no_spec or (spec.problems and "a story or a requirement can't be read")
        no_tasks = TASKS not in spec.text and f"{TASKS} can't be read"
        gates = self.case.settings.gates or ({} if "evidence" in require else None)

        def rule(name: str, run: Callable[[], Iterable[Finding] | None], unless: str | bool = False, waits: str | bool = False) -> None:
            """`unless`: why it doesn't apply, which the settings can overrule. `waits`: the refusal to repair first."""
            if not waits and (not unless or name in require):
                return self.rule(name, run)
            self.skip(name, spec, f"waits until this is repaired: {waits}" if waits else str(unless))
            if waits and not self.report.of("refusal"):
                self.report.could_not_run[name] = f"{waits}, and no rule refused that"

        rule("stories", lambda: tasks.stories(spec))
        rule("frontmatter", lambda: frontmatter.check(spec), not frontmatter.applies(spec) and "the spec has no front matter", no_spec)
        declared: graph.Graph | None = None
        ordered: graph.Graph | None = None

        def compile_graph() -> Iterator[Finding]:
            nonlocal declared, ordered
            declared, refused = graph.compile_graph(spec)
            yield from refused
            if declared is not None:
                yield from graph.unassigned(spec, declared)
                ordered, refused = contention.order(spec, declared) if not no_tasks else (declared, [])
                yield from refused
            if ordered is not None and spec.state != "landed":
                yield from graph.pass_edges(spec, ordered)

        rule("workgraph", compile_graph, waits=no_story)
        no_graph = no_story or (ordered is None and "the Work Graph doesn't compile")
        rule("scenario_coverage", lambda: tasks.scenario_coverage(spec), waits=no_story)
        rule("prompt_assembly", lambda: tasks.prompt_assembly(spec, ordered), waits=no_graph)
        rule("slice_coverage", lambda: tasks.slice_coverage(spec, ordered), waits=no_graph or no_tasks)
        blanks = tasks.unfilled(spec)
        rule("slice_contention", lambda: contention.check(spec, declared, ordered, record.writes(spec), any(name == TASKS for name, *_ in blanks)),
             waits=no_graph or no_tasks)
        rule("refinement_record", lambda: record.check(spec, ordered, self.reachable),
             not (had_record or record.has_section(plan)) and "the plan has no Refinement Record", PLAN not in spec.text and f"{PLAN} can't be read")
        rule("sentinels", lambda: tasks.sentinels(spec, blanks))
        rule("anchor_resolution", lambda: citations.anchor_resolution(spec, self.files))
        rule("symbol_anchors", lambda: citations.symbol_anchors(spec, self.files))
        rule("landing_reachability", lambda: citations.landing_reachability(spec, self.report.base, self.on_base, self.ignored),
             self.on_base is None and "there is no base")
        rule("evidence", lambda: evidence.check(spec, gates), waits=no_story)
        if gates is None and not no_story:  # only the look for approximate figures ran
            self.report.ran.remove("evidence")
            self.skip("evidence", spec, "the settings name no gates")

    def reachable(self, name: str) -> bool:
        """Only a hash: a name like HEAD is another commit in another clone."""
        commit = re.fullmatch("[0-9a-f]{7,40}", name) and self.git.commit(name)
        return bool(commit) and any(self.git.contains(tip, commit) for tip in (self.report.base, self.report.sha) if tip)

    def ignored(self, paths: set[str]) -> set[str]:
        """Which of these git ignores. In a merged folder everything comes from a commit, so nothing does."""
        if self.case.root != self.case.repo:
            return set()
        asked = {path: next((str(p) for p in reversed(PurePosixPath(path).parents) if (self.case.root / p).is_symlink()), path) for path in paths}
        ignored = self.git.ignored(set(asked.values()))
        return {path for path, name in asked.items() if name in ignored}
