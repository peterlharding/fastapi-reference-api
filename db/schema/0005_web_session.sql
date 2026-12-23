-- Browsers signed in to the website (app/web/session.py).  An app made without the website has no 0005, and its 0006
-- follows 0004.
CREATE TABLE web_session (
    id          bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     integer      NOT NULL REFERENCES application_user (id) ON DELETE CASCADE,
    token_hash  bytea        NOT NULL UNIQUE,       -- SHA-256; the token itself is never stored
    started_at  timestamptz  NOT NULL DEFAULT now(),
    expires_at  timestamptz  NOT NULL
);
CREATE INDEX web_session_user_id_idx    ON web_session (user_id);
CREATE INDEX web_session_expires_at_idx ON web_session (expires_at);
