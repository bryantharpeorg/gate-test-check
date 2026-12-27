# Where specvet decides differently from Ergane, on purpose

Everything else is meant to be the same: rule, level, place and order. `python parity/compare.py ERGANE_CHECKOUT` checks that, by
hand, over all its specs and over damaged ones, and counts each difference by its number here. `tests/test_recorded.py` has a test for each number and needs no Ergane.

| | Ergane | specvet | Why |
|---|---|---|---|
| 1 | The `state:` in the checked file counts. Without a usable one, stale citations are only advice | `landed` or `deferred` counts only if both the base and the checked file say so. Else it is `draft`, so they are refused | A branch must not switch rules off by writing `landed`, or by leaving out a line, and a landed spec that is opened again needs all of them |
| 2 | If no cited file at all can be read, `anchor_resolution` is skipped. Any text in backticks with a colon and a number is a citation | Each such citation is refused, but `localhost:8080` or `09:30` is none: before the colon there has to be a slash or a file ending | A spec that only cites invented files passed |
| 3 | A fault in the text is reported as a fault of `workgraph`, one at a time. What only looks like a story, a requirement, a criterion, a Work Graph or a Refinement Record is passed over; so is the rest of a file after a code fence that never closes. A line at the margin directly under a scenario ends the list | The rule `stories` refuses all of them at once, also a doubled `SC-` number and a spec without any story. `workgraph` and what needs it wait for the repair. A misspelt heading of the record, or a second one, is refused by `refinement_record`, of the graph by `workgraph`. The line at the margin belongs to the item above it, as in Markdown | Stories and requirements were silently left out; an agent needed one round per fault |
| 4 | A fault in another spec's front matter hides this spec's own bad or circular dependency | This spec's own faults are always reported, another spec's never | It was a false pass, and nobody working on this spec can repair the other |
| 5 | `spec.md` or `tasks.md` that is not UTF-8 ends in a crash, and so do some YAML values | A refusal | An agent can repair it |
| 6 | An open question in the Refinement Record is a refusal | A `question`, for a person | An agent would answer it itself |
| 7 | The landing branch, the gates and the default for shared files come from Ergane's manifest. Without one, two stories naming one file are refused | The base is `--base`; the rest comes from `specvet.toml`. Without it two such stories get advice, and `evidence` only looks for approximate figures | No manifest here |
| 8 | `persona` in a Work Graph entry must be a known name, `fixes` in the front matter a list, and the record must say `handoff: declared_gates` and `independent: declared_pipeline`. `slice_contention` in the front matter decides about two stories that name one file | They are accepted and ignored, whatever they say. About shared files only the settings decide | They mean something to Ergane only, and a branch must not overrule the settings |
| 9 | Messages speak of nodes, epics, the roadmap and the factory, and carry the fix in the text | Neutral words; the fix is a field of its own | |
| 10 | A requirement that no story implements is accepted | It is refused | No builder would ever see it, and leaving it out of the Work Graph would be a way to drop it |
| 11 | A citation such as `/etc/hostname:3` or `../x.py:3` is opened | It counts as absent. The same goes for a link that leads out of the repository. A link in place of a spec file is refused | A branch must not make the checker read other files |
| 12 | The record's `reviewed_revision` may be anything that git can resolve in this clone | It must be the hash of a commit that the base or the checked commit contains | Else the same commit passes in one clone and fails in another |

Not there at all: `persona_registry`, `fixes` and `landed_drift` (they read Ergane's own records), the drawing of the graph, and the
report about what the later judge can see.

New: `stories`, `kept_requirements`, `open_questions`, and that a Refinement Record which was there in any earlier version can't be removed.

## Last comparison

2026-12-27, Ergane at b86491cc, `--targets 24`: 5,348 cases. 191,596 findings were the same, and every difference had a number.
Cases by number: 1: 1,004, 2: 113, 3: 973, 4: 23, 5: 72, 6: 36, 7: 20, 8: 103, 10: 177, 11: 24, 12: 22, new rules: 201.

| | Both accept | Both refuse | Only Ergane accepts | Only specvet accepts |
|---|---|---|---|---|
| Its 265 specs as they are | 211 | 36 | 18 | 0 |
| The same as new specs of a branch, also with a heading or a requirement misspelt | 43 | 801 | 202 | 0 |
| Damaged, or with other settings | 1,033 | 2,690 | 187 | 127 |

- The 18 are all `landed`: 16 have a requirement that no story implements (10), two a review against a commit that is not on the base (12).
- As new specs unchanged, 186 are refused that Ergane accepts: number 1 in each, because `landed` or `deferred` on a branch counts as `draft`.
- Where only specvet accepts, it is number 8 in 71 cases, 3 in 42 (a line at the margin) and 7 in 14 (two stories that name one file, without a manifest).
- 73 specs of another repository, given with `--specs`: 7 both accept, 66 both refuse.

It says nothing about how good `stories`, `kept_requirements` and `open_questions` are, which Ergane doesn't have: there the script only checks
that they speak up when the text gives cause.
