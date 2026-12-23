# A forgotten password is set again from a link sent by email

**Choice.** A link to a page of the app, with a random token after `#`, which sets a new password once and then needs a sign-in.

**Why.** Email is how most people prove an account is theirs, and an administrator should not have to be found every time a password is forgotten.

**Details worth knowing.**

* The answer to asking is the same whether or not the address is known, and the email is sent after it, so that neither the answer nor how long it takes says which addresses have accounts.
* The token is after `#`, which browsers never send, so it is in no server's log and no `Referer` header.
  The page's script moves it into the form and out of the address bar.
* It is stored as a hash, works once, and only for `PASSWORD_RESET_MINUTES` (30).
  A newer link, a new password, or "sign out everywhere" ends it.
* Using it ends every session of the user's, and signs nobody in: whoever had the account's sessions is out, and the user signs in with the new password.
* Asking is throttled by address and by email address, and every request counts, found or not, so that nobody can fill someone's inbox.
* It leaves passkeys alone.
  Someone who can read the user's email can set a password, but not remove a passkey without it.
* Without SMTP settings the app says so, and an administrator runs `scripts/set_password.py` as before.
