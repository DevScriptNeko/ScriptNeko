"""Frozen pre-versioning SQLite schema. Do not edit; add a migration instead."""

SCHEMA = """
    CREATE TABLE IF NOT EXISTS translator_users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role          TEXT NOT NULL DEFAULT 'translator' CHECK (role IN ('admin','translator')),
        is_active     INTEGER DEFAULT 1,
        created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
        created_by    INTEGER NULL
    );

    CREATE TABLE IF NOT EXISTS translator_project_access (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id        INTEGER NOT NULL,
        project_folder TEXT NOT NULL,
        granted_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        granted_by     INTEGER NOT NULL,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE CASCADE,
        UNIQUE (user_id, project_folder)
    );

    CREATE TABLE IF NOT EXISTS translator_edit_history (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        file_key   TEXT NOT NULL,
        unit_id    TEXT NOT NULL,
        user_id    INTEGER NULL,
        old_text   TEXT,
        new_text   TEXT NOT NULL,
        edited_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
        ip_address TEXT,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE INDEX IF NOT EXISTS idx_hist_file ON translator_edit_history(file_key);
    CREATE INDEX IF NOT EXISTS idx_hist_unit ON translator_edit_history(unit_id);

    CREATE TABLE IF NOT EXISTS translator_comments (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        file_key     TEXT NOT NULL,
        unit_id      TEXT NOT NULL,
        user_id      INTEGER NULL,
        comment_text TEXT NOT NULL,
        created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE INDEX IF NOT EXISTS idx_comm_unit ON translator_comments(file_key, unit_id);

    CREATE TABLE IF NOT EXISTS translator_glossary (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        term           TEXT NOT NULL,
        translation    TEXT,
        notes          TEXT,
        created_by     INTEGER NULL,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (created_by) REFERENCES translator_users(id) ON DELETE SET NULL,
        UNIQUE (project_folder, term)
    );

    CREATE TABLE IF NOT EXISTS translator_translation_memory (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        source_text    TEXT NOT NULL,
        target_text    TEXT NOT NULL,
        usage_count    INTEGER DEFAULT 1,
        last_used_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
        created_by     INTEGER NULL,
        FOREIGN KEY (created_by) REFERENCES translator_users(id) ON DELETE SET NULL,
        UNIQUE (project_folder, source_text)
    );

    CREATE TABLE IF NOT EXISTS translator_editor_entries (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        file_key       TEXT NOT NULL,
        unit_id        TEXT NOT NULL,
        source_text    TEXT,
        target_text    TEXT,
        speaker        TEXT,
        unit_order     INTEGER DEFAULT 0,
        last_edited_by INTEGER NULL,
        last_modified  DATETIME DEFAULT CURRENT_TIMESTAMP,
        is_locked      INTEGER DEFAULT 0,
        UNIQUE(project_folder, file_key, unit_id),
        FOREIGN KEY(last_edited_by) REFERENCES translator_users(id) ON DELETE SET NULL
    );
    CREATE INDEX IF NOT EXISTS idx_ee_file ON translator_editor_entries(project_folder, file_key);
    CREATE INDEX IF NOT EXISTS idx_ee_project_order ON translator_editor_entries(project_folder, file_key, unit_order);

    CREATE TABLE IF NOT EXISTS translator_editor_sync_meta (
        project_folder TEXT NOT NULL,
        file_key       TEXT NOT NULL,
        src_mtime      REAL DEFAULT 0,
        out_mtime      REAL DEFAULT 0,
        template_sig   TEXT DEFAULT '',
        PRIMARY KEY(project_folder, file_key)
    );

    CREATE TABLE IF NOT EXISTS translator_editor_history (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id  INTEGER NOT NULL,
        user_id   INTEGER NULL,
        old_text  TEXT,
        new_text  TEXT,
        edited_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(entry_id) REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS translator_editor_attachments (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id       INTEGER NOT NULL,
        project_folder TEXT NOT NULL,
        file_key       TEXT NOT NULL,
        filename       TEXT NOT NULL,
        user_id        INTEGER NULL,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(entry_id) REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );
    CREATE INDEX IF NOT EXISTS idx_attach_entry ON translator_editor_attachments(entry_id);
    CREATE INDEX IF NOT EXISTS idx_attach_file ON translator_editor_attachments(project_folder, file_key);

    CREATE TABLE IF NOT EXISTS translator_editor_file_status (
        project_folder TEXT NOT NULL,
        file_key       TEXT NOT NULL,
        status         TEXT DEFAULT 'incomplete' CHECK(status IN ('complete','incomplete')),
        updated_by     INTEGER NULL,
        updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(project_folder, file_key),
        FOREIGN KEY(updated_by) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS translator_dialogue_files (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        filename       TEXT NOT NULL,
        role           TEXT DEFAULT 'target' CHECK(role IN ('source','target')),
        status         TEXT DEFAULT 'incomplete' CHECK(status IN ('complete','incomplete')),
        dialogue_count INTEGER DEFAULT 0,
        last_sync      DATETIME DEFAULT NULL,
        UNIQUE(project_folder, filename)
    );

    CREATE TABLE IF NOT EXISTS translator_dialogues (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder   TEXT NOT NULL,
        dialogue_key     TEXT NOT NULL,
        speaker_id       TEXT,
        ns_tag           TEXT,
        bustup_tag       TEXT,
        voice_tag        TEXT,
        wait_tag         TEXT,
        report_tag       TEXT,
        lipsync_tag      TEXT,
        source_content   TEXT,
        target_content   TEXT,
        source_file      TEXT,
        target_file      TEXT,
        order_in_file    INTEGER DEFAULT 0,
        last_edited_by   INTEGER NULL,
        last_modified    DATETIME DEFAULT CURRENT_TIMESTAMP,
        is_locked        INTEGER DEFAULT 0,
        UNIQUE(project_folder, dialogue_key),
        FOREIGN KEY(last_edited_by) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE INDEX IF NOT EXISTS idx_dlg_project ON translator_dialogues(project_folder);
    CREATE INDEX IF NOT EXISTS idx_dlg_key ON translator_dialogues(project_folder, dialogue_key);

    CREATE TABLE IF NOT EXISTS translator_dialogue_history (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        dialogue_id   INTEGER NOT NULL,
        user_id       INTEGER NULL,
        old_content   TEXT,
        new_content   TEXT NOT NULL,
        edited_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        ip_address    TEXT,
        FOREIGN KEY(dialogue_id) REFERENCES translator_dialogues(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS translator_editor_notifications (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id        INTEGER NOT NULL,
        project_folder TEXT NOT NULL,
        file_key       TEXT,
        entry_id       INTEGER,
        unit_id        TEXT,
        from_user_id   INTEGER NULL,
        from_username  TEXT,
        message        TEXT NOT NULL,
        is_read        INTEGER DEFAULT 0,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_notif_user ON translator_editor_notifications(user_id, is_read);

    CREATE TABLE IF NOT EXISTS translator_chat_messages (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        from_user_id   INTEGER NOT NULL,
        to_user_id     INTEGER NOT NULL,
        body           TEXT NOT NULL,
        is_read        INTEGER DEFAULT 0,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (from_user_id) REFERENCES translator_users(id) ON DELETE CASCADE,
        FOREIGN KEY (to_user_id)   REFERENCES translator_users(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_chat_pair ON translator_chat_messages(from_user_id, to_user_id, id);

    CREATE TABLE IF NOT EXISTS translator_chat_groups (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        name           TEXT NOT NULL,
        created_by     INTEGER NULL,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (created_by) REFERENCES translator_users(id) ON DELETE SET NULL
    );
    CREATE INDEX IF NOT EXISTS idx_chatgrp_folder ON translator_chat_groups(project_folder);

    CREATE TABLE IF NOT EXISTS translator_chat_group_members (
        group_id  INTEGER NOT NULL,
        user_id   INTEGER NOT NULL,
        added_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (group_id, user_id),
        FOREIGN KEY (group_id) REFERENCES translator_chat_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_chatgrp_member_user ON translator_chat_group_members(user_id);

    CREATE TABLE IF NOT EXISTS translator_chat_group_messages (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id       INTEGER NOT NULL,
        from_user_id   INTEGER NOT NULL,
        body           TEXT NOT NULL,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (group_id) REFERENCES translator_chat_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (from_user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_chatgrp_msg_group ON translator_chat_group_messages(group_id, id);

    CREATE TABLE IF NOT EXISTS translator_chat_group_reads (
        group_id     INTEGER NOT NULL,
        user_id      INTEGER NOT NULL,
        last_read_id INTEGER DEFAULT 0,
        PRIMARY KEY (group_id, user_id),
        FOREIGN KEY (group_id) REFERENCES translator_chat_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS translator_editor_file_groups (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder TEXT NOT NULL,
        group_name     TEXT NOT NULL,
        file_keys      TEXT NOT NULL DEFAULT '[]',
        sort_order     INTEGER DEFAULT 0,
        created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(project_folder, group_name)
    );

    CREATE TABLE IF NOT EXISTS translator_user_roles (
        user_id INTEGER NOT NULL,
        role    TEXT NOT NULL CHECK(role IN ('translator','editor','proofreader')),
        PRIMARY KEY(user_id, role),
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS translator_user_project_roles (
        user_id        INTEGER NOT NULL,
        project_folder TEXT NOT NULL,
        role           TEXT NOT NULL CHECK(role IN ('translator','editor','proofreader')),
        PRIMARY KEY(user_id, project_folder, role),
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS translator_file_assignments (
        project_folder TEXT NOT NULL,
        file_key       TEXT NOT NULL,
        user_id        INTEGER NOT NULL,
        assigned_by    INTEGER NULL,
        assigned_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(project_folder, file_key),
        FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS translator_tasks (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        project_folder  TEXT NOT NULL,
        title           TEXT NOT NULL,
        body            TEXT,
        status          TEXT NOT NULL DEFAULT 'todo' CHECK(status IN ('todo','in_progress','resolved')),
        category        TEXT DEFAULT 'other',
        assigned_to     INTEGER NULL,
        assign_everyone INTEGER NOT NULL DEFAULT 0,
        file_key        TEXT,
        entry_id        INTEGER,
        unit_id         TEXT,
        created_by      INTEGER NULL,
        created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (assigned_to) REFERENCES translator_users(id) ON DELETE SET NULL,
        FOREIGN KEY (created_by) REFERENCES translator_users(id) ON DELETE SET NULL
    );
    CREATE INDEX IF NOT EXISTS idx_tasks_folder ON translator_tasks(project_folder, status);

    CREATE TABLE IF NOT EXISTS translator_task_comments (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id    INTEGER NOT NULL,
        user_id    INTEGER NULL,
        body       TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (task_id) REFERENCES translator_tasks(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES translator_users(id) ON DELETE SET NULL
    );
    CREATE INDEX IF NOT EXISTS idx_taskcomments_task ON translator_task_comments(task_id, id);
    """
