-- The sample records, to be replaced by the app's own.
--
-- A constraint is named <table>_<column>_key, _fkey or _check, as Postgres itself names them: the app finds the field
-- to put its message beside from the name (app/services/records.py).

CREATE TABLE author (
    id             integer       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           varchar(120)  NOT NULL,
    country        varchar(60),
    born           integer,
    notes          text,
    created_at     timestamptz   NOT NULL DEFAULT now(),
    created_by_id  integer       REFERENCES application_user (id) ON DELETE SET NULL,
    updated_at     timestamptz   NOT NULL DEFAULT now(),
    updated_by_id  integer       REFERENCES application_user (id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX author_name_key ON author (lower(name));

CREATE TABLE book (
    id                integer        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title             varchar(200)   NOT NULL,
    author_id         integer        NOT NULL REFERENCES author (id),
    genre             varchar(16)
                      CONSTRAINT book_genre_check CHECK (genre IN ('fiction', 'history', 'science', 'travel')),
    published         integer,
    replacement_cost  numeric(10,2)
                      CONSTRAINT book_replacement_cost_check CHECK (replacement_cost >= 0),
    acquired          date,
    in_print          boolean        NOT NULL DEFAULT true,
    summary           text,
    created_at        timestamptz    NOT NULL DEFAULT now(),
    created_by_id     integer        REFERENCES application_user (id) ON DELETE SET NULL,
    updated_at        timestamptz    NOT NULL DEFAULT now(),
    updated_by_id     integer        REFERENCES application_user (id) ON DELETE SET NULL
);
CREATE INDEX book_author_id_idx ON book (author_id);

CREATE TABLE loan (
    id             integer       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    book_id        integer       NOT NULL REFERENCES book (id),
    borrower       varchar(120)  NOT NULL,
    lent           date          NOT NULL,
    due            date          NOT NULL,
    returned       date,
    created_at     timestamptz   NOT NULL DEFAULT now(),
    created_by_id  integer       REFERENCES application_user (id) ON DELETE SET NULL,
    updated_at     timestamptz   NOT NULL DEFAULT now(),
    updated_by_id  integer       REFERENCES application_user (id) ON DELETE SET NULL,
    CONSTRAINT loan_due_check      CHECK (due >= lent),
    CONSTRAINT loan_returned_check CHECK (returned >= lent)
);
CREATE INDEX loan_book_id_idx ON loan (book_id);

CREATE TRIGGER author_set_updated_at BEFORE UPDATE ON author
    FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER book_set_updated_at BEFORE UPDATE ON book
    FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER loan_set_updated_at BEFORE UPDATE ON loan
    FOR EACH ROW WHEN (OLD.* IS DISTINCT FROM NEW.*) EXECUTE FUNCTION set_updated_at();
