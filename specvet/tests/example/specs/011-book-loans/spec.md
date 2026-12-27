---
state: landed
---
# Book loans

### User Story 1 - Lend a book (Priority: P1)

A member takes a book home.

**Acceptance Scenarios**:

1. **Given** a free book, **When** a member borrows it, **Then** a committed test shows that it is lent.

## Requirements

- **FR-001**: The library MUST record who has a book.

## Work Graph

```yaml
US1:
  depends_on: []
  implements: [FR-001]
```
