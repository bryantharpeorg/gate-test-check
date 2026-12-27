## Refinement Record

```yaml
version: 1
reviewed_revision: "38b11104850dda4be7f5934598bc967f28c40864"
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
      development: [python -m unittest tests.test_loans]
      handoff: declared_gates
      independent: declared_pipeline
      release: [the desk tries it]
    writes: [library/fees.py, tests/test_fees.py]
    shared_writes:
      - path: library/fees.py
        other_spec: 012-late-fees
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
      handoff: declared_gates
      independent: declared_pipeline
      release: [the desk tries it]
    writes: [library/fees.py, tests/test_payments.py]
    shared_writes: []
    open_questions: []
  US3:
    tests: []
    no_test_change_reason: the report has no test today
    preserved_behavior:
      - Late books are still printed one per line.
    checks:
      development: [python -m unittest tests.test_report]
      handoff: declared_gates
      independent: declared_pipeline
      release: [the desk tries it]
    writes: [library/report.py, tests/test_report.py]
    shared_writes: []
    open_questions: []
```
