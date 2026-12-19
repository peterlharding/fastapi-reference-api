# Bearer tokens for the API, with the refresh token in a cookie

**Choice.** 15-minute JWT access tokens; refresh tokens that rotate and are stored as hashes; browsers keep theirs in a cookie no script can read.

**Why.** The same API serves browsers, phones and scripts.
A short access token limits what a leaked one is worth, and rotation shows when a refresh token has been copied.
Nothing is in browser storage, where any injected script could read it.

**Details worth knowing.**

* Signing in is throttled, never locked for good, or anyone could lock anyone else out.
* A refresh token used twice within a minute is a retry, not a theft: networks lose answers.
* A request with no refresh cookie is refused without being counted, as that is how the React app asks whether it is signed in.
