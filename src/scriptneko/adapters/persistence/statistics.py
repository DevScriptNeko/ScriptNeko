"""Statistics over canonical editor entries, using the caller's read snapshot."""
from .projects import ProjectsUnitOfWork
from .package_people import label_sql, identity_sql


class StatisticsRepository:
    def __init__(self, connection):
        self.conn = connection

    def viewer(self, user_id):
        return self.conn.execute(
            'SELECT id,role,is_active,username FROM translator_users WHERE id=?',
            (user_id,),
        ).fetchone()

    def summary(self, project_id):
        conn = self.conn
        overview = conn.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN target_text IS NOT NULL AND target_text != '' AND target_text != source_text THEN 1 ELSE 0 END) AS translated,
                COUNT(DISTINCT file_key) AS file_count,
                COUNT(DISTINCT CASE WHEN speaker IS NOT NULL AND speaker != '' THEN speaker END) AS speaker_count,
                SUM(CASE WHEN source_text IS NOT NULL THEN LENGTH(source_text) ELSE 0 END) AS source_chars,
                SUM(CASE WHEN target_text IS NOT NULL AND target_text != '' THEN LENGTH(target_text) ELSE 0 END) AS target_chars,
                MAX(last_modified) AS last_modified
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=?
        """, (project_id,)).fetchone()

        files = conn.execute("""
            SELECT file_key,
                COUNT(*) AS total,
                SUM(CASE WHEN target_text IS NOT NULL AND target_text != '' AND target_text != source_text THEN 1 ELSE 0 END) AS translated,
                MAX(last_modified) AS last_modified
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=?
            GROUP BY file_key
            ORDER BY file_key
        """, (project_id,)).fetchall()

        speakers = conn.execute("""
            SELECT speaker,
                COUNT(*) AS total,
                SUM(CASE WHEN target_text IS NOT NULL AND target_text != '' AND target_text != source_text THEN 1 ELSE 0 END) AS translated
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=? AND speaker IS NOT NULL AND speaker != ''
            GROUP BY speaker
            ORDER BY total DESC, speaker
            LIMIT 30
        """, (project_id,)).fetchall()

        counts = dict(overview)
        for key in ('total','translated','file_count','speaker_count','source_chars','target_chars'):
            counts[key] = counts[key] or 0
        return {
            'overview': counts,
            'files': [dict(r) for r in files],
            'speakers': [dict(r) for r in speakers],
        }


    def page(self, project_id, user_id=None):
        conn = self.conn
        # Project: completed files vs total distinct files
        total_files = conn.execute(
            "SELECT COUNT(DISTINCT e.document_id) FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?",
            (project_id,)
        ).fetchone()[0] or 0

        completed_files = conn.execute(
            "SELECT COUNT(*) FROM translator_editor_file_status fs "
            "JOIN documents d ON d.id=fs.document_id WHERE d.project_id=? AND fs.status='complete' "
            "AND EXISTS (SELECT 1 FROM translator_editor_entries e WHERE e.document_id=d.id)",
            (project_id,)
        ).fetchone()[0] or 0

        total_dialogues = conn.execute(
            "SELECT COUNT(*) FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?",
            (project_id,)
        ).fetchone()[0] or 0

        total_edits = conn.execute("""
            SELECT COUNT(*) FROM translator_editor_history h
            JOIN translator_editor_entries e ON h.entry_id = e.id
            JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=?
        """, (project_id,)).fetchone()[0] or 0

        # Leaderboard – top 10 by edits in this project
        leaderboard = conn.execute(f"""
            SELECT {label_sql('translator_editor_history', 'h', 'user_id', 'u.username')} AS username, COUNT(*) AS edits
            FROM translator_editor_history h
            JOIN translator_editor_entries e ON h.entry_id = e.id
            JOIN documents d ON d.id=e.document_id
            LEFT JOIN translator_users u ON h.user_id = u.id
            WHERE d.project_id=? AND {identity_sql('translator_editor_history', 'h', 'user_id', 'u.id')} IS NOT NULL
            GROUP BY {identity_sql('translator_editor_history', 'h', 'user_id', 'u.id')}
            ORDER BY edits DESC, username COLLATE NOCASE, {identity_sql('translator_editor_history', 'h', 'user_id', 'u.id')}
            LIMIT 10
        """, (project_id,)).fetchall()

        user_stats = None
        if user_id:
            user_edits = conn.execute("""
                SELECT COUNT(*) FROM translator_editor_history h
                JOIN translator_editor_entries e ON h.entry_id = e.id
                JOIN documents d ON d.id=e.document_id
                WHERE d.project_id=? AND h.user_id=?
            """, (project_id, user_id)).fetchone()[0] or 0

            user_comments = conn.execute("""
                SELECT COUNT(*) FROM translator_comments c
                JOIN translator_editor_entries e ON c.entry_id=e.id
                JOIN documents d ON d.id=e.document_id
                WHERE c.kind='editor' AND d.project_id=? AND c.user_id=?
            """, (project_id, user_id)).fetchone()[0] or 0

            user_stats = {'edits': user_edits, 'comments': user_comments}

        # Entry stages are independent of file workflow metadata.
        pipeline_dialogues = {'untranslated': 0, 'translated': 0, 'edited': 0, 'approved': 0}
        pd_rows = conn.execute("""
            SELECT COALESCE(e.entry_status, 'untranslated') AS ps, COUNT(e.id) AS cnt
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id = ?
            GROUP BY ps
        """, (project_id,)).fetchall()
        for r in pd_rows:
            ps = r['ps'] or 'untranslated'
            if ps in pipeline_dialogues:
                pipeline_dialogues[ps] = r['cnt']

        # Pipeline: file counts per stage
        pipeline_files = {'untranslated': 0, 'translated': 0, 'edited': 0, 'approved': 0}
        pf_rows = conn.execute(
            "SELECT COALESCE(fs.pipeline_status,'untranslated') AS ps, COUNT(*) AS cnt "
            "FROM (SELECT DISTINCT d.id FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id "
            "WHERE d.project_id=?) doc "
            "LEFT JOIN translator_editor_file_status fs ON fs.document_id=doc.id GROUP BY ps",
            (project_id,)
        ).fetchall()
        for r in pf_rows:
            ps = r['ps'] or 'untranslated'
            if ps in pipeline_files:
                pipeline_files[ps] = r['cnt']

        # Word & character counts (source text)
        total_chars = total_words = 0
        for row in conn.execute('SELECT e.source_text FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?', (project_id,)):
            text = row['source_text'] or ''
            total_chars += len(text)
            total_words += len(text.split())

        # Activity: edit counts per day for last 30 days
        activity_rows = conn.execute("""
            SELECT DATE(h.edited_at) AS day, COUNT(*) AS cnt
            FROM translator_editor_history h
            JOIN translator_editor_entries e ON h.entry_id = e.id
            JOIN documents d ON d.id=e.document_id
            WHERE d.project_id = ?
              AND h.edited_at >= DATE('now', '-29 days')
              AND h.edited_at < DATE('now', '+1 day')
            GROUP BY DATE(h.edited_at)
            ORDER BY day
        """, (project_id,)).fetchall()
        activity = [{'day': r['day'], 'cnt': r['cnt']} for r in activity_rows]

        return {
            'project': {
                'total_files': total_files,
                'completed_files': completed_files,
                'total_dialogues': total_dialogues,
                'total_edits': total_edits,
                'total_chars': total_chars,
                'total_words': total_words,
                'pipeline_dialogues': pipeline_dialogues,
                'pipeline_files': pipeline_files,
            },
            'leaderboard': [dict(r) for r in leaderboard],
            'user': user_stats,
            'activity': activity,
            'activity_today': conn.execute("SELECT DATE('now')").fetchone()[0],
        }


class StatisticsWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.statistics = StatisticsRepository(self.connection)
        return self
