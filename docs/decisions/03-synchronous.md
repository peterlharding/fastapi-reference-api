# Synchronous database access

**Choice.** Plain `def` routes on threads, and synchronous SQLAlchemy.

**Why.** These apps wait on one nearby database, with tens of users rather than thousands of open connections.
Synchronous code has no lazy-loading traps, gives readable tracebacks, and scripts and tests use it as it is.

**When to choose otherwise.** An app that holds many connections open at once, or mostly waits on slow services elsewhere, can make those routes `async` without changing the rest.
