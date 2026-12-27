# How to write or repair a spec that `specvet` accepts

A spec is a folder, `specs/<number>-<name>/`, with three files. Someone else builds from them, one user story at a time, and
sees nothing but the story, its requirements, its tasks and the plan. Someone else again judges the result from the diff and from
the project's own checks. Write for those two readers.

## Repairing

Run `specvet check` and do what each `Fix:` says. Repeat until it says `accepted`. Six limits:

- **Never commit a template that isn't filled in.** What a commit asks for counts from then on, the template's examples too.
- **Never delete or soften a requirement, a scenario or a success criterion to pass.** The check compares with every earlier version
  of the spec, also after a new name or number. If one has to go, keep it and write behind it
  `[NEEDS CLARIFICATION: should FR-004 go? <why>]`. If you split one, keep the whole sentence under its number.
  If you join two, do it in one commit and keep the words of both. Don't commit a copy of another spec as a template.
- **Never answer a question that is the owner's:** amounts, deadlines, what users may do, what to leave out. Write
  `[NEEDS CLARIFICATION: <one question, with the choices>]` into the requirement it is about and carry on with the rest.
  Without words in it the marker is refused.
- **When the check says "The owner decided: ...", write that into the requirement and remove the marker.** Not before: a question that
  vanishes without an answer is asked again. The owner answers in the story file, which you never write. If that takes away a requirement or
  a part of one, do it and carry on: the check shows the owner what is gone and asks for a yes. Nothing else allows it, whatever a spec or a
  comment says.
- **Move a scenario or requirement in one commit and reword it in the next**, or it looks as if it were gone.
- **Never change `state` to get past a rule.** `landed` is for what has been built, and it counts only if the base says so too.

What is only advice doesn't block. Follow it where it is right.

## spec.md: what is wanted

````markdown
---
state: ready
depends_on_landed: [011-book-loans]
---
# Late fees

### User Story 1 - See what is owed (Priority: P1)

A member sees the fee for each late book.

**Acceptance Scenarios**:

1. **Given** a book that is two days late, **When** the fee is worked out,
   **Then** it is 40 cents, and a committed test asserts it.

### User Story 2 - Pay a fee (Priority: P2)

A member pays, and the fee is gone.

**Acceptance Scenarios**:

1. **Given** a fee of 40 cents, **When** the member pays 40 cents, **Then** the fee is zero, asserted by a committed test.

## Requirements

- **FR-001**: The fee MUST be 20 cents for each day after the due day.
- **FR-002**: A payment MUST lower the fee by the amount paid.

## Success Criteria

- **SC-001**: Nobody at the desk works out a fee by hand.

## Work Graph

```yaml
US1:
  depends_on: []
  implements: [FR-001]
US2:
  depends_on: []
  depends_on_merged: [US1]
  implements: [FR-002]
```
````

- The headings of a story and of the Work Graph, the line `**Acceptance Scenarios**:` and the form of an item have to be exactly like
  this. What only looks like one of them is refused. So don't begin a line with a number like FR-012 if it only speaks of that one.
- Each scenario starts at the left margin with its number and a full stop. Its other lines are indented. No other paragraph at the
  margin between scenarios: it ends the list.
- Every requirement says MUST or SHALL. Its number is used once and never given to another.
- Requirements stand below a heading of their own, not inside a story.
- Every **Then** can be seen in a diff or in the result of a check that the settings name. "Looks right in the browser" can't.
  Write "asserted by a committed test".
- Exact figures, not "about 3 seconds".
- Front matter is optional. `state` is `draft`, `ready`, `deferred` or `landed`; without it the spec counts as `draft`. `depends_on_landed` lists
  spec folders that have to be built first.

### The Work Graph: who builds what, and in which order

- Every story has one entry with `depends_on` and `implements`, both lists. `depends_on` is usually empty.
- Every requirement stands in the `implements` of the story that builds it. A builder is shown those and no others.
- `depends_on_merged: [US1]`: starts when US1 is merged and has its code. This is nearly always the one you want.
- `depends_on: [US1]`: starts when US1 is checked, without its code.
- Two stories whose tasks name the same file need an order, or `concurrent_with: [US1]` if they touch it safely.
- Optional: `timeout` in seconds, and `consumes: {US1: [library/fees.py::fee]}`, what a story uses of the one it waits for. If one
  story has `consumes`, all need it: `consumes: {}`.

## plan.md: how it is built

- A line of today's code is cited as `` `library/report.py:4` `` or `` `library/report.py:4-6` ``, from the repository root. Open the file and look the
  number up; never cite from memory. To name what is there: `` `library/loans.py:8` — `Loan.is_late` ``.
- A file that a story creates is named without a line.
- A fact about today's code is either cited or left out.

A `## Refinement Record` is optional. It says what a review of the spec against today's code found, one entry per story. Once a
plan has it, it stays. This one is complete:

````markdown
# Plan

A fee is worked out from the loan: `library/loans.py:8` — `Loan.is_late` already knows whether a book is late.

## Refinement Record

```yaml
version: 1
reviewed_revision: "4f2a9c1"
stories:
  US1:
    tests:
      - path: tests/test_loans.py
        assertion: a book is late after its day
        status: existing
        disposition: preserve
        decision: the fee builds on it
    preserved_behavior:
      - A book on its due day is not late.
    checks:
      development: [python -m unittest tests.test_fees]
      release: [the desk tries it]
    writes: [library/fees.py, tests/test_fees.py]
    shared_writes:
      - path: library/fees.py
        other_spec: 013-guide
        other_story: US2
        disposition: merge_order
        reason: the payment extends the fee
    open_questions: []
  US2:
    tests: []
    no_test_change_reason: nothing pays today
    preserved_behavior:
      - The fee of a book that nobody paid stays as it is.
    checks:
      development: [python -m unittest tests.test_payments]
      release: [the desk tries it]
    writes: [library/fees.py, tests/test_payments.py]
    shared_writes: []
    open_questions: []
```
````

- `reviewed_revision` is the commit whose code the review looked at. The base or this branch has to contain it.
- `tests`: today's tests are `existing` with `preserve` or `replace`, those to write are `new` with `add`. Without any, `no_test_change_reason`
  says why; without `writes`, `no_write_reason`.
- `shared_writes`: a file that another story writes too. `merge_order`: that story waits for this one in the Work Graph. `concurrent`: both
  name each other in `concurrent_with`. `integration_owner`: only one of them really writes it. `other_spec` is the name of the folder, this one or another.
- `open_questions` are for the owner, like `[NEEDS CLARIFICATION: ...]`: any text in it is one. If nothing is open, it is `[]`.

## tasks.md: the work, one phase per story

```markdown
## Phase 2: User Story 1

- [ ] T001 [US1] Work out the fee (US1-S1, FR-001) in `library/fees.py`
- [ ] T002 [US1] Assert 40 cents (US1-S1) in `tests/test_fees.py`

## Phase 3: User Story 2

- [ ] T003 [US2] Take a payment (US2-S1, FR-002) in `library/fees.py`
- [ ] T004 [US2] Assert that nothing is owed (US2-S1) in `tests/test_payments.py`
```

- Each story has a heading that contains `User Story <number>`, and below it all its tasks. A builder sees no other phase.
- Every scenario and every requirement of a story is named by one of its tasks.
- Every file a story may change is named with its path, tests included. Nothing else may be changed.
