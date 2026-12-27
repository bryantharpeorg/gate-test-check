# specvet: the contract

A spec judge. It decides whether a written specification is ready to build, the way a test suite decides about code.
It is a stand-alone Python library with one command. It needs Python 3.11, git and PyYAML. It never needs Ergane: no import,
install, settings file, record, environment variable, or word in a message. (The name is provisional.)

Its scripted rules are Ergane's spec validation rules, moved out. As in Ergane, a spec needs a `## Work Graph`: it tells each builder which
requirements are theirs. A plain Spec Kit trio is refused with a small example of what to add. Its AI judge is new; Ergane has none for specs.

## Who decides what

| Part | Decides | Never does |
|---|---|---|
| `specvet check` | scripted rules; same commits, same answer | network, model, clock, running code from the repository |
| `specvet judge` | a model answers fixed questions; a script checks every quote and counts | block on an unproven or unconfirmed finding |
| the loop | who works next: an agent, or a person | judge anything |
| the person | product choices, dropping a requirement, merging | |

## Command

    specvet check [SPEC_DIR ...] [--repo DIR=.] [--base REF] [--head COMMIT] [--story FILE] [--settings FILE] [--out FILE]
    specvet judge  the same, plus --ask COMMAND --model ID [--previous FILE]
    specvet stories SPEC_DIR [--repo DIR=.] [--commit REF]    prints a JSON list of story.json drafts for the code loop
    specvet guide                                             instructions for an agent that writes or repairs specs

| Exit | `result` | Who acts |
|---|---|---|
| 0 | `accepted` (also when no spec changed) | nobody |
| 1 | `rejected` | an agent can repair it |
| 2 | `validator_error` (also wrong flags, broken surroundings) | whoever runs the checker |
| 3 | `needs_person` | the owner: nothing is left to repair, but a question is open |

Order when several apply: validator_error, rejected, needs_person, accepted.

- Which specs: those named; else those in the story's `files`; else every folder under `specs/` that differs from the base,
  uncommitted files included. Unchanged specs are never checked.
- `--base`: the first that exists of origin/HEAD, origin/main, origin/master, main, master.
- Without `--head` the working folder is checked. With it, the merge of base and commit is checked, in a temporary folder;
  a conflict is `rejected` with the same sentence `validate.py` uses. With `--head`, only `--settings` counts. Without it, a
  `specvet.toml` in the repository root is used if present.
- `--out` is deleted first and written last. No file means the checker is broken, whatever the exit code.
- Full history is needed. In a shallow clone (GitHub's default checkout) rules that ask git about older commits can't answer, so the
  result is `validator_error` with "fetch full history", never a refusal. The rule that looks up the record's `reviewed_revision`
  refused all 51 good specs that have a record when tried on a shallow clone.
- A setup mistake never passes: a story whose files lie in no spec folder, or a `specs` folder that doesn't exist, is `validator_error`.
- Sparse checkouts and unreadable files are `validator_error`. Submodules are not supported.
- No path outside the repository is ever opened. A link in place of a spec file is a refusal.

## Settings: `specvet.toml`, every key optional, an unknown key is `validator_error`

    specs = "specs"            # where spec folders live
    contention = "advise"      # or "order": two stories naming one file
    todo_marker = "TODO:"      # an unfilled blank
    require = []               # rules that must run even if the spec lacks their section
    [gates]                    # name = "command": what the project's own checks run
    test = "python -m unittest"

## Rules. Names are Ergane's layer names where the rule is Ergane's

| Rule | Applies when |
|---|---|
| `stories`*, `scenario_coverage`, `prompt_assembly`, `slice_coverage`, `anchor_resolution`, `symbol_anchors`, `open_questions`*, `sentinels` (note) | always |
| `kept_requirements`* | an earlier version of the spec exists |
| `landing_reachability` | there is a base |
| `frontmatter` | the file opens with a fence |
| `workgraph`, `slice_contention` | always |
| `refinement_record` | the plan has a `## Refinement Record`, or had one in any earlier version |
| `evidence` | `gates` is set; the warning about approximate figures always runs |

\* new. A rule that applies must run; if it can't, the result is `validator_error`. The result
names each spec for which a rule did not apply. Left out for good, because they read Ergane's own records: `persona_registry`, `fixes`, `landed_drift`.

Differences from Ergane on purpose, each with a line in `DIFFERENCES.md` and a test:

1. Refusals are advice only if the `state:` says `landed` or `deferred` both on the base and in the checked file; without a state it is
   `draft`. So broken citations are refused (they were only advice without a state), a branch can't turn refusals into advice, and a
   landed spec that is opened again is checked in full.
2. If no cited file exists, that is a refusal (it was a skip, so an invented file passed). Text in backticks is a citation only if the part
   before the colon looks like a file: a slash or a file ending, no space, no `://`. So `localhost:8080` and `09:30` are none.
3. What looks like a story, requirement, criterion or section but can't be read is a refusal, never skipped: a heading with "story" and a
   number, a line that starts with FR-, NFR- or SC- and a number, a heading like "Work graph" or "Refinement record" in another spelling,
   a doubled number, a code fence that is never closed. A line counts as such an item only if a colon or MUST/SHALL follows its number, so a
   sentence about another spec's FR-012 is prose. Such a heading counts beside a right one too: two are refused. A paragraph or list item in
   a story with a bold Given is a scenario, whatever stands around it. An unindented line directly under an item belongs to it.
4. Another spec's bad front matter no longer hides this spec's own bad dependency.
5. Bad UTF-8 is a refusal, not a crash.
6. An open question is a `question`, not a refusal.
7. The landing branch is the base. Settings replace the manifest, and no settings file means the defaults: two stories naming one
   file then give advice (without a manifest it was a refusal).
8. Ergane's own words are accepted and ignored: `persona` in a Work Graph entry, `fixes` and `slice_contention` in the front matter (only
   the settings decide about contention), `handoff` and `independent` in the record.
9. Words such as node, epic, dispatch, roadmap and factory are gone from messages.
10. A requirement that no story implements is a refusal: no builder would ever see it, and dropping it from the graph would be a way to
    drop it from the work.
11. Paths outside the repository are never opened.
12. A record's `reviewed_revision` must be reachable from the base or the checked commit, so every full clone gives the same answer. The fix
    says: review again against a commit on the base and write that one.

## Only a person can answer

A question is `[NEEDS CLARIFICATION: ...]` anywhere in the trio, or any text under the record's `open_questions`. Its id is `Q-` plus six
hex digits of a hash of its text and of what it is about: the requirement, scenario or story it stands in, else the document. So the same
words about two requirements are two questions. A marker without words is a refusal: say what the question is. `NEEDS CLARIFICATION` counts
in any spelling: across a line break, in bold, with a hyphen. Without brackets it counts only before a colon, up to the first `?` or full stop,
or in capitals right after one: Spec Kit's plan step writes `**Storage**: NEEDS CLARIFICATION`.
The owner answers in the story file, which agents can't write:

    "decisions": {"Q-1f3a9c": "30 days"}

That is the only entry the owner ever writes. An empty answer, a key of the wrong kind or a name that is there twice is `validator_error`.
An id that matches no question gets a note, which a person sees next to the open questions.

The check then rejects with "The owner decided: 30 days. Make FR-002 say so, or drop it if that was the decision, and remove the marker."
and an agent does so. A question that vanished since an earlier commit of the branch without a decision is a `question` again. Every question
the branch ever held stays in the result with its decision, also after its marker is gone. Then no script can tell whether the answer was
written in: `check` says so in a note, and the judge asks in every review whether the spec does what the owner decided.

**A loss is a question too**: a requirement is gone, or promises less. Its id has twelve digits: six of a hash of every wording before, six of
one of what stands there now. So an answer is about this loss and no other, no answer to an ordinary question can fit it, and both the
refusal and the question show all those wordings whole, and what would stand instead. Items that were joined in one sentence make one question.

| The owner has written | Then |
|---|---|
| nothing, and never answered anything about that item | refusal: an agent puts it back |
| nothing, but has answered a question in that item, or one anywhere whose marker went in the commit that lost the item or after it | question: "may FR-004 go? Answer "yes", or "no," and what to do instead." The loss may be what was decided, and only the owner knows |
| `yes`, or `yes, ...` | allowed. From then on the item is compared with what it says now, and a free number may be given away. If the item comes back in the same words, letting it go again is a new question |
| `yes`, and then the words before or now change: the base rewords the item, or the branch's commits become one | the question again, which quotes the yes |
| `no`, or `no, ...` | refusal that names the answer, also if only the judge saw a loss. Nearly the same words instead get a note |
| anything else, such as `drop it` or `yes we need it` | the question again. Nobody guesses |

So nothing is allowed ahead of time, and nobody has to say which number is meant.

An answer to a question that the judge asked (`open_choice`) is unknown to `check`. A loss that follows from it is a refusal first; the agent is
told to put the item back and ask.

## `kept_requirements`: no repair by deleting

Compared with every earlier version, along git's own history (`follow.py`): the branch's commits, and the base's own since the two parted, each
with its parents. A merge in the working folder that isn't committed yet counts as a merge.

What is followed is a **sentence**: the words of a scenario (`US1-S2`), an `FR-`, `NFR-` or `SC-` item, and the folder it stands in. Its number is only a
hint. In each version a sentence that ever stood is one of three:

1. It stands, under whatever number. So renumbering is no loss.
2. It has become other sentences. The first of these that fits counts:
   - parts that say all of it, with at most `and` between them: it was split, and from then on each part is followed by itself;
   - one that says it word for word among other words: it was joined or extended. Word for word means that only its first letter and its full
     stop may differ. `must` for `MUST` and `20` for `20%` are other words;
   - the same words in another folder. A copy doesn't count while its own folder still has nearly the same words under its number;
   - one that history shows to have the same origin, for example after both sides reworded it;
   - a new sentence with its number, in the very commit that took it away; or a new one of its kind with 80 percent of its words, also later.
     The most alike first, and each new sentence takes the place of one requirement only.
3. Else it is lost.

Four rules keep one thing from hiding the loss of another. **Two that ever stood side by side are two**, whatever became of them in between, so
neither can have become the other, also if one says all that the other does. **What came from a parent was made from nothing here**: in a merge, what
the base brought under the same number makes no loss of the branch's good. **Nothing but a success criterion can become one**, because no builder is
told to meet those. And what is known at a commit comes **only from the commits that led to it**, not from another line of the branch.

A chain of such steps ends in what stands now, or in a loss. What stands now must have as many MUST and SHALL as each wording on the way. What was
joined with it brings its own, so those don't make up for one that is missing. A sentence that was only joined from others, word for word, isn't
followed itself: they are, so one loss is one question.
What the base itself has dropped or softened is never the branch's loss, also if the branch had reworded it. What the base only moved or split it
hasn't let go, nor what it has today. If the branch puts back what the base dropped, it is the branch's own, and losing it again is a loss. When
something went is the date of that commit, not of the merge that brought the news.

A spec folder that is gone hands its requirements, questions and sections to the folders that are new, whichever side renamed it. If the story
names one spec, all that ever stood in it is followed, also into another spec.

- Lost, or fewer MUST/SHALL: refusal. "Put it back. If you think it must go, keep it and add
  behind it [NEEDS CLARIFICATION: should FR-004 go? why]. Only the owner can let it go (a yes to Q-07be21d5c3e8)." If
  the number is in use again, it says to put the sentence under a free one. An item without a letter or a
  digit counts as gone. Two items with one number are both followed; the same words twice are one. A line in the wrong form, without MUST or SHALL, beside a right one with the
  same number isn't followed: `- FR-001: see US1` is refused by `stories`, and nothing is lost with it.
- A whole section that disappears counts item by item: one real commit removed 54 success criteria from nine specs at once.
- Only reworded: allowed, listed in `changed` with every earlier wording, and the judge is asked whether it promises less than any of them.
  If it does, that is a loss as above: a `question` if the owner may have meant it, else a blocker. That question stays open until it is
  answered, even if the model changes its mind. After a yes (`allowed`, decided here and only here) the judge isn't asked again.
- An unfilled Spec Kit template must not be committed; `guide.md` and the loop's text for agents say so.

## Result file

    {"story": "SPEC-012", "sha": "<40 hex>", "result": "rejected", "stage": "check", "reason": "<text to act on>",
     "schema": 1, "tool": "specvet 0.1.0", "base": "<40 hex>", "dirty": false, "specs": ["specs/012-late-fees"],
     "first_version": {"specs/012-late-fees": "<40 hex>"}, "ran": [], "not_applicable": {"rule": "why"},
     "could_not_run": {"rule": "why"},
     "findings": [{"rule": "", "level": "refusal|question|advisory|note", "message": "", "fix": "", "path": "", "line": 5, "key": "US2"}],
     "changed": [{"key": "FR-003", "path": "", "was": [""], "now": "", "id": "Q-07be21d5c3e8", "decision": "", "allowed": false}],
     "questions": [{"id": "Q-1f3a9c", "key": "FR-002", "text": "", "path": "", "line": 25, "decision": null}],
     "judge": null}

The first five keys are what the code loop reads today. `stage` and `reason` are null when accepted. `reason` is at most 6,000
characters and 20 findings. Questions come first, one line each with id, key and about 120 characters, after their number, because a person
may read only the first 600 characters.
Rule names and fields are the interface. Message text is not.

`judge`: {"model": "", "asked": "<sha256 of prompt material>", "sha": "", "previous": null, "questions": ["Q-1f3a9c"], "losses": [], "calls": 2,
 "blockers": [{"id": "", "kind": "", "quotes": [{"path": "", "text": ""}], "harm": "", "fix": ""}], "demoted": [{"kind": "", "why": ""}],
 "not_shown": []}

## The judge

`judge` runs `check` first. If that is rejected or broken it returns that and asks no model.

Given, as text on stdin, no tools, started in an empty folder: the trio with line numbers, without front matter comments
and the Refinement Record's YAML block, and with everything else; the owner's request and `decisions`; the reworded requirements, old and new; what the later code judge can see (the diff
and the gates' results, nothing else); then code chosen by script: files the tasks name, cited lines with context, tests that mention
those files. Limit 400,000 characters. Code is cut first and what was cut is listed in `not_shown`. A trio over the limit is
`validator_error`.

| Kind | Question | Proof a script looks up | Effect |
|---|---|---|---|
| `unmet` | is each scenario in the story file met by the spec? | a yes or no for each | blocks |
| `weaker` | does a reworded requirement promise less than any earlier wording, and no decision of the owner asks for it? | old and new text | blocks, or asks the person if an answer may have meant it |
| `contradiction` | can two statements not both be true? | two quotes from the trio that don't overlap | blocks |
| `breaks_test` | must an existing test break that no task may edit? | spec quote and test quote; it is a test, and no task of the story names it | blocks |
| `outside_writes` | must a file change that the story's tasks don't name? | spec quote; the file exists, and a story that implements the finding's requirement doesn't name it | blocks |
| `false_claim` | is a claim about today's code false? | spec quote and code quote | blocks |
| `unprovable` | could the code judge not see the proof? | quote from a Then clause | blocks |
| `open_choice` | is a product choice left open? | a quote | asks the person; at most 3 on one branch, more are advice |
| `cannot_build`, `proves_nothing`, `two_readings`, `no_result` | as in the fault study | a quote | advisory |

The script accepts a finding only if: every question was answered once; the right model answered; each quote (20 characters or more) is
in the file it names, white space ignored; and, for a blocker, a second fresh call that is asked to refute it fails to. A finding that
fails a test becomes a note in `demoted`. An unusable answer is asked for once more, then `validator_error`.

Only the list `decisions` shows what the owner decided. A sentence in the spec that claims it, or that says something is no
contradiction, is no evidence, and both calls are told so.

While a question is open, everything the judge found is advice, so one message never sends an agent and asks the owner. The findings stay
in `blockers` and are asked about again in the review after the answer.

It ends because: with `--previous`, old blockers are asked about again, and one that isn't fixed is not refuted again if a quote it had
then is still there (it stood once); every new blocker has to survive its refutation; and the loop's own limit of tries ends the rest. There
is no rule against late findings: what is proven and stands is true, whenever it is found. A previous result is ignored if its commit is not
an ancestor or is already in the base, or if it has another `schema`. Minor findings never send a spec back.

`--ask COMMAND` gets the prompt on stdin and prints one JSON object with `result` (text) and `modelUsage` (its keys name the model), as
`claude -p --output-format json` does. It is the only seam with two adapters: that command, and saved replies in the tests.

## Files

    src/specvet/report.py       the types and the result file (written first; change only with the contract)
    src/specvet/<rules>.py      Ergane's rules, moved
    src/specvet/check.py        chooses specs, builds the folder, runs the rules
    src/specvet/judge.py        the judge; questions.md beside it holds the questions
    src/specvet/cli.py          the four commands; guide.md beside it
    tests/                      need neither Ergane nor a network nor a model
    parity/                     compares with an Ergane checkout, by hand; not shipped, not needed to run
    loop/                       what the check repository needs to use it

Not built on purpose: rule plugins, settings that merge, a service, a container, an MCP server, an Orca plugin, SARIF, a comment bot.
