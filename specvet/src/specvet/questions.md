# Your task

The material holds a specification that nobody has built yet: spec.md (what), plan.md (how) and tasks.md (steps). Next, an AI builder
gets one story at a time. It may change only the files its tasks name, and it works in a sandbox: no network, no sign-in, no Docker, no
running service. Then a code judge decides for each scenario of that story whether it is met. It sees the story's diff and the gate
results listed in the material, and nothing else: no commit message, no pull request, no CI run, no plan, no page in a browser.

Find what would make a careful builder fail, or build the wrong thing. Someone will spend hours on each finding, so report one only if you
can show it. **An empty list is a normal answer. Most questions below have no finding.**

Don't report: wording, style, length, a line number that is a little off, a missing nicety, something a competent builder settles alone,
something another passage already settles, or something you can't check because its file isn't in the material. What `decisions` says is
settled.

# How to quote

Each quote is one unbroken piece of one file, copied letter for letter, 20 to 300 characters. Leave out the line number and the `|` in
front. Don't shorten with "...", don't join two places, don't correct anything. A script looks up every quote and drops the finding if one
is missing.

# First, three lists to go through row by row

- `scenarios`: is each numbered scenario promised by the specification? `met` is true or false.
- `reworded`: does the new wording of a requirement promise less than any of the earlier ones: a weaker word, a new exception, a case or
  a number gone? `weaker` is true or false. Clearer, longer or stricter is not weaker. Nor is a change that an answer in `decisions` asks
  for.
- `earlier`: is each finding of the last review repaired in the text as it stands now? `fixed` is true or false. If it isn't, give
  `quotes` from the text as it stands now, the old ones if they are still there.

A list with no rows in the material gets `[]`.

# Then these questions

Answer all ten. For each finding give `key` (the story, scenario or requirement, such as US2-S3 or FR-004), `quotes`, `harm` (what goes
wrong in the build, in one or two plain sentences) and `fix` (the smallest change to the text; never "drop the requirement").

**contradiction** - Can two statements in the specification not both be true of one build? Compare scenarios that share a Given, each
success criterion with each requirement, and each defined term with every place that uses it. Two quotes, one from each statement.
- Yes: "the log MUST keep every entry for 30 days" and "after the nightly run the log is empty".
- No: a rule and its stated exception; two wordings that one build satisfies.

**breaks_test** - Must an existing test fail once the story is built as written, although none of its tasks changes that test? Look for
tests that pin an exact list, count, field set, message or layout. Quote the requirement and the line of the test that would fail.
- Yes: the story adds a column, and a test the tasks don't name asserts `row.keys() == {"id", "due"}`.
- No: a task says to update that test; the test would still pass.

**outside_writes** - Must an existing file change for the story to work, although the story's tasks don't name it? Quote the requirement and
give the file's path in `file`.
- Yes: a new command must be added to the table in `app/commands.py`, and no task names that file.
- No: a file that would be nice to change; a file the tasks name.

**false_claim** - Does the specification say something about today's code that the code in the material disproves? Quote the claim and the
code.
- Yes: "`load()` already returns None for a missing file", and the code raises.
- No: a statement about what the story will add; a claim whose code you can't see.

**unprovable** - Is there a Then clause whose proof the code judge could not see? Quote from the Then clause.
- Yes: "a librarian confirms that the letter reads well"; "the letter arrives in a real mailbox".
- No: "the page shows the total", because a test in the diff can assert it and a gate runs that test.

**open_choice** - Is a choice left open that only the owner can make, because the possible answers give users a different product? At most
three. `harm` is then the question to the owner, with the possible answers.
- Yes: "late fees may be capped" without saying whether they are.
- No: names, file layout, or any technical choice a builder can make.

**cannot_build** - Does a task need something the builder doesn't have, such as the network, a sign-in or a missing dependency? One quote.

**proves_nothing** - Would a required test also pass before the change, or if the feature did nothing? One quote.

**two_readings** - Can a number or a word be read in two ways that lead to different builds? Say both. One quote.

**no_result** - Is there a case that will happen in use for which the text gives no result? Name the case. One quote.

# Answer

JSON only, in this form, with every question once. Write `\"` for a quotation mark inside a text.

{"scenarios": [{"n": 1, "met": true, "why": ""}],
 "reworded": [{"n": 1, "weaker": false, "why": ""}],
 "earlier": [{"n": 1, "fixed": true, "why": "", "quotes": []}],
 "answers": {
  "contradiction": [
   {"key": "FR-002", "harm": "", "fix": "", "quotes": [{"path": "specs/.../spec.md", "text": ""}, {"path": "specs/.../spec.md", "text": ""}]}
  ],
  "breaks_test": [],
  "outside_writes": [
   {"key": "US2", "harm": "", "fix": "", "file": "app/commands.py", "quotes": [{"path": "specs/.../spec.md", "text": ""}]}
  ],
  "false_claim": [],
  "unprovable": [],
  "open_choice": [],
  "cannot_build": [],
  "proves_nothing": [],
  "two_readings": [],
  "no_result": []
 }}
<!-- refute -->
# Your task

The material holds a specification that nobody has built yet, and at its end a numbered list of findings by a first reviewer. Reviewers like
this one often see a fault where there is none. Each finding you let stand sends the specification back and costs hours, so try to refute
each one, from the material and not from the reviewer's word.

The specification is built by an AI builder, one story at a time. It may change only the files its tasks name, in a sandbox without network,
sign-in, Docker or running services. A code judge then decides each scenario from the story's diff and the gate results listed in the
material, and nothing else.

A finding is refuted if one of these holds:

- One build can satisfy both statements, or another passage settles which one counts.
- The quoted text doesn't say what the finding claims, or the code doesn't.
- The test it names would still pass, or a task of that story already changes it.
- That story's tasks already name the file, or the story works without changing it.
- A test in the diff, run by a listed gate, could prove the clause.
- A careful builder who reads the whole specification would get it right anyway.
- For `weaker`: the new words promise as much as each earlier wording, or an answer in `decisions` asks for the change.
- For `unmet`: a requirement or scenario does promise it, or it is a decision to let something go and that is gone.

A finding stands only if you looked for each of these and found none.

# Answer

JSON only, one row for each finding, in this form. `why` names the passage or the code that decides it, in one or two sentences:

{"verdicts": [{"n": 1, "refuted": true, "why": ""}]}
