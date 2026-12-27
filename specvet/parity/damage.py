"""Ways to break a spec, seeded, so that every run breaks it the same way. Each takes a document and returns it damaged; None deletes it."""
import random
import re

ONE_ITEM = r"^(1\. )\*\*Given\*\*(?:.|\n(?=\s+\S))*"


def one(pattern, new):
    return lambda text: re.sub(pattern, new, text, count=1, flags=re.M)


def front(change):
    def f(text):
        m = re.match(r"\A---\n.*?\n---\n", text, re.S)
        return text if not m else change(m.group(0)) + text[m.end():]
    return f


def front_add(line, drop=None):
    return front(lambda b: (re.sub(drop, "", b) if drop else b)[:-4] + line + "\n---\n")


def graph(change):
    def f(text):
        i = text.find("\n## Work Graph")
        if i < 0:
            return text
        start = text.find("\n", text.find("```", i)) + 1
        end = text.find("```", start)
        return text[:start] + change(text[start:end]) + text[end:]
    return f


def entry(line):
    return graph(one(r"^(\s+)depends_on:", rf"\1{line}\n\1depends_on:"))


def record(change):
    def f(text):
        i = text.find("## Refinement Record")
        return text if i < 0 else text[:i] + change(text[i:])
    return f


def add(line):
    return lambda text: text + "\n" + line + "\n"


def fuzz(seed):
    def f(text):
        r, lines = random.Random(seed), text.split("\n")
        if r.random() < 0.66:
            return "\n".join(line for line in lines if r.random() > 0.06)
        for _ in range(8):
            i, j = r.randrange(len(lines)), r.randrange(len(lines))
            lines[i], lines[j] = lines[j], lines[i]
        return "\n".join(lines)
    return f


STATE = r"(?m)^state:.*"
MODE = r"(?m)^slice_contention:.*\n"
SPEC = {
    "state_missing": front(lambda b: re.sub(STATE + r"\n", "", b)),
    "state_building": front(lambda b: re.sub(STATE, "state: building", b)),
    "state_ready": front(lambda b: re.sub(STATE, "state: ready", b)),
    "state_landed": front(lambda b: re.sub(STATE, "state: landed", b)),
    "state_list": front(lambda b: re.sub(STATE, "state: [ready]", b)),
    "front_gone": front(lambda b: ""),
    "front_unknown_key": front_add("owner: me"),
    "front_dangling": front_add("depends_on_landed: [999-nope]", r"(?m)^depends_on_landed:.*(\n- .*)*"),
    "front_deps_text": front_add("depends_on_landed: 001", r"(?m)^depends_on_landed:.*(\n- .*)*"),
    "front_fixes_text": front_add("fixes: abc", r"(?m)^fixes:.*(\n- .*)*"),
    "front_unclosed": lambda t: t.replace("\n---\n", "\n", 1),
    "front_blank_first": lambda t: "\n\n" + t,
    "front_mark_first": lambda t: "\ufeff" + t,
    "front_bad_yaml": front_add("x: ["),
    "front_bad_date": front_add("x: 2026-13-45"),
    "front_list": front(lambda b: "---\n- a\n---\n"),
    "front_empty": front(lambda b: "---\n---\n"),
    "status_line": front(lambda b: b + "\n**Status**: Deferred\n\n"),
    "mode_order": front_add("slice_contention: order", MODE),
    "mode_advise": front_add("slice_contention: advise", MODE),
    "mode_bogus": front_add("slice_contention: maybe", MODE),
    "graph_gone": lambda t: t.replace("## Work Graph", "## Work Graf"),
    "graph_misspelt": lambda t: t.replace("## Work Graph", "## Work graph"),
    "graph_fr_left_out": graph(one(r"implements: \[(FR-\d+),? ?", "implements: [")),
    "graph_twice": add("## Work Graph\n\n```yaml\nUS1:\n  depends_on: []\n  implements: []\n```"),
    "graph_no_block": lambda t: re.sub(r"(?s)(\n## Work Graph\n).*?```.*?```", r"\1", t),
    "graph_bad_yaml": graph(lambda b: b + "US9: [\n"),
    "graph_list": graph(lambda b: "- a\n- b\n"),
    "graph_entry_text": graph(lambda b: b + "US1: soon\n"),
    "graph_no_depends": graph(one(r"^\s+depends_on:.*\n", "")),
    "graph_no_implements": graph(one(r"^\s+implements:.*\n(\s+- .*\n)*", "")),
    "graph_depends_text": graph(one(r"depends_on: \[.*\]", "depends_on: US1")),
    "graph_unknown_key": entry("owner: me"),
    "graph_itself": graph(one(r"depends_on: \[\]", "depends_on: [US1]")),
    "graph_merge_itself": graph(one(r"depends_on: \[\]", "depends_on: []\n  depends_on_merged: [US1]")),
    "graph_cycle": graph(lambda b: "US1:\n  depends_on: [US2]\n  implements: []\nUS2:\n  depends_on: [US1]\n  implements: []\n"),
    "graph_all_cycle": graph(one(r"depends_on: \[\]", "depends_on: [US2, US3]")),
    "graph_all_parallel": graph(lambda b: re.sub(r"(?m)^(\s+depends_on(?:_merged)?:).*", r"\1 []", b)),
    "graph_pass_edges": graph(lambda b: re.sub(r"(?m)^\s+depends_on:.*\n", "", b).replace("depends_on_merged:", "depends_on:")),
    "graph_extra_story": graph(lambda b: b + "US99:\n  depends_on: []\n  implements: []\n"),
    "graph_story_gone": graph(one(r"^US2:(\n\s+.*)*\n?", "")),
    "graph_unknown_story": graph(one(r"depends_on: \[\]", "depends_on: [US98]\n  depends_on_merged: [US97]")),
    "graph_unknown_fr": graph(one(r"implements: \[", "implements: [FR-999, ")),
    "graph_timeout": entry("timeout: -5"),
    "graph_persona": entry('persona: ""'),
    "graph_persona_named": entry("persona: painter"),
    "graph_concurrent_unknown": entry("concurrent_with: [US77]"),
    "graph_concurrent_itself": entry("concurrent_with: [US1]"),
    "graph_concurrent": graph(one(r"^(US2:\n)", r"\1  concurrent_with: [US1]\n")),
    "graph_concurrent_text": entry("concurrent_with: US2"),
    "graph_merged_text": entry("depends_on_merged: US2"),
    "graph_consumes": entry("consumes: {US1: [factory/config.py]}"),
    "graph_consumes_outside": entry("consumes: {US1: [../x]}"),
    "graph_consumes_text": entry("consumes: US1"),
    "graph_consumes_empty": entry("consumes: {US1: []}"),
    "graph_consumes_all": graph(lambda b: re.sub(r"(?m)^(\s+)depends_on: .*(?:\n\s+depends_on_merged: \[(US\d+)[^\]]*\])?",
                                                lambda m: m[1] + "depends_on: []" + (f"{m[1]}depends_on_merged: [{m[2]}]{m[1]}consumes: {{{m[2]}: [factory/config.py::Persona, a/b.py]}}"
                                                                                    if m[2] else f"{m[1]}consumes: {{}}"), b)),
    "graph_contract": entry(r"kind: contract\n\1consumes: {}"),
    "graph_kind": entry("kind: other"),
    "graph_both_edges": graph(lambda b: re.sub(r"(?m)^(\s+)depends_on: \[(US\d+)[^\]]*\]", r"\1depends_on: [\2]\n\1depends_on_merged: [\2]",
                                              re.sub(r"(?m)^\s+depends_on_merged:.*\n", "", b))),
    "story_no_scenarios": one(r"^\*\*Acceptance Scenarios\*\*:?", "**Scenarios**:"),
    "story_empty_list": one(r"^(\*\*Acceptance Scenarios\*\*:?)$", r"\1\n\nNone yet.\n"),
    "story_no_priority": one(r"^(#+ User Story \d+.*?)\(Priority: P\d\)", r"\1"),
    "stories_all_unreadable": lambda t: re.sub(r"(?m)^(#+ User Story \d+.*?)\(Priority: P\d\)", r"\1", t),
    "story_misspelt": one(r"^#+ User Story (\d+) .*", r"### Story \1"),
    "fr_misspelt": one(r"^- \*\*(FR-\d+)\*\*:", r"* **\1:**"),
    "sc_twice": one(r"^(- \*\*SC-\d+\*\*:.*)$", r"\1\n\1"),
    "scenario_line_at_margin": one(r"^2\. \*\*Given\*\*", "Some prose.\n2. **Given**"),
    "fence_open": add("```"),
    "fr_twice": one(r"^(- \*\*FR-\d+\*\*:.*)$", r"\1\n\1"),
    "fr_no_must": lambda t: t.replace("MUST", "should").replace("SHALL", "should"),
    "scenario_no_steps": lambda t: re.sub(r"\*\*(Given|When|Then|And)\*\*", r"\1", t, count=4),
    "scenario_indented": one(r"^2\. \*\*Given\*\*", "   2. **Given**"),
    "scenario_after_prose": one(r"^2\. \*\*Given\*\*", "Some prose.\n\n2. **Given**"),
    "scenario_bracket": one(r"^2\. \*\*Given\*\*", "2) **Given**"),
    "step_after_prose": one(r"^2\. \*\*Given\*\*", "Some prose.\n\n**Then** it holds.\n\n2. **Given**"),
    "shown_live": lambda t: re.sub(r"\*\*Then\*\*", "**Then** the page looks correct in the browser and", t, count=2),
    "shown_only_live": one(ONE_ITEM, r"\1**Given** a server, **When** it runs, **Then** the user sees the list on screen"),
    "shown_by_gate": one(ONE_ITEM, r"\1**Given** a server, **When** it runs, **Then** the test gate shows the user sees the list on screen"),
    "command": one(ONE_ITEM, r"\1**Given** a tree, **When** built, **Then** `cargo doc --no-deps` builds without warnings"),
    "command_of_gate": one(ONE_ITEM, r"\1**Given** a tree, **When** built, **Then** `uv run python -m scripts.ci_evidence.parallel_gate` passes"),
    "command_scripts": one(ONE_ITEM, r"\1**Given** a tree, **When** built, **Then** `CI=1 npm run lint` and `uv tool run ruff check .` report no errors"),
    "approximate": one(ONE_ITEM, r"\1**Given** a run, **When** timed, **Then** it takes roughly 40 s, toward the ~2m40s target"),
    "cite_absent": add("See `nope/none.py:3` and `factory/config.py:41`."),
    "cite_past_end": add("See `factory/config.py:999999`."),
    "cite_backwards": add("See `factory/config.py:60-40`, then `:12-9`."),
    "cite_bare": add("## New\n\nSee `:12` and `:3-9`."),
    "cite_bare_after": add("## New\n\nSee `factory/config.py:33`.\n\nThen `:32` and\n`:999990-999999`."),
    "cite_blank": add("See `factory/config.py:32`."),
    "cite_outside": add("See `/etc/hostname:999` and `../../../../../../../../etc/hostname:998`."),
    "cite_symbol": add("See `factory/config.py:33` — `load_personas`, `factory/config.py:33` --\n`Persona.nothing` and `factory/config.py:33` – `NoSuch.thing`."),
    "cite_only_invented": lambda t: re.sub(r"`([\w./-]+)(:\d+(?:-\d+)?)`", r"`invented/\1\2`", t),
    "blanks": add("ERGANE-TODO: fill this in\n\n- [ ] later, ERGANE-TODO: x\n\n```\nERGANE-TODO: quoted\n```"),
    "empty": lambda t: "",
    "windows_lines": lambda t: t.replace("\n", "\r\n"),
}
BAD_RECORD = """
## Refinement Record

```yaml
version: 2
reviewed_revision: deadbeef
stories:
  US1:
    tests: []
    writes: ['../x', '/abs', 'a\\\\b']
    shared_writes: [{path: a.py, other_spec: nope, other_story: US1, disposition: whatever, reason: r}]
    checks: {development: [], handoff: x, independent: y, release: [ok]}
    preserved_behavior: []
    open_questions: ['which colour?', 'token: abc123 what?']
```
"""
PLAN = {
    "deleted": None,
    "record_gone": lambda t: t.replace("## Refinement Record", "## Record"),
    "record_misspelt": lambda t: t.replace("## Refinement Record", "## Refinement record"),
    "record_other_words": record(lambda b: b.replace("declared_gates", "none").replace("declared_pipeline", "none")),
    "record_name": record(one(r"^reviewed_revision:.*", "reviewed_revision: HEAD")),
    "fence_open": add("```"),
    "record_twice": add("## Refinement Record\n\n```yaml\nversion: 1\n```"),
    "record_all_wrong": lambda t: re.sub(r"(?s)## Refinement Record.*", "", t) + BAD_RECORD,
    "record_version": record(one(r"^version:.*", "version: true")),
    "record_revision": record(one(r"^reviewed_revision:.*", "reviewed_revision: 0000000000")),
    "record_revision_number": record(one(r"^reviewed_revision:.*", "reviewed_revision: 12")),
    "record_unknown_key": record(one(r"^version:", "owner: me\nversion:")),
    "record_same_key": record(one(r"^version: 1", "version: 1\nversion: 1")),
    "record_anchor": record(one(r"^version: 1", "version: &a 1")),
    "record_tag": record(one(r"^version: 1", "version: !!int 1")),
    "record_bad_yaml": record(one(r"^version: 1", "version: [")),
    "record_number_key": record(one(r"^version: 1", "version: 1\n7: x")),
    "record_story_gone": record(one(r"^(\s+)US1:", r"\1US88:")),
    "record_question": record(one(r"open_questions: \[\]", "open_questions: ['which of the two?']")),
    "record_missing_test": record(lambda b: b.replace("tests/", "testz/")),
    "record_test_new": record(lambda b: b.replace("status: existing", "status: new")),
    "record_test_wrong": record(lambda b: b.replace("status: existing", "status: maybe").replace("disposition: preserve", "disposition: keep")),
    "record_ordered": record(lambda b: b.replace("disposition: concurrent", "disposition: merge_order")),
    "record_concurrent": record(lambda b: b.replace("disposition: merge_order", "disposition: concurrent")),
    "record_owner": record(lambda b: re.sub(r"disposition: (merge_order|concurrent)", "disposition: integration_owner", b)),
    "record_other_story": record(lambda b: re.sub(r"other_story: \S+", "other_story: US77", b)),
    "record_other_spec": record(lambda b: re.sub(r"other_spec: \S+", "other_spec: 001-usage-tracking", b)),
    "record_no_spec": record(lambda b: re.sub(r"other_spec: \S+", "other_spec: 999-nope", b)),
    "record_no_writes": record(one(r"^(\s+)writes:(\n\s+- .*)+", r"\1writes: []")),
    "record_flow": record(lambda b: b.replace("stories:", "stories: {}\nx:", 1)),
    "record_no_label": record(lambda b: b.replace("```yaml", "```", 1)),
    "record_unclosed": record(lambda b: re.sub(r"(?m)^```\s*$", "", b)),
    "cite_absent": add("See `factory/gone.py:3`."),
}
TASKS = {
    "deleted": None,
    "no_phases": lambda t: re.sub(r"User Story (\d+)", r"Story \1", t),
    "phases_shifted": lambda t: re.sub(r"User Story (\d+)", lambda m: f"User Story {int(m[1]) + 1}", t),
    "blanks": lambda t: re.sub(r"(?m)^(- \[ ?.?\] T\d+)", r"\1 ERGANE-TODO: x", t, count=3),
    "tags_swapped": lambda t: t.replace("[US1]", "[US#]").replace("[US2]", "[US1]").replace("[US#]", "[US2]"),
    "no_scenarios_named": lambda t: re.sub(r"US\d+-S\d+", "scenario", t),
    "one_file": lambda t: re.sub(r"(?m)^(- \[.?\] T\d+)", r"\1 edit factory/config.py", t),
    "no_files": lambda t: re.sub(r"[\w/]+\.py", "the module", t),
    "fr_moved": lambda t: t.replace("FR-001", "FR-777"),
    "fr_elsewhere": lambda t: re.sub(r"FR-\d+", "FR-002", t),
    "orphans": add("## Verification\n\n- [ ] T901 run it\n- [ ] T902 [US1] check"),
    "new_file_named": add("Edit README.md, factory/new_thing.py and tests/test_x.py"),
    "empty": lambda t: "",
}
def not_text(text):
    return text.encode() + b"\xff\xfe\n"


for documents in (SPEC, PLAN, TASKS):
    documents["not_utf8"] = not_text
CASES = [(name, label, change) for name, damages in (("spec.md", SPEC), ("plan.md", PLAN), ("tasks.md", TASKS)) for label, change in damages.items()]
CASES += [(name, f"fuzz{i}", fuzz(f"{name}{i}")) for name in ("spec.md", "plan.md", "tasks.md") for i in range(6)]
