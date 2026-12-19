-- Who changed what.  The app writes it in the transaction that makes the change, and nothing else does.
CREATE TABLE audit_log (
    id              bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    user_guid       varchar(36)  NOT NULL,          -- not a foreign key: an entry outlives the user it names
    username        varchar(32)  NOT NULL,
    action          varchar(32)  NOT NULL,
    reference_type  varchar(64)  NOT NULL,          -- the table
    reference_id    integer,
    description     text         NOT NULL DEFAULT ''
);
CREATE INDEX audit_log_reference_idx  ON audit_log (reference_type, reference_id);
CREATE INDEX audit_log_user_guid_idx  ON audit_log (user_guid);
CREATE INDEX audit_log_created_at_idx ON audit_log (created_at);
