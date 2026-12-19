# One codebase, whatever the front end

**Choice.** The API and any website are one app, and both call `app/services`.

**Why.** Earlier projects were either an API or a website, and those that became both did each thing twice: two sign-ins, two sets of checks, two places to forget the audit entry.
Here the rules exist once, and an API route or a page only translates.

**Cost.** A service cannot lean on FastAPI: it takes a session and a user, and refuses by raising a `Problem`.
That also makes it callable from a script.
