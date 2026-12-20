"""V38 durable public batch numbers, independent of SQLite row identities."""


def translation_batch_numbers(conn, projects_file):
    conn.execute('''CREATE TABLE translation_batch_numbers (
        number INTEGER PRIMARY KEY AUTOINCREMENT CHECK(number BETWEEN 1 AND 9007199254740990),
        batch_id TEXT NOT NULL UNIQUE REFERENCES translation_batches(id) ON DELETE CASCADE)''')
    conn.execute('''INSERT INTO translation_batch_numbers(batch_id)
        SELECT id FROM translation_batches ORDER BY rowid''')
    # Every canonical insertion path shares one allocator in the transaction
    # inserting the batch. Retention never removes the identity or sequence.
    conn.execute('''CREATE TRIGGER allocate_translation_batch_number
        AFTER INSERT ON translation_batches BEGIN
        INSERT INTO translation_batch_numbers(batch_id) VALUES (NEW.id);
        END''')
