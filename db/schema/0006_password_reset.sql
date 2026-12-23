-- Links sent by email to set a new password (app/auth/reset.py).  Each works once, and only for a short while.
CREATE TABLE password_reset (
    id          bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     integer      NOT NULL REFERENCES application_user (id) ON DELETE CASCADE,
    token_hash  bytea        NOT NULL UNIQUE,       -- SHA-256; the token itself is only in the email
    created_at  timestamptz  NOT NULL DEFAULT now(),
    expires_at  timestamptz  NOT NULL,
    used_at     timestamptz
);
CREATE INDEX password_reset_user_id_idx    ON password_reset (user_id);
CREATE INDEX password_reset_expires_at_idx ON password_reset (expires_at);

-- Asking for links is slowed down too, by address and by email address.
ALTER TABLE login_attempt
    DROP CONSTRAINT login_attempt_scope_check,
    ADD CONSTRAINT login_attempt_scope_check CHECK (scope IN ('ip', 'user', 'refresh_ip', 'reset_ip', 'reset_email'));
