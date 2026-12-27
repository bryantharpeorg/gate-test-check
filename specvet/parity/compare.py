"""Compares specvet with an Ergane checkout: the same specs, whole, new on a branch, and damaged on purpose. Run by hand; nothing
needs it.

    PYTHON parity/compare.py ERGANE [--specs REPO] [--targets 12] [--part 1/1] [--jobs 4] [--show 20]

PYTHON must have PyYAML and what Ergane itself imports. Nothing is written into ERGANE or REPO: each worker breaks its own clone.
Rule, level, place and order have to agree, and the words after the list WORDS. What still differs needs a number from DIFFERENCES.md,
or `new` for a rule that Ergane lacks, and the numbers have to say why one of the two accepts what the other refuses. A number
is only given for what the documents themselves show, not because specvet says so.
"""
import argparse
import collections
import json
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
sys.dont_write_bytecode = True
warnings.simplefilter("ignore")

import yaml  # noqa: E402

import damage  # noqa: E402
from specvet.check import check  # noqa: E402

LEFT_OUT = {"persona_registry", "fixes", "landed_drift"}  # they read Ergane's own records
NAMES = {"workgraph_derivation": "workgraph", "sentinel": "sentinels"}
WAITING = {"prompt_assembly", "slice_coverage", "slice_contention", "refinement_record", "workgraph"}  # they need a graph
# What difference 3 is about, looked for without specvet's reader: a line at the margin directly under an item, and what looks like one.
LAZY = re.compile(r"\n(\d+\. | +\S).*\n(?!\d+\. |[-*#|>`<])\S")
UNREAD = re.compile(r"story\W*\d|\bUS\W?\d|(FR|SC)[\W_]?\d|```|~~~|\n(===|---)", re.I)

# Ergane's words -> specvet's. An empty right side is a part that specvet leaves out.
WORDS = [(re.compile(old), new) for old, new in [
    (r"^[\w.-]+: \[\w+\] ", ""), (r"^((US|FR-)\d+(-S\d+)?: )?\[\w+\] ", ""), (r"^refinement_record: ", ""),
    (r"^US\d+: (?=spec\.md:)", ""), (r"^((spec|plan|tasks)\.md):\d+:? ", ""),
    (r"^(US\d+-S\d+: )+", ""), (r"^(plan|tasks)\.md: (?=cannot|node)", ""), (r"node 'us\d+': ", ""), (r"^spec\.md: (?=node)", ""),
    (r"frontmatter", "front matter"),
    (r" \(a spec with no front matter reads 'draft', .*", ""), (r" — only the system may say 'building'; .*", ""),
    (r"spec directory in this corpus", "spec folder here"), (r"spec dirs", "spec folders"), (r"finding keys", "names"),
    (r"so the roadmap reads this spec as `draft` and ignores every key in it", "so this spec counts as draft and every key in it is ignored"),
    (r"; the roadmap reads only the front matter, so ", ", and only the front matter counts. "),
    (r"persona, |'persona', |, 'fixes', 'slice_contention'|(?<=depends_on_landed), fixes, slice_contention", ""), (r"`depends_on_landed` and `fixes` among", "and `depends_on_landed` among"),
    (r"dispatched", "started"), (r"does not resolve locally in the target repository", "is no commit that the base or this branch contains"),
    (r"a graph node for", "a graph entry for"), (r" — every story is a node, and an undeclared one would .*", ""),
    (r"; it is a list \(which may be empty\), never an implied one .*", ""),
    (r" — the waiver would apply to nothing .*", ""),
    (r"an edge gates on either verification or merge, never both \(FR-009\)", "an edge waits for either verification or merge, never both"),
    (r"^the spec itself does not parse \([^(]*\(line \d+\): (.*)\), so there is no story list to compile a graph against", r"\1"),
    (r"cannot gate a node", "can't be checked"),
    (r"task slices", "task phases"), (r"task slice cut for", "task phase of"), (r"task slice", "task phase"), (r"story's slice", "story's phase"),
    (r"'s slice \(", "'s phase ("),
    (r" \((?:not )?declared in [^)]*\)", ""),
    (r"the node building", "the builder of"), (r"reach no node", "reach no builder"), (r"no node is shown", "no builder is shown"),
    (r"the operator works", "someone works"),
    (r"(so|which) this node", r"\1 this story"), (r" \((?:069-US2 )?FR-0\d\d\)", ""),
    (r"^\S*/((?:spec|plan|tasks)\.md) is missing", r"\1 is missing"),
    (r"cannot read \S*/((?:plan|tasks)\.md): \[Errno 2\].* — no node of this epic can be handed a prompt until it is there",
     r"\1 is missing; no story can be handed to a builder until it is there"),
    (r"^US\d+\.shared_writes\[\d+\]: (?=cross-spec (?:shared|landing))", ""), (r"(corpus input|front matter) not checked", "not checked"),
    (r"cannot read \S*/(plan\.md): 'utf-8' codec .* in position (\d+): .* — no node of this epic can be handed a prompt until it is there",
     r"\1 is not valid UTF-8 (byte \2); no story can be handed to a builder until it is there"),
    (r"target-relative", "repository-relative"), (r"the target repository", "this repository"), (r" as `named_files` reads it", ""),
    (r"not ready to derive", "a blank still to fill in"),
    (r"`cited symbol (.*?)` in", r"cited symbol `\1` in"),
    (r"the gates this repository declares", "the gates in the settings"), (r"no declared gate", "no such gate"),
    (r"no gate \S+ declares \(([^)]*)\) names", r"no gate in the settings (\1) names"), (r"in the manifest", "in the settings"),
    (r"no gate this repository declares \(([^)]*)\) measures", r"no gate in the settings (\1) measures"),
    (r"this repository declares no gate that could", "the settings name no gate that could"), (r"It is not refused — its scenario names", "Its scenario names"),
    (r"diff will carry — but the", "diff will carry but the"), (r"nothing else, so the committed", "nothing else. The committed"),
    (r"\S+ declares no gates, so", "the settings name no gates, so"), (r"declare in \S+ a gate that", "Add to the settings a gate that"),
    (r"This checkout is on \S+\. ", ""),
    (r"no gate \S+ declares names", "no gate in the settings (none) names"),
    (r"To make it provable: name a declared gate", "Name a gate"), (r"To make it provable: ", ""), (r"It is not refused, but a judge", "A judge"),
    (r"worktree is cut from the landing branch", "WORKTREE"), (r"starts from the base branch", "WORKTREE"),
    (r"'s WORKTREE", " WORKTREE"),
    (r"the landing branch \S+ \((\w+)\)", r"the base (\1)"), (r"re-author this against the landing branch", "rewrite this against the base"),
    (r"has not landed: changing a landed story's .*", "has not been built"),
]]


def words(text):
    text = " ".join(text.split())
    for old, new in WORDS:
        text = old.sub(new, text)
    return " ".join(re.findall(r"[^\W_]+", text)).lower()


Row = collections.namedtuple("Row", "rule level place key said text")  # said: the ways it may be worded


def from_ergane(folder, repo):
    """(rows, layers that ran), or the error it ended with."""
    from factory.spec import validate_spec

    try:
        report = validate_spec(folder, target_repo=str(repo), specs_root=str(folder.parent))
    except Exception as error:
        return [Row("crash", "", "", "", (), f"{type(error).__name__}: {error}")], set()
    found = [(f.layer, f.severity, f.message) for f in report.findings] + [(f.layer, "note", f.message) for f in report.information]
    evidence = report.judge_evidence.as_dict()["warnings"] if report.judge_evidence else []
    found += [("evidence", "advisory", f"{w['scenario_id']}: {w['message']}") for w in evidence]
    found += [(s["layer"], "note" if s["reason"].startswith("cross-spec") else "skipped", s["reason"]) for s in report.skipped]
    rows = []
    for rule, level, text in found:
        if rule in LEFT_OUT:
            continue
        # a finding with a list of faults is one finding for each here
        for one in re.split(r"\n  - ", text)[1:] if "rejected):\n" in text else [text]:
            place = re.match(r"(?:spec|plan|tasks)\.md:\d+", one)
            key = re.match(r"((?:US|FR-)\d+(?:-S\d+)?): |(?:\w+\.md: )?node '(us\d+)'", one)
            rows.append(Row(NAMES.get(rule, rule), level, place[0] if place else "", (key[1] or key[2]).upper() if key else "", (words(one),), one))
    return rows, {NAMES.get(c, c) for c in report.checked} - LEFT_OUT


def from_specvet(report):
    return [Row(f.rule, f.level, f"{(f.path or '').rpartition('/')[2]}:{f.line}", f.key or "", (words(f.message), words(f"{f.message} {f.fix}")),
                f"{f.message} | {f.fix}") for f in report.findings]


def same(e, v, level=True):
    return (e.rule == v.rule and (e.level == v.level or not level) and (not e.place or e.place == v.place) and (not e.key or e.key == v.key)
            and e.said[0] in v.said)


def compare(folder, repo, settings, variant):
    """(findings that agree, difference numbers, what nothing explains, whether each accepts) for one spec as it is on disk now."""
    old, ran = from_ergane(folder, repo)
    report = check(repo, [f"specs/{folder.name}"], base="origin/HEAD", settings=settings)
    new = from_specvet(report)
    pairs, left = [], list(enumerate(old))
    for v in new[:]:
        if hit := next(((i, e) for i, e in left if same(e, v)), None):
            left.remove(hit)
            pairs.append((hit[0], v))
            new.remove(v)
    unexplained = []
    for channel in ("note", "evidence", ""):  # Ergane reports these three apart, each in its own order
        order = [i for i, v in pairs if channel == ("note" if v.level == "note" else "evidence" if (v.rule, v.level) == ("evidence", "advisory") else "")]
        if order != sorted(order):
            unexplained.append(f"order: {[(old[i].rule, old[i].text[:150]) for n, i in enumerate(order) if n and order[n - 1] > i or n + 1 < len(order) and order[n + 1] < i]}")
    now, before = ({name: read(name) for name in ("spec", "plan", "tasks")} for read in (
        lambda name: (folder / f"{name}.md").read_bytes().decode("utf-8", "replace") if (folder / f"{name}.md").is_file() else "",
        lambda name: subprocess.run(["git", "-C", str(repo), "show", f"origin/HEAD:specs/{folder.name}/{name}.md"], capture_output=True).stdout.decode("utf-8", "replace")))
    state, was = (front(read["spec"]).get("state") for read in (now, before))
    how = front(now["spec"]).get("slice_contention")
    context = argparse.Namespace(repo=repo, old=[e for _, e in left if e.level != "skipped"], new=new, now=now, before=before,
                                 skipped={e.rule: e.text for _, e in left if e.level == "skipped"}, variant=variant,
                                 # Whether Ergane, which reads the one in the file, goes by the same state as specvet.
                                 same_state=state in ("draft", "ready") or was == state == "landed" or state == "deferred" and was in ("landed", "deferred"),
                                 same_mode=how in (None, tomllib.loads(settings.read_text(encoding="utf-8")).get("contention", "advise")),
                                 misread=any(e.rule == "crash" or "does not parse" in e.text for e in old))
    numbers = []
    # A pair that differs in one respect only is one difference, so it is looked for before what stands alone.
    for e in context.old[:]:
        for v in new:
            if number := pair(e, v, context):
                numbers.append(number)
                context.old.remove(e)
                new.remove(v)
                break
    for side, rows, explain in (("ergane", context.old, only_ergane), ("specvet", new, only_specvet)):
        for row in rows:
            number = explain(row, context)
            numbers += [number] if number else []
            unexplained += [] if number else [f"only {side}: {row.rule} {row.level} {row.place} {row.key}: {row.text}"]
    for rule in ran - set(report.ran):
        why = report.not_applicable.get(rule, "").partition(": ")[2]
        if rule == "frontmatter" and not re.match(r"\ufeff?\s*---", now["spec"]):
            continue  # nothing to look at, which Ergane calls checked
        number = 3 if context.misread and "a story or a requirement can't be read" in why else 7 if (rule, why) == ("evidence", "the settings name no gates") else None
        numbers += [number] if number else []
        unexplained += [] if number else [f"{rule} did not run: {why}"]
    unexplained += [f"could not run: {report.could_not_run}"] if report.could_not_run else []
    accepts = not any(e.level in ("refusal", "") for e in old), report.result == "accepted"
    if accepts[0] != accepts[1] and not numbers:
        unexplained.append(f"verdict: Ergane {'accepts' if accepts[0] else 'refuses'}, specvet says {report.result}")
    return len(pairs), numbers, unexplained, collections.Counter(f"{v.rule} {v.level}" for _, v in pairs), accepts


def front(text):
    try:
        return dict(yaml.safe_load(re.match(r"---\n(.*?)\n---", text, re.S)[1]))
    except Exception:
        return {}


def no_file(row, c):
    """Whether a row is about something in backticks that doesn't look like a file, so that specvet doesn't take it for a citation, or
    about a bare `:12` below one."""
    document, _, line = row.place.partition(":")
    lines = c.now[document[:-3]].split("\n")[:int(line)] if line.isdigit() else []
    section = "\n".join(lines[max((n for n, text in enumerate(lines) if text.startswith("#")), default=0):])
    where = section if lines and "`:" in lines[-1] else re.sub(r"^\w+\.md:\d+:? ", "", row.text).partition("` ")[0] + "`"
    return any(re.search(r"\s|://", path) or "/" not in path and not re.search(r"\.[A-Za-z]\w*$", path) for path in re.findall(r"`([^`]+?):\d+(?:-\d+)?`", where))


def pair(e, v, c):
    if {e.level, v.level} == {"advisory", "refusal"} and same(e, v, level=False) and not c.same_state:
        return 1
    if "does not parse" in e.text and v.rule == "stories" and e.said[0] in v.said:
        return 3
    if e.rule == v.rule == "scenario_coverage" and e.level == v.level and e.key in ("", v.key) and LAZY.search(c.now["spec"]):
        return 3  # the lists end elsewhere, so other scenarios are left over
    if "record fence is not closed" in e.text and (e.rule, e.level) == (v.rule, v.level) and "fence" in v.text and any(
            line.lstrip().startswith("```") for now, before in zip(c.now["plan"].split("\n"), c.before["plan"].split("\n")) if now != before for line in (now, before)):
        return 3  # a damaged fence, which `stories` names too
    if "unresolved questions remain" in e.text and v.rule == "open_questions":
        return 6
    if (e.level, v.level) == ("refusal", "advisory") and e.rule == v.rule == "slice_contention" and "manifest" in e.text:
        return 7
    if "missing keys" in e.text and "missing keys" in v.text and re.search("handoff|independent", e.text):
        return 8
    if re.search("past end of file|absent file|is blank", e.text) and "outside the repository" in v.text and e.rule == v.rule and e.place == v.place:
        return 11
    return None


def only_ergane(row, c):
    if row.rule == "crash":
        return 5
    if row.rule in WAITING and not c.same_mode:
        return 8
    if row.rule == "anchor_resolution" and no_file(row, c):
        return 2
    if re.search("'persona' must be|is not in the persona registry|'fixes' must be|'slice_contention' must be|'declared_gates'|'declared_pipeline'", row.text):
        return 8
    if "missing keys" in row.text and re.search(r"missing keys (handoff|independent)(, independent)?(;|$)", row.text):
        return 8
    if row.rule == "evidence" and c.variant == "no_gates":
        return 7
    if row.rule in ("workgraph", "slice_coverage", "slice_contention") and row.level == "advisory" and not c.same_state:
        return 1
    if "after the scenario list has ended" in row.text or "indented into the one above" in row.text:
        return 3 if LAZY.search(c.now["spec"]) else None
    return None


def only_specvet(row, c):
    if any(e.rule == "crash" for e in c.old) or "is not valid UTF-8" in row.text and "\ufffd" in "".join(c.now.values()):
        return 5
    if row.rule == "stories":
        document, line = row.place.split(":")
        lines = c.now[document[:-3]].split("\n")
        if "holds no user story" in row.text:
            unfenced = re.sub(r"(?ms)^ *(```|~~~).*?(^ *\1 *$|\Z)", "", c.now["spec"])
            return 3 if not re.search(r"(?m)^#+ +User Story \d+ *[-–—].*\(Priority: P\d+\)", unfenced) else None
        return 3 if c.misread or c.now != c.before and line.isdigit() and UNREAD.search("\n".join(lines[int(line) - 1:int(line) + 1])) else None
    if row.rule == "open_questions":
        return 6 if row.text.partition(" | ")[0].partition(": ")[2].partition(": ")[2] in " ".join(c.now["plan"].split()) else None
    if row.rule == "kept_requirements":
        return "new" if c.before["spec"] and c.now["spec"] != c.before["spec"] else None
    if row.rule == "frontmatter" and c.variant == "broken_neighbour":
        return 4
    if row.rule == "anchor_resolution" and (row.rule in c.skipped or no_file(row, c)):
        return 2
    if row.rule in WAITING and not c.same_mode:
        return 8
    if "exactly one `## Work Graph` section" in row.text:
        return 3 if len(re.findall(r"(?im)^\s*#+ .*work\W*graph", c.now["spec"])) > 1 else None
    if row.rule == "refinement_record" and "legacy absence" in c.skipped.get(row.rule, ""):
        return "new" if "## Refinement Record\n" in c.before["plan"] else 3 if re.search("(?i)#.*refinement.record", c.now["plan"]) else None
    if "no story implements" in row.text:
        listed = re.findall(r"(?m)^\s+implements:(.*(?:\n\s*- .*)*)", c.now["spec"].partition("\n## Work Graph")[2])
        return 10 if row.key not in " ".join(listed) else None
    if "is no commit that the base or this branch contains" in row.text:
        revision = re.search(r"(?m)^reviewed_revision: *['\"]?([^'\"\s]+)", c.now["plan"])[1]
        known = [subprocess.run(["git", "-C", str(c.repo), "merge-base", "--is-ancestor", revision, tip], capture_output=True).returncode == 0 for tip in ("origin/HEAD", "HEAD")]
        return 12 if not any(known) or not re.fullmatch("[0-9a-f]+", revision) else None
    if row.rule in WAITING and row.level != "refusal" and not c.same_state:
        return 1
    if any("persona" in e.text and row.rule in WAITING or "'fixes' must be" in e.text and row.rule == "frontmatter" for e in c.old):
        return 8  # Ergane stops there
    if row.rule == "refinement_record" and any("the spec itself" in e.text or "does not parse" in e.text for e in c.old):
        return 3
    return None


VARIANTS = {  # another Ergane manifest, and the settings that say the same
    "order": ("slice_contention: order", 'contention = "order"'),
    "no_gates": ("gates: {}", 'require = ["evidence"]'),
    "no_manifest": (None, None),
    "unlanded": ("", ""),
    "broken_neighbour": ("", ""),
}


def settings_for(manifest, extra=""):
    gates = {name: gate if isinstance(gate, str) else gate["command"] for name, gate in (manifest.get("gates") or {}).items()}
    lines = ['todo_marker = "ERGANE-TODO:"', extra, "[gates]", *(f"{json.dumps(name)} = {json.dumps(command)}" for name, command in gates.items())]
    return "\n".join(lines)


def git(repo, *args, **kw):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True, **kw).stdout.strip()


def work(job):
    ergane, specs, shard, shards, targets = job
    sys.path.insert(0, str(ergane))
    total = dict(cases=0, unchanged=0, agree=0, numbers=collections.Counter(), layers=collections.Counter(), verdicts=collections.Counter(), differ=[], unexplained=[])
    with tempfile.TemporaryDirectory(prefix="parity-") as tmp:
        os.chdir(tmp)  # Ergane leaves an empty `.ergane` in the folder it is started in
        repo, settings = Path(tmp).resolve() / "clone", Path(tmp) / "settings.toml"
        subprocess.run(["git", "clone", "-q", "--shared", str(specs), str(repo)], check=True)
        manifest = repo / "ergane.yaml"
        plain = manifest.read_text(encoding="utf-8")
        loaded = yaml.safe_load(plain)
        settings.write_text(settings_for(loaded), encoding="utf-8")
        head, remote = git(repo, "rev-parse", "HEAD"), git(repo, "symbolic-ref", "refs/remotes/origin/HEAD")

        def case(label, folder, variant=None):
            agree, numbers, unexplained, layers, accepts = compare(folder, repo, settings, variant)
            kind = label.split()[1].strip(",")
            total["verdicts"][kind if kind in ("whole", "new") else "damaged", *accepts] += 1
            if accepts[0] != accepts[1] and kind in ("whole", "new"):
                total["differ"].append(f"{label} ({front((folder / 'spec.md').read_text('utf-8', 'replace')).get('state')}): only {'Ergane' if accepts[0] else 'specvet'} accepts, {sorted(map(str, set(numbers)))}")
            total["cases"] += 1
            total["agree"] += agree
            total["numbers"].update(set(numbers))
            total["layers"].update(layers)
            total["unexplained"] += [f"{label}: {text}" for text in unexplained]

        folders = sorted(path for path in (repo / "specs").iterdir() if path.is_dir())
        for folder in folders[shard::shards]:
            case(f"{folder.name} whole", folder)
            # The same as a spec that only the branch has: the base is a commit without it, the branch adds it.
            tree = git(repo, "rev-parse", "HEAD^{tree}")
            git(repo, "rm", "-rq", "--cached", f"specs/{folder.name}")
            without = git(repo, "commit-tree", "-p", "HEAD", "-m", "without", git(repo, "write-tree"))
            git(repo, "update-ref", remote, without)
            git(repo, "reset", "-q", git(repo, "commit-tree", "-p", without, "-m", "with", tree))
            for made in ("as it is", "graph_misspelt", "story_misspelt", "fr_misspelt"):
                good = (folder / "spec.md").read_text(encoding="utf-8")
                bad = good if made == "as it is" else damage.SPEC[made](good)
                if bad != good or made == "as it is":
                    (folder / "spec.md").write_text(bad, encoding="utf-8")
                    case(f"{folder.name} new, {made}", folder)
                    (folder / "spec.md").write_text(good, encoding="utf-8")
            git(repo, "update-ref", remote, head)
            git(repo, "reset", "-q", head)
        full = [f for f in folders if (f / "plan.md").is_file() and (f / "tasks.md").is_file()]
        recorded = [f for f in full if "\n## Refinement Record" in (f / "plan.md").read_text(encoding="utf-8")]
        others = [f for f in full if f not in recorded]
        half = targets // 2
        chosen = recorded[:: max(len(recorded) // max(half, 1), 1)][:half] + others[:: max(len(others) // max(half, 1), 1)][:half]
        for number, (folder, (name, label, change)) in enumerate((f, d) for f in chosen for d in damage.CASES):
            if number % shards != shard:
                continue
            good = (folder / name).read_bytes()
            bad = None if change is None else change(good.decode("utf-8"))
            bad = bad.encode("utf-8") if isinstance(bad, str) else bad
            if bad == good:
                total["unchanged"] += 1
                continue
            (folder / name).unlink() if bad is None else (folder / name).write_bytes(bad)
            case(f"{folder.name} {name} {label}", folder)
            (folder / name).write_bytes(good)
        for variant, (line, setting) in VARIANTS.items() if chosen else ():
            if variant == "unlanded":  # the base has lost files that the checkout still has
                gone = [path for n, path in enumerate(git(repo, "ls-files", "factory", "tests").splitlines()) if n % 2]
                git(repo, "rm", "-q", "--cached", "--pathspec-from-file=-", input="\n".join(gone))
                git(repo, "update-ref", remote, git(repo, "commit-tree", "-p", "HEAD", "-m", "x", git(repo, "write-tree")))
                git(repo, "reset", "-q")
            elif variant == "broken_neighbour":
                other = next(f for f in others if f not in chosen) / "spec.md"
                other.write_text(damage.SPEC["front_unknown_key"](other.read_text(encoding="utf-8")), encoding="utf-8")
            elif line is None:
                manifest.unlink()
                (repo / "factory.yaml").unlink()
            else:
                text = re.sub(r"(?m)^gates:.*\n([ #].*\n|\n)*", "", plain) if variant == "no_gates" else plain
                manifest.write_text(text + "\n" + line + "\n", encoding="utf-8")
            without = {} if variant in ("no_gates", "no_manifest") else loaded
            settings.write_text(settings_for(without, setting or ""), encoding="utf-8")
            for folder in chosen[shard::shards]:
                good = (folder / "spec.md").read_text(encoding="utf-8")
                for made, change in {"as it is": lambda t: t, **{k: damage.SPEC[k] for k in ("state_ready", "graph_all_parallel", "shown_only_live", "command", "front_dangling")}}.items():
                    (folder / "spec.md").write_text(change(good), encoding="utf-8")
                    case(f"{folder.name} {variant}, {made}", folder, variant)
                (folder / "spec.md").write_text(good, encoding="utf-8")
            git(repo, "checkout", "-q", "--", ".")
            git(repo, "update-ref", remote, head)
        os.chdir("/")  # the folder goes now
    return total


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ergane", type=Path)
    p.add_argument("--specs", type=Path, help="a checkout whose specs to compare, with its own ergane.yaml (default: ERGANE)")
    p.add_argument("--targets", type=int, default=12, help="how many specs to damage")
    p.add_argument("--part", default="1/1", help="2/5 does the second fifth of the cases")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--show", type=int, default=20, help="how many unexplained differences to print")
    args = p.parse_args()
    start = time.time()
    with multiprocessing.Pool(args.jobs) as pool:
        part, of = map(int, args.part.split("/"))
        parts = pool.map(work, [(args.ergane.resolve(), (args.specs or args.ergane).resolve(), n, args.jobs * of, args.targets) for n in range(args.jobs * (part - 1), args.jobs * part)])
    cases, unchanged, agree = (sum(part[key] for part in parts) for key in ("cases", "unchanged", "agree"))
    numbers, layers, verdicts = (sum((part[key] for part in parts), collections.Counter()) for key in ("numbers", "layers", "verdicts"))
    unexplained = [text for part in parts for text in part["unexplained"]]
    print(f"{cases} cases ({unchanged} damages changed nothing and were left out), {time.time() - start:.0f} s")
    print(f"{agree} findings are the same in both: " + ", ".join(f"{name} {n}" for name, n in sorted(layers.items())))
    print("cases with a difference that DIFFERENCES.md lists: " + ", ".join(f"number {name}: {n}" for name, n in sorted(numbers.items(), key=str)))
    for kind in ("whole", "new", "damaged"):
        both, ergane, specvet, none = (verdicts[kind, *accepts] for accepts in ((True, True), (True, False), (False, True), (False, False)))
        print(f"{kind}: accepted by both {both}, refused by both {none}, accepted only by Ergane {ergane}, accepted only by specvet {specvet}")
    print(*(f"  {text}" for part in parts for text in part["differ"]), sep="\n")
    print(f"differences that nothing explains: {len(unexplained)}")
    shapes = {}
    for text in unexplained:
        shapes.setdefault(re.sub(r"[\d]+|`[^`]*`", "#", text.partition(": ")[2])[:90], []).append(text)
    for texts in list(shapes.values())[: args.show]:
        print(f"  {len(texts)} like: {texts[0][:900]}")
    sys.exit(bool(unexplained))


if __name__ == "__main__":
    main()
