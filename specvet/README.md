# specvet

Decides whether a written specification is ready to build, the way a test suite decides about code. For specs in the form that
Spec Kit uses: a folder with `spec.md`, `plan.md` and `tasks.md`.

    specvet check                 scripted rules for every spec this branch changes. No network, no model
    specvet judge --ask COMMAND --model ID
                                  the same, then a model answers fixed questions; a script checks every quote
    specvet stories SPEC_DIR      a draft of a story file for each user story, for a loop that builds the code
    specvet guide                 how to write and repair a spec, for an agent

Needs Python 3.11, git 2.38 and PyYAML.

    uv tool install ./specvet     or: pip install ./specvet

## The answer

| Exit | `result` | Who acts |
|---|---|---|
| 0 | `accepted` | nobody |
| 1 | `rejected` | an agent; `reason` says what to do |
| 2 | `validator_error` | whoever runs the check. The spec is not to blame |
| 3 | `needs_person` | the owner: a question is open |

`--out FILE` writes the whole answer as JSON. Read that file, not the exit code: no file means that the checker is broken.
Rule names and fields are fixed, message texts are not. `DESIGN.md` describes the file.

## Use it in a loop

    specvet check --head "$COMMIT" --base origin/main --story story.json --settings specvet.toml --out result.json

- With `--head` the commit is checked as merged with the base, in a temporary folder. Nothing in the repository changes.
- Take `specvet.toml` and the story file from a place that the agent can't write to. Without `--head`, the `specvet.toml` of the
  checked folder counts.
- Start the installed `specvet` command. `python -m specvet.cli`, started in the folder of a branch, could import files from that branch.
- Fetch the full history (`fetch-depth: 0` on GitHub). A shallow clone gives `validator_error`, and so do a sparse checkout, a story
  whose `files` lie in no spec folder, and a `specs` folder that doesn't exist.
- `rejected`: hand `reason` to the agent. `needs_person`: show `reason` to the owner. Questions always stand first in it, one line each, and
  then how to answer. `reason` is cut to 6,000 characters, a question in it to a line. Before a yes to a loss, read all of it: in what `check`
  prints, or under `questions` in the result.
- The owner answers in the story file, which agents must not be able to write:

      "decisions": {"Q-1f3a9c": "30 days"}

  The next check tells the agent to write the answer into the spec. If a requirement, scenario or criterion is then gone or promises less,
  the check asks once more, with the words before and after: `yes` allows it, `no, ...` goes to the agent, and anything else is asked again.
  Nothing else lets one go. An empty answer, a key of the wrong kind or a name that is there twice is `validator_error`; an id that fits no question gets a note.

## Settings: `specvet.toml`, all optional

    specs = "specs"            # where spec folders live
    contention = "advise"      # or "order": what to do about two stories that name one file
    todo_marker = "TODO:"      # an unfilled blank
    require = []               # rules that must run even if the spec lacks their section
    [gates]                    # what the project's own checks run
    test = "python -m unittest"

## Known limits

- Only commits that the branch still has are seen. Whoever rewrites its history can hide an earlier version, a question too.
- In the working folder, what the branch took over from the base as a copy (a squash or a cherry-pick) counts as the branch's own doing until
  the base itself is merged in. With `--head`, which is what counts, the base's own commits are read too.
- After a no, every new attempt that still promises less is asked about again, because the no may have said what to do instead.
- A requirement whose words are all new but whose number stays in that commit counts as reworded: `check` lists it in `changed` and doesn't
  refuse it. If its words went in an earlier commit, it is refused.
- If the branch and the base each drop the same words, that is no loss, even if the base had them from this branch: added, merged as one commit,
  and taken back there. The same goes for a drop that was cherry-picked from the base. After a merge with the base it is a loss again. And what
  the branch added to a requirement in the same commit that joined the two goes with it if the base has dropped that requirement.
- Two requirements that are joined in all new words, or that both sides wrote in like words, are two: one of them is refused as gone. Write both down.
  The same if a join takes two commits, first the longer sentence and later the other one's deletion. Do it in one.
- Some honest merges are refused, all rare: one side rewords a requirement that the other has split or joined, and the merge leaves those words out;
  a join is undone while a merge changes it; both sides give the folder another name. Putting the quoted words back always helps.
- A folder that gets a new name in three commits (copied, reworded there, the old one deleted) is refused. `git mv` is followed.
- Each spec keeps its own requirements. Whoever commits a copy of another spec as a template must ask before cutting it down.
- The heading that an item stands under isn't compared: a requirement that moves below "Out of scope" still counts as kept.
- `check` lists a reworded requirement in `changed`. Whether it promises less, only the judge or a person can tell. A lost MUST or SHALL is refused.
- Whether an answer was written in, only the judge or a person can tell too. Once the marker is gone, `check` prints the answer and where to look.
- What isn't numbered as `FR-`, `NFR-` or `SC-` at the start of a line, such as `R-009` or `Requirement FR-009:`, is prose: nobody misses it.
- `NEEDS CLARIFICATION` without brackets is prose too, unless a colon stands right before or behind it: not in a table, and not after other
  words. A marker without words may be deleted without an answer.
- A question that is reworded, or whose requirement gets another number, is a new question, and the old one is asked again.
- `decisions` names no folder. If one branch changes two specs, the same words about FR-004 in both are one question.
- A scenario that gets a new place and new words in one commit is followed only inside its story, and only if 80 percent of the words stay.
  Else it counts as gone, and the message says how to move it: first in its old words.
- A line such as `- FR-010: see 011-book-loans` is refused, and if this spec has no FR-010, only the owner can let it go again. A second line
  with a number that is there already, in the wrong form and without a MUST, may be deleted unseen.
- A heading such as `### User Story 1 edge cases` is refused as a misspelt story; leave out the number. A bold Given above the list of
  scenarios shifts the numbers in messages.
- A citation is only checked if it is one path and one line or range: `Dockerfile:44` and `` `library/loans.py:3, :9` `` are passed over, and
  `` `api.example.com:443` `` counts as a file that is missing.
- Files in a submodule count as missing. Specs in another folder than `specs` in the settings, such as `Specs/` beside it, are not seen.

## Work on it

    python -m unittest        needs only PyYAML and git

The rules come from the spec validation of [Ergane](https://github.com/bryantharpeorg/ergane), Apache-2.0. Nothing here
needs it. `DIFFERENCES.md` lists what is decided differently and how the two are compared.
