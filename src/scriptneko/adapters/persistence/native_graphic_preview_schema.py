# SPDX-License-Identifier: GPL-3.0-only
"""Append-only native graphics preview migration."""


def native_graphic_previews(connection, _projects_file):
    connection.execute('''CREATE TABLE native_graphic_preview_jobs (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        import_id TEXT NOT NULL,
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        graphic_id TEXT NOT NULL,
        asset_id TEXT NOT NULL,
        pending TEXT NOT NULL,
        selected TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
        receipt TEXT,
        operation_id TEXT,
        result TEXT,
        FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id) ON DELETE CASCADE,
        UNIQUE(project_id,actor_id,operation_id),
        CHECK((receipt IS NULL AND operation_id IS NULL AND result IS NULL)
           OR (receipt IS NOT NULL AND operation_id IS NOT NULL AND result IS NOT NULL)))''')
    connection.execute('''CREATE TABLE native_graphic_preview_frames (
        job_id TEXT NOT NULL REFERENCES native_graphic_preview_jobs(id) ON DELETE CASCADE,
        frame TEXT NOT NULL,
        requested BLOB NOT NULL CHECK(length(requested) BETWEEN 1 AND 33554432),
        preview BLOB CHECK(preview IS NULL OR length(preview) BETWEEN 1 AND 33554432),
        PRIMARY KEY(job_id,frame)) WITHOUT ROWID''')
    connection.execute('''CREATE INDEX native_graphic_preview_pending_expiry
        ON native_graphic_preview_jobs(expires_at) WHERE receipt IS NULL''')
    connection.execute('''CREATE INDEX native_graphic_preview_asset_scope
        ON native_graphic_preview_jobs(project_id,import_id,asset_id,actor_id,graphic_id,created_at)''')
