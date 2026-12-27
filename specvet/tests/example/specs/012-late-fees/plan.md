# Plan: late fees

A fee is worked out from the loan, never stored. `library/loans.py:8` — `Loan.is_late` already knows whether a book is late.

## Story 3

The report in `library/report.py:4-6` prints late books. It gets a second column.
