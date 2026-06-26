-- Sequences for surrogate keys (sessions uses explicit IDs, no sequence needed)
CREATE SEQUENCE IF NOT EXISTS legislators_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS committees_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS districts_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS bills_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS sources_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS datasets_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS observations_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS legislator_terms_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS committee_memberships_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS committee_bills_id_seq START 1;

-- Sessions are seeded arithmetically, not ingested via adapter.
-- id == session_number for simplicity.
CREATE TABLE IF NOT EXISTS sessions (
    id              INTEGER PRIMARY KEY,
    session_number  INTEGER NOT NULL UNIQUE,
    start_year      INTEGER NOT NULL,
    end_year        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS legislators (
    id   INTEGER PRIMARY KEY DEFAULT nextval('legislators_id_seq'),
    name TEXT    NOT NULL UNIQUE   -- canonical normalized form
);

CREATE TABLE IF NOT EXISTS committees (
    id   INTEGER PRIMARY KEY DEFAULT nextval('committees_id_seq'),
    name TEXT    NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS districts (
    id   INTEGER PRIMARY KEY DEFAULT nextval('districts_id_seq'),
    name TEXT    NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS bills (
    id        INTEGER PRIMARY KEY DEFAULT nextval('bills_id_seq'),
    bill_code TEXT    NOT NULL UNIQUE   -- canonical normalized form, e.g. "H.1234"
);

CREATE TABLE IF NOT EXISTS sources (
    id           INTEGER   PRIMARY KEY DEFAULT nextval('sources_id_seq'),
    name         TEXT      NOT NULL,
    url          TEXT,
    description  TEXT,
    retrieved_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS datasets (
    id            INTEGER   PRIMARY KEY DEFAULT nextval('datasets_id_seq'),
    source_id     INTEGER   NOT NULL REFERENCES sources(id),
    metric_name   TEXT      NOT NULL,
    description   TEXT,
    axis_affinity TEXT      NOT NULL,   -- JSON array: e.g. '["session","legislator"]'
    dataset_type  TEXT      NOT NULL,   -- "axis_defining" | "axis_populating"
    ingested_at   TIMESTAMP DEFAULT current_timestamp,
    UNIQUE (source_id, metric_name)
);

CREATE TABLE IF NOT EXISTS legislator_terms (
    id             INTEGER PRIMARY KEY DEFAULT nextval('legislator_terms_id_seq'),
    legislator_id  INTEGER NOT NULL REFERENCES legislators(id),
    session_id     INTEGER NOT NULL REFERENCES sessions(id),
    district_id    INTEGER REFERENCES districts(id),
    source_id      INTEGER NOT NULL REFERENCES sources(id),
    chamber        TEXT,
    UNIQUE (legislator_id, session_id)
);

CREATE TABLE IF NOT EXISTS committee_memberships (
    id             INTEGER PRIMARY KEY DEFAULT nextval('committee_memberships_id_seq'),
    legislator_id  INTEGER NOT NULL REFERENCES legislators(id),
    committee_id   INTEGER NOT NULL REFERENCES committees(id),
    session_id     INTEGER NOT NULL REFERENCES sessions(id),
    source_id      INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (legislator_id, committee_id, session_id)
);

CREATE TABLE IF NOT EXISTS committee_bills (
    id           INTEGER PRIMARY KEY DEFAULT nextval('committee_bills_id_seq'),
    committee_id INTEGER NOT NULL REFERENCES committees(id),
    session_id   INTEGER NOT NULL REFERENCES sessions(id),
    bill_id      INTEGER NOT NULL REFERENCES bills(id),
    source_id    INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (committee_id, session_id, bill_id)
);

CREATE SEQUENCE IF NOT EXISTS roll_calls_id_seq START 1;
CREATE SEQUENCE IF NOT EXISTS roll_call_votes_id_seq START 1;

CREATE TABLE IF NOT EXISTS roll_calls (
    id               INTEGER PRIMARY KEY DEFAULT nextval('roll_calls_id_seq'),
    session_id       INTEGER NOT NULL REFERENCES sessions(id),
    bill_id          INTEGER REFERENCES bills(id),
    roll_call_number INTEGER NOT NULL,
    description      TEXT,
    vote_date        TEXT,
    yeas             INTEGER,
    nays             INTEGER,
    not_voting       INTEGER,
    source_id        INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (session_id, roll_call_number)
);

CREATE TABLE IF NOT EXISTS roll_call_votes (
    id            INTEGER PRIMARY KEY DEFAULT nextval('roll_call_votes_id_seq'),
    roll_call_id  INTEGER NOT NULL REFERENCES roll_calls(id),
    legislator_id INTEGER NOT NULL REFERENCES legislators(id),
    vote          TEXT    NOT NULL,
    source_id     INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (roll_call_id, legislator_id)
);

-- All measured values land here. Which FK columns are populated
-- must match the parent dataset's axis_affinity (enforced in application code).
CREATE TABLE IF NOT EXISTS observations (
    id             INTEGER   PRIMARY KEY DEFAULT nextval('observations_id_seq'),
    dataset_id     INTEGER   NOT NULL REFERENCES datasets(id),
    session_id     INTEGER   REFERENCES sessions(id),
    legislator_id  INTEGER   REFERENCES legislators(id),
    committee_id   INTEGER   REFERENCES committees(id),
    district_id    INTEGER   REFERENCES districts(id),
    bill_id        INTEGER   REFERENCES bills(id),
    value          TEXT      NOT NULL,
    observed_at    TIMESTAMP
);
