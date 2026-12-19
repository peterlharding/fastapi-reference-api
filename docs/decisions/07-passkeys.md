# Passkeys beside passwords

**Choice.** Passkeys sign in without a username or password, and passwords stay.

**Why.** A passkey cannot be guessed, reused or given to a fake site.
Passwords stay as the way in on a new device, and for scripts.

**Details worth knowing.**

* Challenges are signed, not stored, so opening the sign-in page writes nothing; only a used one is recorded, so that it works once.
* The user must be verified by the device, which makes a passkey two factors by itself.
* A passkey belongs to a host name.
  Moving an app to another name makes them useless, unless `PASSKEY_RP_ID` was set to a parent domain from the start.
