---
state: ready
depends_on_landed: [011-book-loans]
slice_contention: advise
---
# Late fees

Members who bring a book back late pay a small fee.

### User Story 1 - See what is owed (Priority: P1)

A member sees the fee for each late book.

**Acceptance Scenarios**:

1. **Given** a book that is two days late, **When** the fee is worked out,
   **Then** it is 40 cents, and a committed test asserts it.
2. **Given** a book that is not late, **When** the fee is worked out, **Then** it is zero,
   and a committed test asserts it.

### User Story 2 - Pay a fee (Priority: P2)

A member pays, and the fee is gone.

**Acceptance Scenarios**:

1. **Given** a fee of 40 cents, **When** the member pays 40 cents, **Then** the fee is zero, asserted by a committed test.

### User Story 3 - Report open fees (Priority: P3)

The desk prints who still owes something.

**Acceptance Scenarios**:

1. **Given** one open fee and one paid fee, **When** the report is printed, **Then** only the open one is in it, asserted by a
   committed test.

## Requirements

- **FR-001**: The fee MUST be 20 cents for each day after the due day.
- **FR-002**: A payment MUST lower the fee by the amount paid, and the fee MUST NOT go below zero.
- **FR-003**: The report MUST list open fees only, one per line, as `library/report.py:4` does for late books today.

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
US3:
  depends_on: []
  depends_on_merged: [US1]
  implements: [FR-003]
```
