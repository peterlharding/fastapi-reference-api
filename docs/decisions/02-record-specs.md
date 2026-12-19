# Records are described, not coded

**Choice.** One `RecordSpec` per kind of record drives its routes, checks, messages, search and sorting.

**Why.** Most of these apps' code is the same five operations over another table, and the copies drift: one forgets the role check, another the audit entry.
The React reference works the same way, so a new kind of record is one description on each side.

**Cost.** The API's own description (`/docs`) says less about each body than a Pydantic model for each would.
A kind of record that does not fit gets ordinary routes beside the generic ones; do not stretch the spec for one case.
