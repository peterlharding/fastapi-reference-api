-- Stamps updated_at on every real change to a row; each table's trigger calls it.
CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TABLE application_user (
    id                     integer      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guid                   uuid         NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    username               varchar(32)  NOT NULL,
    password_hash          varchar(255),
    first_name             varchar(32),
    last_name              varchar(32),
    email                  varchar(255),
    role                   varchar(16)  NOT NULL DEFAULT 'viewer'
                           CONSTRAINT application_user_role_check
                           CHECK (role IN ('viewer', 'editor', 'manager', 'admin')),
    is_active              boolean      NOT NULL DEFAULT true,
    last_login_date        timestamptz,
    tokens_revoked_before  timestamptz,
    created_at             timestamptz  NOT NULL DEFAULT now(),
    created_by_id          integer      REFERENCES application_user (id) ON DELETE SET NULL,
    updated_at             timestamptz  NOT NULL DEFAULT now(),
    updated_by_id          integer      REFERENCES application_user (id) ON DELETE SET NULL
);

-- Ada and ada are the same user.
CREATE UNIQUE INDEX application_user_username_key ON application_user (lower(username));

CREATE TRIGGER application_user_set_updated_at
    BEFORE UPDATE ON application_user
    FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at();
