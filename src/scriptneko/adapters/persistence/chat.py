"""Chat storage. DM remains account-wide; a project authorizes its use."""

import json
from functools import lru_cache
from scriptneko.domain.module_access import account_modules, module_allowed
from .sqlite import UnitOfWork
from .edits import EditsRepository
from .package_people import label_sql
from scriptneko.services.edits import EditError


class ChatRepository:
    def __init__(self, conn):
        self.conn = conn
        self.module_enabled = lru_cache(maxsize=256)(
            lambda uid, pid: module_allowed(self.conn, uid, pid, 'chat'))
        self.conn.create_function('sn_chat_module', 2, self.module_enabled)

    def account(self, user_id):
        user = self.conn.execute(
            "SELECT id,username,role,is_active FROM translator_users WHERE id=?",
            (user_id,),
        ).fetchone()
        if not user or not user["is_active"]:
            raise EditError("forbidden", "Active account required")
        return dict(user)

    def authorize(self, actor, project_id):
        user = self.account(actor.user_id)
        policy = EditsRepository(self.conn).authorize(actor, project_id, "chat")
        project = self.conn.execute(
            "SELECT metadata FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if not policy["admin"] and not json.loads(project["metadata"]).get(
            "allow_chat", True
        ):
            raise EditError("forbidden", "Chat disabled")
        return {"project_id": project_id, "admin": policy["admin"], "user": user}

    def contacts(self, project_id, exclude=None):
        return [
            dict(row)
            for row in self.conn.execute(
                """SELECT id,username FROM translator_users u
            WHERE is_active=1 AND sn_chat_module(u.id,?) AND (role='admin' OR EXISTS(SELECT 1 FROM translator_project_access a
            WHERE a.user_id=u.id AND a.project_id=?)) ORDER BY username COLLATE NOCASE,id""",
                (project_id, project_id),
            )
            if row["id"] != exclude
        ]

    @staticmethod
    def preview(row):
        if row["message_id"] is None:
            return None
        # Contact lists receive only a bounded, plain-text excerpt, never full history.
        excerpt = " ".join(row["body"].split())
        return {
            "id": row["message_id"], "from_user_id": row["from_user_id"],
            "from_username": row["from_username"], "created_at": row["created_at"],
            "excerpt": excerpt[:159] + "…" if len(excerpt) > 160 else excerpt,
        }

    def direct_message_previews(self, project_id, user_id):
        users = {}
        for row in self.conn.execute(
            """SELECT u.id,m.id AS message_id,m.from_user_id,m.body,m.created_at,sender.username AS from_username
               FROM translator_users u
               LEFT JOIN translator_chat_messages m ON m.id=(
                 SELECT MAX(latest.id) FROM translator_chat_messages latest
                 WHERE (latest.from_user_id=? AND latest.to_user_id=u.id)
                    OR (latest.from_user_id=u.id AND latest.to_user_id=?))
               LEFT JOIN translator_users sender ON sender.id=m.from_user_id
               WHERE u.is_active=1 AND u.id<>? AND sn_chat_module(u.id,?) AND (u.role='admin' OR EXISTS(
                 SELECT 1 FROM translator_project_access a WHERE a.user_id=u.id AND a.project_id=?))""",
            (user_id, user_id, user_id, project_id, project_id),
        ):
            users[row["id"]] = self.preview(row)
        return users

    def group(self, project_id, identity):
        row = self.conn.execute(
            "SELECT id,project_id,name,created_by,created_at,revision FROM translator_chat_groups WHERE id=? AND project_id=?",
            (identity, project_id),
        ).fetchone()
        if not row:
            raise EditError("not_found", "Group not found in project")
        return dict(row)

    def members(self, identity):
        return [
            dict(row)
            for row in self.conn.execute(
                """SELECT u.id,u.username FROM translator_chat_group_members m
            JOIN translator_users u ON u.id=m.user_id WHERE m.group_id=? ORDER BY u.username COLLATE NOCASE,u.id""",
                (identity,),
            )
        ]

    def groups(self, project_id, user_id=None):
        preview_columns = preview_joins = ""
        if user_id is not None:
            username = label_sql("translator_chat_group_messages", "latest", "from_user_id", "sender.username")
            preview_columns = f",latest.id AS message_id,latest.from_user_id,latest.body,latest.created_at AS message_created_at,{username} AS from_username"
            preview_joins = """LEFT JOIN translator_chat_group_messages latest ON latest.id=(
                SELECT MAX(m.id) FROM translator_chat_group_messages m WHERE m.group_id=g.id)
                LEFT JOIN translator_users sender ON sender.id=latest.from_user_id"""
        rows = [dict(row) for row in self.conn.execute(
            f"""SELECT g.id,g.project_id,g.name,g.created_by,g.created_at,g.revision{preview_columns} FROM translator_chat_groups g {preview_joins} WHERE project_id=?
            AND (? IS NULL OR EXISTS(SELECT 1 FROM translator_chat_group_members m WHERE m.group_id=g.id AND m.user_id=?))
            ORDER BY g.name COLLATE NOCASE,g.id""",
            (project_id, user_id, user_id),
        )]
        if user_id is not None:
            for row in rows:
                row['last_message'] = self.preview(row | {'created_at': row['message_created_at']})
                for key in ('message_id', 'from_user_id', 'body', 'message_created_at', 'from_username'):
                    row.pop(key)
        if not rows:
            return []
        by_id = {row['id']: row | {'members': []} for row in rows}
        # Use the same visible-group predicate, without an unbounded IN list.
        # Retained inactive members and per-group member ordering are preserved.
        for member in self.conn.execute(
            '''SELECT g.id AS group_id,u.id,u.username FROM translator_chat_groups g
               JOIN translator_chat_group_members m ON m.group_id=g.id
               JOIN translator_users u ON u.id=m.user_id WHERE g.project_id=?
               AND (? IS NULL OR EXISTS(SELECT 1 FROM translator_chat_group_members visible
                                        WHERE visible.group_id=g.id AND visible.user_id=?))
               ORDER BY g.id,u.username COLLATE NOCASE,u.id''', (project_id, user_id, user_id)):
            by_id[member['group_id']]['members'].append({'id': member['id'], 'username': member['username']})
        if user_id is not None:
            for group in self.conn.execute(
                '''SELECT g.id,COUNT(message.id) AS unread FROM translator_chat_groups g
                   JOIN translator_chat_group_members visible ON visible.group_id=g.id AND visible.user_id=?
                   LEFT JOIN translator_chat_group_reads read ON read.group_id=g.id AND read.user_id=?
                   LEFT JOIN translator_chat_group_messages message ON message.group_id=g.id
                        AND message.from_user_id IS NOT ? AND message.id>COALESCE(read.last_read_id,0)
                   WHERE g.project_id=? GROUP BY g.id''', (user_id, user_id, user_id, project_id)):
                by_id[group['id']]['unread'] = group['unread']
        return list(by_id.values())

    def unread_by_sender(self, user_id):
        if not account_modules(self.conn, user_id)['chat']:
            return {}
        return {
            row[0]: row[1]
            for row in self.conn.execute(
                """SELECT m.from_user_id,COUNT(*) FROM translator_chat_messages m
            JOIN translator_users sender ON sender.id=m.from_user_id AND sender.is_active=1
            JOIN translator_users recipient ON recipient.id=m.to_user_id AND recipient.is_active=1
            WHERE m.to_user_id=? AND m.is_read=0 AND EXISTS (
                SELECT 1 FROM projects p WHERE p.metadata IS NOT NULL
                AND sn_chat_module(recipient.id,p.id) AND sn_chat_module(sender.id,p.id)
                AND (recipient.role='admin' OR EXISTS (SELECT 1 FROM translator_project_access a
                    WHERE a.user_id=recipient.id AND a.project_id=p.id))
                AND (sender.role='admin' OR EXISTS (SELECT 1 FROM translator_project_access a
                    WHERE a.user_id=sender.id AND a.project_id=p.id)))
            GROUP BY m.from_user_id""", (user_id,),
            )
        }

    def unread(self, user_id):
        user = self.account(user_id)
        if not account_modules(self.conn, user_id)['chat']:
            return 0
        count = sum(self.unread_by_sender(user_id).values())
        rows = self.conn.execute(
            """SELECT p.id,COUNT(message.id) AS unread FROM translator_chat_groups g
            JOIN projects p ON p.id=g.project_id AND p.metadata IS NOT NULL
            JOIN translator_chat_group_members m ON m.group_id=g.id AND m.user_id=?
            LEFT JOIN translator_chat_group_reads read ON read.group_id=g.id AND read.user_id=?
            LEFT JOIN translator_chat_group_messages message ON message.group_id=g.id
                 AND message.from_user_id IS NOT ? AND message.id>COALESCE(read.last_read_id,0)
            WHERE ? OR EXISTS(SELECT 1 FROM translator_project_access a WHERE a.user_id=? AND a.project_id=p.id)
            GROUP BY g.id""",
            (user_id, user_id, user_id, user["role"] == "admin", user_id),
        )
        for row in rows:
            if self.module_enabled(user_id, row['id']):
                count += row['unread']
        return count

    @staticmethod
    def scope(kind, target, user_id):
        if kind == "group":
            return "translator_chat_group_messages", "m.group_id=?", (target,)
        return (
            "translator_chat_messages",
            "((m.from_user_id=? AND m.to_user_id=?) OR (m.from_user_id=? AND m.to_user_id=?))",
            (user_id, target, target, user_id),
        )

    def thread(self, kind, target, user_id, before, limit):
        table, scope, params = self.scope(kind, target, user_id)
        username = label_sql(table, 'm', 'from_user_id', 'u.username') if kind == 'group' else 'u.username'
        return [
            dict(row)
            for row in self.conn.execute(
                f"""SELECT m.*,{username} AS from_username FROM {table} m
            LEFT JOIN translator_users u ON u.id=m.from_user_id WHERE {scope} AND (?=0 OR m.id<?)
            ORDER BY m.id DESC LIMIT ?""",
                (*params, before, before, limit + 1),
            )
        ]

    def mark(self, kind, target, user_id, through):
        if not through:
            return
        table, scope, params = self.scope(kind, target, user_id)
        if not self.conn.execute(
            f"SELECT 1 FROM {table} m WHERE {scope} AND m.id=?", (*params, through)
        ).fetchone():
            raise EditError("not_found", "Read boundary not found in conversation")
        if kind == "user":
            self.conn.execute(
                "UPDATE translator_chat_messages SET is_read=1 WHERE from_user_id=? AND to_user_id=? AND id<=?",
                (target, user_id, through),
            )
        else:
            self.conn.execute(
                """INSERT INTO translator_chat_group_reads(group_id,user_id,last_read_id) VALUES (?,?,?)
                ON CONFLICT(group_id,user_id) DO UPDATE SET last_read_id=MAX(last_read_id,excluded.last_read_id)""",
                (target, user_id, through),
            )

    def send(self, kind, target, user_id, body):
        if kind == "user":
            table = "translator_chat_messages"
            identity = self.conn.execute(
                f"INSERT INTO {table}(from_user_id,to_user_id,body) VALUES (?,?,?)",
                (user_id, target, body),
            ).lastrowid
        else:
            table = "translator_chat_group_messages"
            identity = self.conn.execute(
                f"INSERT INTO {table}(from_user_id,group_id,body) VALUES (?,?,?)",
                (user_id, target, body),
            ).lastrowid
        return dict(
            self.conn.execute(
                f"""SELECT m.*,u.username AS from_username FROM {table} m
            JOIN translator_users u ON u.id=m.from_user_id WHERE m.id=?""",
                (identity,),
            ).fetchone()
        )

    def save_group(self, project_id, user_id, identity, name, members):
        if identity is None:
            identity = self.conn.execute(
                "INSERT INTO translator_chat_groups(project_id,name,created_by) VALUES (?,?,?)",
                (project_id, name, user_id),
            ).lastrowid
        else:
            changed = self.conn.execute(
                "UPDATE translator_chat_groups SET name=?,revision=revision+1 WHERE id=? AND project_id=?",
                (name, identity, project_id),
            )
            if changed.rowcount != 1:
                raise EditError('not_found', 'Group not found in project')
            self.conn.execute(
                "DELETE FROM translator_chat_group_members WHERE group_id=?",
                (identity,),
            )
        self.conn.executemany(
            "INSERT INTO translator_chat_group_members(group_id,user_id) VALUES (?,?)",
            [(identity, uid) for uid in members],
        )
        return self.group(project_id, identity) | {"members": self.members(identity)}

    def delete_group(self, project_id, identity):
        self.conn.execute("DELETE FROM translator_chat_groups WHERE id=? AND project_id=?", (identity, project_id))

    def receipt(self, actor, operation):
        row = self.conn.execute(
            "SELECT * FROM chat_operations WHERE actor_key=? AND operation_id=?",
            (actor, operation),
        ).fetchone()
        return dict(row) if row else None

    def record(self, actor, operation, fingerprint, result):
        self.conn.execute(
            "INSERT INTO chat_operations VALUES (?,?,?,?)",
            (actor, operation, fingerprint, json.dumps(result)),
        )

    def event(self, project, recipient, event, payload):
        self.conn.execute(
            "INSERT INTO chat_outbox(project_id,recipient_id,event,payload) VALUES (?,?,?,?)",
            (project, recipient, event, json.dumps(payload)),
        )

    def pending(self, now):
        return [
            dict(row)
            for row in self.conn.execute(
                "SELECT * FROM chat_outbox WHERE next_attempt<=? ORDER BY id LIMIT 100",
                (now,),
            )
        ]

    def delivered(self, identity, now, failed):
        if failed:
            self.conn.execute(
                "UPDATE chat_outbox SET attempts=attempts+1,next_attempt=? WHERE id=?",
                (now + 30, identity),
            )
        else:
            self.conn.execute("DELETE FROM chat_outbox WHERE id=?", (identity,))

    def delivery(self, project_id, user_id, event, payload):
        row = self.conn.execute(
            "SELECT metadata FROM projects WHERE id=? AND metadata IS NOT NULL",
            (project_id,),
        ).fetchone()
        if not row:
            return False
        user = self.account(user_id)
        if not self.module_enabled(user_id, project_id):
            return False
        if user["role"] != "admin" and (
            not json.loads(row["metadata"]).get("allow_chat", True)
            or not self.conn.execute(
                "SELECT 1 FROM translator_project_access WHERE project_id=? AND user_id=?",
                (project_id, user_id),
            ).fetchone()
        ):
            return False
        if event in {"chat_group_message", "chat_group_created", "chat_group_renamed"}:
            identity = payload.get("group_id", payload.get("id"))
            group = self.group(project_id, identity)
            # Events go to current members; admin can explicitly open any group.
            if user_id not in {m["id"] for m in self.members(group["id"])}:
                return False
        return True


class ChatWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.chat = ChatRepository(self.connection)
        return self
