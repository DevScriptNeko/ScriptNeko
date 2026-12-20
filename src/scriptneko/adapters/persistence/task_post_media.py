"""V44: post-owned attachment bytes and durable, portable reactions."""


def task_post_media(conn, _):
    conn.execute('CREATE UNIQUE INDEX task_comment_parent ON translator_task_comments(task_id,id)')
    sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='task_attachments'").fetchone()
    conn.execute('''CREATE TABLE task_attachments_v44 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL REFERENCES translator_tasks(id) ON DELETE CASCADE,
        comment_id INTEGER,
        user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        filename TEXT NOT NULL,
        size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 8388608),
        sha256 TEXT NOT NULL,
        content BLOB NOT NULL CHECK(length(content)=size),
        media_type TEXT CHECK(media_type IN ('image/png','image/jpeg','image/webp','image/gif')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_id,comment_id) REFERENCES translator_task_comments(task_id,id) ON DELETE CASCADE)''')
    conn.execute('''INSERT INTO task_attachments_v44(id,task_id,user_id,filename,size,sha256,content,created_at)
        SELECT id,task_id,user_id,filename,size,sha256,content,created_at FROM task_attachments''')
    conn.execute('DROP TABLE task_attachments')
    conn.execute('ALTER TABLE task_attachments_v44 RENAME TO task_attachments')
    conn.execute('CREATE INDEX task_attachments_page ON task_attachments(task_id,comment_id,id)')
    if sequence:
        conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='task_attachments'", (sequence[0],))
    conn.execute('''CREATE TRIGGER package_attribution_delete_task_attachments AFTER DELETE ON task_attachments
        BEGIN DELETE FROM package_attributions WHERE table_name='task_attachments' AND row_id=CAST(OLD.id AS TEXT); END''')
    conn.execute('''CREATE TABLE task_post_reactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL REFERENCES translator_tasks(id) ON DELETE CASCADE,
        comment_id INTEGER,
        user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        username TEXT NOT NULL,
        reaction TEXT NOT NULL CHECK(reaction IN ('👍','❤️','😂','😮','😢','😡','🎉','🙏')),
        origin TEXT NOT NULL DEFAULT 'account' CHECK(origin IN ('account','historical')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_id,comment_id) REFERENCES translator_task_comments(task_id,id) ON DELETE CASCADE)''')
    conn.execute("CREATE UNIQUE INDEX task_root_reaction_account ON task_post_reactions(task_id,user_id) WHERE comment_id IS NULL AND user_id IS NOT NULL AND origin='account'")
    conn.execute("CREATE UNIQUE INDEX task_reply_reaction_account ON task_post_reactions(task_id,comment_id,user_id) WHERE comment_id IS NOT NULL AND user_id IS NOT NULL AND origin='account'")
    conn.execute('CREATE INDEX task_reactions_post ON task_post_reactions(task_id,comment_id,reaction,id)')
    conn.execute('''CREATE TRIGGER package_attribution_delete_task_post_reactions AFTER DELETE ON task_post_reactions
        BEGIN DELETE FROM package_attributions WHERE table_name='task_post_reactions' AND row_id=CAST(OLD.id AS TEXT); END''')
