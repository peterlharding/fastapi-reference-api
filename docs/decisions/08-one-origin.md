# One origin, and no CORS

**Choice.** A front end and its API share an origin; `CORS_ORIGINS` is empty, and never allows cookies.

**Why.** The refresh cookie is then first-party and `SameSite=Strict`, and no other site's script can read an answer.
nginx passes `/api` on in production, as the Vite dev server does in development.

**When needed.** Another site's script may be let in by naming its origin.
It signs in with bearer tokens only.
