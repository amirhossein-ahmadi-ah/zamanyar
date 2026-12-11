-- Who opened each group panel: only that person may press its buttons.
CREATE TABLE panels (
    chat_id    INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    opener_id  INTEGER NOT NULL,
    created_at TEXT    NOT NULL,
    PRIMARY KEY (chat_id, message_id)
);
