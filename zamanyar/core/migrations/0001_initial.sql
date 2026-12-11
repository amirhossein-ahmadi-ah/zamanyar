-- Zamanyar initial schema.  All timestamps are UTC ISO-8601 strings.

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Every bot of the fleet.  The main bot's token lives in .env (token = '').
CREATE TABLE bots (
    bot_id     INTEGER PRIMARY KEY,
    username   TEXT    NOT NULL DEFAULT '',
    title      TEXT    NOT NULL DEFAULT '',
    token      TEXT    NOT NULL DEFAULT '',
    is_main    INTEGER NOT NULL DEFAULT 0,
    is_enabled INTEGER NOT NULL DEFAULT 1,
    capacity   INTEGER NOT NULL,
    added_at   TEXT    NOT NULL
);

CREATE TABLE groups (
    chat_id         INTEGER PRIMARY KEY,
    bot_id          INTEGER NOT NULL,
    title           TEXT    NOT NULL DEFAULT '',
    clock_enabled   INTEGER NOT NULL DEFAULT 1,
    template        TEXT,
    time_style      TEXT    NOT NULL DEFAULT 'both',
    paid            INTEGER NOT NULL DEFAULT 0,
    paid_at         TEXT,
    payer_id        INTEGER,
    registered_at   TEXT    NOT NULL,
    left_at         TEXT,
    last_hash       TEXT,
    last_update_at  TEXT,
    fail_count      INTEGER NOT NULL DEFAULT 0,
    notified        INTEGER NOT NULL DEFAULT 0,
    updates_ok      INTEGER NOT NULL DEFAULT 0,
    updates_failed  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_groups_bot ON groups (bot_id, left_at);

CREATE TABLE users (
    user_id    INTEGER NOT NULL,
    bot_id     INTEGER NOT NULL,
    name       TEXT    NOT NULL DEFAULT '',
    first_seen TEXT    NOT NULL,
    last_seen  TEXT    NOT NULL,
    blocked    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, bot_id)
);

CREATE TABLE payments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    charge_id   TEXT    NOT NULL UNIQUE,
    kind        TEXT    NOT NULL,          -- 'activation' | 'donation'
    chat_id     INTEGER,
    payer_id    INTEGER,
    amount_rial INTEGER NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE TABLE daily_stats (
    day            TEXT PRIMARY KEY,       -- Tehran calendar day, YYYY-MM-DD
    updates_ok     INTEGER NOT NULL DEFAULT 0,
    updates_failed INTEGER NOT NULL DEFAULT 0,
    new_groups     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE broadcasts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT    NOT NULL,
    target     TEXT    NOT NULL,
    total      INTEGER NOT NULL DEFAULT 0,
    ok         INTEGER NOT NULL DEFAULT 0,
    failed     INTEGER NOT NULL DEFAULT 0,
    finished   INTEGER NOT NULL DEFAULT 0,
    preview    TEXT    NOT NULL DEFAULT ''
);
