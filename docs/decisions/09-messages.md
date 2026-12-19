# Errors name the field

**Choice.** Every 422 lists fields and messages in plain words, whether a check or the database refused.

**Why.** A front end can put each message beside its field without knowing the rules.
Constraints stay the last word, so two people saving at once cannot both win, and their names say which field they are about.

**Also.** What was sent is never repeated in the answer, as it may be a password.
A record that others still need is a 409 that says how many.
