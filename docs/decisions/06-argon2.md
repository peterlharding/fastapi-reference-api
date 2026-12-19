# argon2id for passwords

**Choice.** argon2id with the library's defaults, and a new hash at sign-in when those rise.

**Why.** It is OWASP's first choice: each guess costs memory as well as time, which graphics cards are short of.
bcrypt, which the earlier projects use, also ignores everything after 72 bytes.

**Existing users.** A project moving from bcrypt keeps its users' passwords: they are hashed again as each user signs in.
