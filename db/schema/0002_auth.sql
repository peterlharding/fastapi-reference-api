-- Refresh tokens: each works once, and its replacement joins its family, one family per sign-in (app/auth/refresh.py).
CREATE TABLE refresh_token (
    id          bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     integer      NOT NULL REFERENCES application_user (id) ON DELETE CASCADE,
    family      uuid         NOT NULL,
    token_hash  bytea        NOT NULL UNIQUE,       -- SHA-256; the token itself is never stored
    issued_at   timestamptz  NOT NULL DEFAULT now(),
    expires_at  timestamptz  NOT NULL,
    used_at     timestamptz,                        -- when it was exchanged for its replacement
    revoked_at  timestamptz                         -- set on the whole family, by signing out or by reuse
);
CREATE INDEX refresh_token_user_id_idx    ON refresh_token (user_id);
CREATE INDEX refresh_token_family_idx     ON refresh_token (family);
CREATE INDEX refresh_token_expires_at_idx ON refresh_token (expires_at);

-- Signed tokens that must not be accepted again: access tokens ended by signing out, and passkey challenges.
CREATE TABLE spent_token (
    jti         uuid         PRIMARY KEY,
    reason      text         NOT NULL,
    expires_at  timestamptz  NOT NULL               -- the token's own expiry, after which the row is useless
);
CREATE INDEX spent_token_expires_at_idx ON spent_token (expires_at);

-- Failed sign-ins, by address and by username (app/auth/throttle.py).
CREATE TABLE login_attempt (
    id               bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scope            text         NOT NULL
                     CONSTRAINT login_attempt_scope_check CHECK (scope IN ('ip', 'user', 'refresh_ip')),
    subject          text         NOT NULL,         -- the address, or the username tried, which may not exist
    failure_count    integer      NOT NULL DEFAULT 0,
    last_failure_at  timestamptz  NOT NULL DEFAULT now(),
    locked_until     timestamptz,
    CONSTRAINT login_attempt_scope_subject_key UNIQUE (scope, subject)
);

CREATE TABLE passkey (
    id             uuid         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        integer      NOT NULL REFERENCES application_user (id) ON DELETE CASCADE,
    credential_id  bytea        NOT NULL UNIQUE,    -- the authenticator's name for it
    public_key     bytea        NOT NULL,
    sign_count     bigint       NOT NULL,           -- goes up if the authenticator counts; stays 0 if not
    name           text         NOT NULL,           -- what the user calls it
    created_at     timestamptz  NOT NULL DEFAULT now(),
    last_used_at   timestamptz
);
CREATE INDEX passkey_user_id_idx ON passkey (user_id);
