"""V37 exact, private SDK response evidence for each provider attempt."""


def translation_attempt_exchanges(conn, projects_file):
    # Existing attempts intentionally remain NULL: parsed targets cannot
    # reconstruct the original model response or its reported token usage.
    conn.execute("ALTER TABLE translation_attempts ADD COLUMN response_text TEXT")
    conn.execute("""ALTER TABLE translation_attempts ADD COLUMN response_tokens INTEGER
        CHECK (response_tokens IS NULL OR response_tokens >= 0)""")
