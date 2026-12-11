-- Group-name clock: the bot also writes the time into the group's TITLE (costs one extra capacity unit).
ALTER TABLE groups ADD COLUMN name_clock     INTEGER NOT NULL DEFAULT 0;
ALTER TABLE groups ADD COLUMN base_title     TEXT;
ALTER TABLE groups ADD COLUMN title_template TEXT;
ALTER TABLE groups ADD COLUMN last_title     TEXT;
