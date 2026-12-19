# Tests use the real thing

**Choice.** Tests send HTTP requests to the app over a real Postgres, in Docker, in memory.
Each runs in a transaction that is rolled back.

**Why.** Much of what can go wrong is in the SQL, the constraints and the headers, which mocks cannot show.
The whole suite takes seconds, so nothing is gained by leaving the database out.

**Also.** Passkeys are tested with a software device that really signs.
What must hold for every route or table is checked by going through them all, so that new ones are covered.
