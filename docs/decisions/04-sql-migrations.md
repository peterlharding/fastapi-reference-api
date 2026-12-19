# The schema is SQL

**Choice.** Alembic orders and records the migrations, and each runs a SQL file or statement.
The models are written to match, and a test compares them.

**Why.** Constraints, triggers and partial indexes are Postgres features that matter here, and SQL says them exactly.
A migration generated from the models leaves out what Alembic does not see.

**Checked.** Every migration is run up, down and up again, comparing the whole schema each time.
Foreign keys without an index, and tables without their `updated_at` trigger, fail the tests too.
