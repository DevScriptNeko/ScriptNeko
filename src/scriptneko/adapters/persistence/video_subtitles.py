# SPDX-License-Identifier: GPL-3.0-only
"""Project subtitles live in the backed-up database, never in the game."""

import json
import time
from uuid import uuid4

from .edits import EditUnitOfWork
from .projects import ProjectsRepository
from scriptneko.services.edits import EditError


def video_subtitles(conn, _projects_file):
    conn.execute("""CREATE TABLE project_video_subtitles (
        id TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        name TEXT NOT NULL, size INTEGER NOT NULL, fingerprint TEXT NOT NULL,
        duration_ms INTEGER NOT NULL, revision INTEGER NOT NULL,
        cue_count INTEGER NOT NULL, updated_at REAL NOT NULL,
        payload TEXT NOT NULL, payload_bytes INTEGER NOT NULL,
        UNIQUE (project_id, name, size, fingerprint))""")
    # Keep a project sequence even when its last track is deleted. This prevents
    # a stale save overwriting a re-created track with the same media key.
    conn.execute("""CREATE TABLE project_video_subtitle_revisions (
        project_id TEXT PRIMARY KEY NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL)""")
    conn.execute("""CREATE TRIGGER retire_project_video_subtitles
        AFTER UPDATE OF metadata ON projects WHEN NEW.metadata IS NULL BEGIN
            DELETE FROM project_video_subtitles WHERE project_id=NEW.id;
            DELETE FROM project_video_subtitle_revisions WHERE project_id=NEW.id;
        END""")


SUMMARY = "id,name,size,fingerprint,duration_ms,revision,cue_count,updated_at"


class SubtitleWork(EditUnitOfWork):
    def project(self, pid):
        return ProjectsRepository(self.connection).get(pid)

    def summaries(self, pid):
        rows = self.connection.execute(
            f"SELECT {SUMMARY} FROM project_video_subtitles WHERE project_id=? ORDER BY updated_at DESC,id",
            (pid,),
        )
        return [dict(row) for row in rows]

    def get(self, pid, identity):
        row = self.connection.execute(
            f"SELECT {SUMMARY},payload FROM project_video_subtitles WHERE project_id=? AND id=?",
            (pid, identity),
        ).fetchone()
        if not row:
            raise EditError("not_found", "Subtitle track not found")
        result = dict(row)
        result.update(json.loads(result.pop("payload")))
        return result

    def save(self, pid, data):
        key = (pid, data["name"], data["size"], data["fingerprint"])
        execute = self.connection.execute
        current = execute(
            """SELECT id,revision FROM project_video_subtitles
            WHERE project_id=? AND name=? AND size=? AND fingerprint=?""",
            key,
        ).fetchone()
        if (current["revision"] if current else 0) != data["expected_revision"]:
            raise EditError("conflict", "Subtitle track changed. Reload before saving.")
        identity = current["id"] if current else uuid4().hex
        payload = json.dumps(
            dict(cues=data["cues"], style=data["style"]),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        size = len(payload.encode("utf-8"))
        count, total = execute(
            """SELECT COUNT(*),COALESCE(SUM(payload_bytes),0)
            FROM project_video_subtitles WHERE project_id=? AND id<>?""",
            (pid, identity),
        ).fetchone()
        if count >= 1000 or total + size > 64 * 1024**2:
            raise EditError(
                "too_large", "Subtitle storage limit reached for this project"
            )
        revision = execute(
            """INSERT INTO project_video_subtitle_revisions VALUES(?,1)
            ON CONFLICT(project_id) DO UPDATE SET revision=revision+1 RETURNING revision""",
            (pid,),
        ).fetchone()[0]
        execute(
            """INSERT INTO project_video_subtitles
            (id,project_id,name,size,fingerprint,duration_ms,revision,cue_count,updated_at,payload,payload_bytes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(project_id,name,size,fingerprint) DO UPDATE SET
            duration_ms=excluded.duration_ms, revision=excluded.revision, cue_count=excluded.cue_count,
            updated_at=excluded.updated_at,payload=excluded.payload,payload_bytes=excluded.payload_bytes""",
            (
                identity,
                *key,
                data["duration_ms"],
                revision,
                len(data["cues"]),
                time.time(),
                payload,
                size,
            ),
        )
        return self.get(pid, identity)

    def remove(self, pid, identity, revision):
        deleted = self.connection.execute(
            """DELETE FROM project_video_subtitles
            WHERE project_id=? AND id=? AND revision=?""",
            (pid, identity, revision),
        )
        if not deleted.rowcount:
            self.get(pid, identity)
            raise EditError(
                "conflict", "Subtitle track changed. Reload before deleting."
            )
