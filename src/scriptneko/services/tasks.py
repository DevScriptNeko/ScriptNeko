"""Project task use cases: current authority, conditional metadata and retry."""

from hashlib import sha256
from datetime import date, datetime
import json
import logging
import re
import unicodedata
from .edits import Actor, EditError
from .discussion_pages import integer, page_query
from scriptneko.text import unicode_text
from scriptneko.domain.mentions import mentioned_account_ids
from scriptneko.domain.project_graphics import MAX_FILE_BYTES as MAX_GRAPHIC_FILE_BYTES

CATEGORIES = {"typo", "code", "story", "ingame", "other", "translation", "proofreading", "testing"}
STATUSES = {"todo", "in_progress", "resolved"}
PRIORITIES = {"low", "normal", "high", "urgent"}
WORKSPACE_FIELDS = {"priority", "due_date", "labels", "progress", "checklist"}
EDIT_FIELDS = {"title", "body", "status", "category", "assigned_to", "assign_everyone"} | WORKSPACE_FIELDS
MAX_ATTACHMENT_SIZE = 8 * 1024 * 1024
MAX_TASK_ATTACHMENTS = 20
MAX_TASK_ATTACHMENT_BYTES = 32 * 1024 * 1024
MAX_TASK_GRAPHIC_ARCHIVE_FILES = 100
MAX_TASK_GRAPHIC_ARCHIVE_BYTES = 128 * 1024 * 1024
REACTIONS = ('👍', '❤️', '😂', '😮', '😢', '😡', '🎉', '🙏')
CREATE_FIELDS = {
    "command_version",
    "title",
    "body",
    "category",
    "assigned_to",
    "assign_everyone",
    "entry_id",
    "document_id",
    "kind",
    "poll_options",
} | WORKSPACE_FIELDS


def activity_query(values):
    """Bounded activity reads; UTC bounds are inclusive since/exclusive until."""
    allowed = {"limit", "offset", "q", "user_id", "since", "until"}
    if not isinstance(values, dict) or set(values) - allowed:
        raise EditError("invalid", "Unknown activity query fields")
    result = page_query({key: value for key, value in values.items() if key in {"limit", "offset"}})
    query = values.get("q", "")
    if not unicode_text(query) or len(query) > 200 or any(ord(char) < 32 for char in query):
        raise EditError("invalid", "Invalid activity search")
    result["q"] = query.strip()
    user = values.get("user_id")
    result["user_id"] = None if user is None else (
        "anonymous" if user == "anonymous" else integer(user, "user_id", 1)
    )
    for name in ("since", "until"):
        value = values.get(name)
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
                raise EditError("invalid", f"Invalid {name}; expected UTC YYYY-MM-DDTHH:MM:SSZ")
            try:
                value = datetime.fromisoformat(value[:-1]).isoformat(" ", timespec="seconds")
            except ValueError:
                raise EditError("invalid", f"Invalid {name}") from None
        result[name] = value
    if result["since"] is not None and result["until"] is not None and result["since"] >= result["until"]:
        raise EditError("invalid", "since must precede until")
    return result


def positive_id(value):
    return type(value) is int and 0 < value <= (1 << 63) - 1


def text(value, name, limit, *, required=False):
    if (
        not unicode_text(value)
        or len(value) > limit
        or (required and not value.strip())
    ):
        raise EditError(
            "invalid",
            f"{name} must be text up to {limit} characters"
            + (" and nonempty" if required else ""),
        )
    return value.strip()


def workspace_values(values):
    """Validate only supplied fields: adding defaults must not rewrite old receipt hashes."""
    result = {key: value for key, value in values.items() if key in WORKSPACE_FIELDS}
    if "priority" in result and (not isinstance(result["priority"], str) or result["priority"] not in PRIORITIES):
        raise EditError("invalid", "Invalid priority")
    if "due_date" in result and result["due_date"] is not None:
        value = result["due_date"]
        try:
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError()
            date.fromisoformat(value)
        except ValueError:
            raise EditError("invalid", "due_date must be a calendar date YYYY-MM-DD or null") from None
    if "progress" in result and (type(result["progress"]) is not int or not 0 <= result["progress"] <= 100):
        raise EditError("invalid", "progress must be an integer from 0 to 100")
    if "labels" in result:
        labels = result["labels"]
        if not isinstance(labels, list) or len(labels) > 20:
            raise EditError("invalid", "Supply up to 20 labels")
        normalized = [text(value, "label", 40, required=True) for value in labels]
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise EditError("invalid", "Labels must be unique ignoring case")
        result["labels"] = normalized
    if "checklist" in result:
        checklist = result["checklist"]
        if not isinstance(checklist, list) or len(checklist) > 50:
            raise EditError("invalid", "Supply up to 50 checklist items")
        normalized, identities = [], set()
        for item in checklist:
            if not isinstance(item, dict) or set(item) != {"id", "text", "done"}:
                raise EditError("invalid", "Checklist requires id, text and done")
            identity = item["id"]
            if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", identity) or identity in identities or type(item["done"]) is not bool:
                raise EditError("invalid", "Invalid checklist item ID or done flag")
            identities.add(identity)
            normalized.append(dict(id=identity, text=text(item["text"], "checklist text", 200, required=True), done=item["done"]))
        result["checklist"] = normalized
    return result


class Tasks:
    def __init__(self, work, publish=None, *, archives, media=None, notifications_changed=None):
        self.work = work
        self.publish = publish or (lambda *args: None)
        self.media = media
        self.archives = archives
        self.notifications_changed = notifications_changed

    @staticmethod
    def authorize(repo, actor, project_id):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None and not positive_id(actor.user_id)
        ):
            raise EditError("invalid", "Valid actor required")
        if not unicode_text(actor.guest_key) or not unicode_text(actor.guest_stamp):
            raise EditError("invalid", "Guest identity must be text")
        if not unicode_text(project_id) or not project_id:
            raise EditError("invalid", "Project ID required")
        return repo.authorize(actor, project_id)

    @staticmethod
    def task(repo, project_id, identity):
        if not positive_id(identity):
            raise EditError("invalid", "Positive task ID required")
        result = repo.get(project_id, identity)
        if not result:
            raise EditError("not_found", "Task not found in project")
        return result

    @staticmethod
    def public(row, actor, policy):
        if policy.get('modules', {}).get('dialogues') is False:
            row = row | dict.fromkeys(('document_id', 'entry_id', 'file_key', 'unit_id'))
        return row | {
            "can_delete": bool(
                policy["admin"]
                or (actor.user_id is not None and row["created_by"] == actor.user_id)
            )
        }

    @staticmethod
    def public_poll(repo, row, actor, policy):
        poll = repo.poll(row['id'], actor.user_id)
        if poll is None:
            return None
        return poll | dict(can_vote=actor.user_id is not None and not poll['closed'],
                           can_manage=bool(policy['admin'] or (actor.user_id is not None and row['created_by'] == actor.user_id)))

    def poll_command(self, actor, project_id, task_id, action, values):
        """Actor identity comes from the session; vote and close share one write transaction."""
        fields = {'vote': {'option_id', 'operation_id'}, 'close': {'closed', 'expected_revision', 'operation_id'}}
        if action not in fields or not isinstance(values, dict) or set(values) != fields[action]:
            raise EditError('invalid', 'Unsupported poll fields')
        operation = values['operation_id']
        self.attachment_operation(operation)
        data = {key: value for key, value in values.items() if key != 'operation_id'}
        if action == 'vote':
            if data['option_id'] is not None and not positive_id(data['option_id']):
                raise EditError('invalid', 'Positive option_id or null required')
        elif type(data['closed']) is not bool or type(data['expected_revision']) is not int or data['expected_revision'] < 0:
            raise EditError('invalid', 'Boolean closed and expected_revision required')
        fingerprint = sha256(json.dumps([project_id, task_id, 'poll_' + action, data], sort_keys=True).encode()).hexdigest()
        with self.work(write=True) as work:
            repo = work.tasks
            policy = self.authorize(repo, actor, project_id)
            if actor.user_id is None:
                raise EditError('sign_in_required', 'Sign in required to vote')
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'operation_id already used for another task operation')
                return receipt['result']
            row = self.task(repo, project_id, task_id)
            poll = self.public_poll(repo, row, actor, policy)
            if poll is None:
                raise EditError('invalid', 'This task is not a poll')
            if action == 'vote':
                if poll['closed']:
                    raise EditError('conflict', 'Poll is closed')
                if data['option_id'] is not None and not repo.poll_option(task_id, data['option_id']):
                    raise EditError('invalid', 'Option does not belong to this poll')
                repo.vote(task_id, actor.user_id, data['option_id'])
            else:
                if not poll['can_manage']:
                    raise EditError('forbidden', 'Only the creator or administrator can manage this poll')
                if row['revision'] != data['expected_revision']:
                    raise EditError('conflict', 'Task changed; reload it before saving')
                repo.close_poll(task_id, data['closed'])
                repo.record_activity(task_id, actor.user_id, 'updated', row['revision'] + 1,
                                     {'poll_closed': dict(before=poll['closed'], after=data['closed'])})
            result = dict(success=True, task_id=task_id, operation_id=operation,
                          revision=row['revision'] + (action == 'close'))
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
        self.emit(project_id, 'task_updated', {'task_id': task_id})
        return result

    @staticmethod
    def query(values):
        if not isinstance(values, dict) or set(values) - {
            "limit",
            "offset",
            "status",
            "category",
            "q",
            "priority", "assignee", "label", "due", "sort", "entry_id",
        }:
            raise EditError("invalid", "Unknown task query fields")
        result = {"limit": 50, "offset": 0, "status": "all", "category": "all", "q": "",
                  "priority": "all", "assignee": "all", "label": "", "due": "all", "sort": "default",
                  "entry_id": None}
        for key, maximum in [("limit", 100), ("offset", 1000000)]:
            if key in values:
                value = values[key]
                if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,7}", value):
                    raise EditError("invalid", "Invalid task pagination")
                result[key] = int(value)
            if not (1 if key == "limit" else 0) <= result[key] <= maximum:
                raise EditError("invalid", "Task pagination outside limits")
        for key, allowed in [
            ("status", STATUSES | {"all", "unread"}),
            ("category", CATEGORIES | {"all"}),
            ("priority", PRIORITIES | {"all"}),
            ("due", {"all", "overdue", "scheduled", "unscheduled"}),
            ("sort", {"default", "newest", "oldest", "updated", "priority", "due", "title"}),
        ]:
            value = values.get(key, result[key])
            if not isinstance(value, str) or value not in allowed:
                raise EditError("invalid", "Invalid task filter")
            result[key] = value
        result["q"] = text(values.get("q", ""), "q", 300)
        result["label"] = text(values.get("label", ""), "label", 40)
        assignee = values.get("assignee", "all")
        if not isinstance(assignee, str) or (assignee not in {"all", "me", "unassigned", "everyone"} and
                (not re.fullmatch(r"[0-9]{1,19}", assignee) or not positive_id(int(assignee)))):
            raise EditError("invalid", "Invalid assignee filter")
        result["assignee"] = assignee
        if "entry_id" in values:
            entry = values["entry_id"]
            if not isinstance(entry, str) or not re.fullmatch(r"[0-9]{1,19}", entry) or not positive_id(int(entry)):
                raise EditError("invalid", "Invalid task entry filter")
            result["entry_id"] = int(entry)
        return result

    def mark_read(self, actor, project_id, values):
        if (
            not isinstance(values, dict)
            or set(values) != {"task_ids"}
            or not isinstance(values["task_ids"], list)
            or not 1 <= len(values["task_ids"]) <= 500
            or any(not positive_id(identity) for identity in values["task_ids"])
        ):
            raise EditError("invalid", "Supply 1 to 500 positive task_ids")
        with self.work(write=True) as work:
            self.authorize(work.tasks, actor, project_id)
            work.tasks.mark_read(project_id, actor, values["task_ids"])
            work.commit()
        return {"success": True}

    @staticmethod
    def attachment_id(identity):
        if not positive_id(identity):
            raise EditError("invalid", "Positive attachment ID required")

    @staticmethod
    def attachment_operation(operation):
        if not isinstance(operation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", operation):
            raise EditError("invalid", "operation_id of 16–128 URL-safe characters required")

    @staticmethod
    def attachment_name(filename):
        name = text(filename, "filename", 180, required=True)
        if name in {".", ".."} or any(character in '/\\:' or unicodedata.category(character) in {"Cc", "Cf"}
                                      for character in filename) or name.endswith("."):
            raise EditError("invalid", "Filename cannot contain paths or control characters")
        return name

    @staticmethod
    def attachment_public(row, actor, policy):
        return row | {"is_image": row.get('media_type') is not None,
                      "can_delete": bool(policy["admin"] or row["user_id"] == actor.user_id and actor.user_id is not None)}

    def list_attachments(self, actor, project_id, task_id):
        with self.work() as work:
            policy = self.authorize(work.tasks, actor, project_id)
            self.task(work.tasks, project_id, task_id)
            return dict(success=True, attachments=[self.attachment_public(row, actor, policy)
                        for row in work.tasks.attachments(task_id)],
                        graphic_links=work.tasks.graphic_links(project_id, task_id, actor.user_id))

    def attachment_bytes(self, actor, project_id, task_id, identity):
        self.attachment_id(identity)
        with self.work() as work:
            self.authorize(work.tasks, actor, project_id)
            self.task(work.tasks, project_id, task_id)
            row = work.tasks.attachment(task_id, identity, content=True)
            if row is None:
                raise EditError("not_found", "Attachment not found in task")
            return row

    def read_attachment(self, actor, project_id, task_id, identity):
        row = self.attachment_bytes(actor, project_id, task_id, identity)
        return row['content'], row['filename']

    def read_attachment_archive(self, actor, project_id, task_id):
        """Root-post files from one read snapshot, with current delivery authority."""
        archive = None
        try:
            with self.work() as work:
                self.authorize(work.tasks, actor, project_id)
                self.task(work.tasks, project_id, task_id)
                files, graphics = self.archive_files(work.tasks, actor, project_id, task_id)
                def open_content(identity):
                    if isinstance(identity, tuple):
                        return work.tasks.graphic_attachment_stream(project_id, task_id, *identity)
                    return work.tasks.root_attachment_stream(task_id, identity)
                archive = self.archives.build(files, open_content,
                    max_files=MAX_TASK_ATTACHMENTS + (MAX_TASK_GRAPHIC_ARCHIVE_FILES if graphics else 0),
                    max_file_bytes=max(MAX_ATTACHMENT_SIZE,MAX_GRAPHIC_FILE_BYTES) if graphics else MAX_ATTACHMENT_SIZE,
                    max_bytes=MAX_TASK_ATTACHMENT_BYTES + (MAX_TASK_GRAPHIC_ARCHIVE_BYTES if graphics else 0))
            # ZIP creation holds only a WAL read snapshot, never the writer fence.
            # Revoked access or changed root files cannot escape as a late download.
            with self.work() as work:
                self.authorize(work.tasks, actor, project_id)
                self.task(work.tasks, project_id, task_id)
                current_files, current_graphics = self.archive_files(work.tasks, actor, project_id, task_id)
                if files != current_files or graphics != current_graphics:
                    raise EditError('conflict', 'Task attachments changed; retry download')
            return archive, f'task_{task_id}_attachments.zip'
        except BaseException:
            if archive is not None:
                archive.close()
            raise

    @staticmethod
    def archive_files(repo, actor, project_id, task_id):
        """Bound each source independently; reference IDs cannot collide with uploads."""
        files = repo.root_attachments(task_id, limit=MAX_TASK_ATTACHMENTS + 1)
        if (len(files)>MAX_TASK_ATTACHMENTS or sum(item['size'] for item in files)>MAX_TASK_ATTACHMENT_BYTES
                or any(not 0<item['size']<=MAX_ATTACHMENT_SIZE for item in files)):
            raise EditError('too_large','Task attachment archive exceeds limit')
        graphics = repo.graphic_links(project_id, task_id, actor.user_id, limit=MAX_TASK_GRAPHIC_ARCHIVE_FILES+1)
        if (len(graphics)>MAX_TASK_GRAPHIC_ARCHIVE_FILES
                or sum(item['media']['size'] for item in graphics)>MAX_TASK_GRAPHIC_ARCHIVE_BYTES):
            raise EditError('too_large','Task graphics archive exceeds limit')
        for graphic in graphics:
            media = graphic['media']
            files.append(dict(id=(graphic['graphic_id'],media['version_id']),filename=media['filename'],
                              size=media['size'],sha256=media['sha256']))
        return files, graphics

    def read_attachment_image(self, actor, project_id, task_id, identity, *, thumbnail=False):
        # Authorize and copy only this bounded file first. Decode outside the
        # database context: image work cannot hold an installation write fence.
        row = self.attachment_bytes(actor, project_id, task_id, identity)
        data, filename = row['content'], row['filename']
        # V44 upload/import metadata is published only after full validation.
        # Valid originals need no repeated animation decode on every preview.
        # Historical NULL metadata still follows the shared decoder policy.
        mime = row['media_type']
        if mime is None and self.media is not None:
            mime = self.media.prepare(data, filename)
        if mime is None:
            raise EditError('not_found', 'This attachment has no supported image representation')
        if thumbnail:
            if self.media is None:
                raise EditError('unavailable', 'Image processing unavailable')
            data, mime = self.media.thumbnail(data)
        # Decoding historical files and thumbnail generation happen outside a
        # DB transaction. Recheck delivery authority after that costly work.
        with self.work() as work:
            self.authorize(work.tasks, actor, project_id)
            self.task(work.tasks, project_id, task_id)
            current = work.tasks.attachment(task_id, identity)
            if current is None:
                raise EditError('not_found', 'Attachment not found in task')
            if any(current[key] != row[key] for key in ('sha256', 'size', 'filename', 'media_type')):
                raise EditError('conflict', 'Attachment changed; retry image request')
        return data, mime, filename

    def prepare_attachment(self, stream, filename):
        name = self.attachment_name(filename)
        chunks, size = [], 0
        while True:
            chunk = stream.read(min(65536, MAX_ATTACHMENT_SIZE + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ATTACHMENT_SIZE:
                raise EditError("too_large", "Task file exceeds 8 MiB")
            chunks.append(chunk)
        if not size:
            raise EditError("invalid", "Task file must not be empty")
        data = b"".join(chunks)
        digest = sha256(data).hexdigest()
        mime = self.media.prepare(data, name) if self.media is not None else None
        return dict(filename=name, content=data, sha256=digest, size=size, media_type=mime)

    @staticmethod
    def attachment_intent(prepared):
        return [{key: item[key] for key in ('filename', 'sha256', 'size', 'media_type')} for item in prepared]

    @staticmethod
    def uploads_authorized(repo, actor, policy, project_id):
        if actor.user_id is None:
            raise EditError('sign_in_required', 'Sign in required to upload task files')
        if not policy['admin'] and not repo.uploads_allowed(project_id):
            raise EditError('forbidden', 'Uploads disabled for this project')

    @staticmethod
    def attachment_quota(repo, task_id, prepared):
        if not prepared:
            return
        from .attachment_limits import require_capacity
        project_id = repo.conn.execute('SELECT project_id FROM translator_tasks WHERE id=?', (task_id,)).fetchone()[0]
        require_capacity(repo.conn, project_id, len(prepared), sum(item['size'] for item in prepared))
        count, stored = repo.attachment_usage(task_id)
        if count + len(prepared) > MAX_TASK_ATTACHMENTS or stored + sum(item['size'] for item in prepared) > MAX_TASK_ATTACHMENT_BYTES:
            raise EditError('too_large', 'Task attachment quota: 20 files and 32 MiB')

    def upload_attachment(self, actor, project_id, task_id, operation, stream, filename, *, comment_id=None):
        self.attachment_operation(operation)
        if comment_id is not None and not positive_id(comment_id):
            raise EditError('invalid', 'Positive comment_id or null required')
        # Check current access before allocating bounded request bytes. Recheck at commit.
        with self.work() as work:
            policy = self.authorize(work.tasks, actor, project_id)
            if not work.tasks.receipt(actor.key, operation):
                self.task(work.tasks, project_id, task_id)
                if comment_id is not None and not work.tasks.has_comment(task_id, comment_id):
                    raise EditError('not_found', 'Reply not found in task')
                if comment_id is not None and not policy['admin'] and work.tasks.comment_author(task_id, comment_id) != actor.user_id:
                    raise EditError('forbidden', 'Only the reply author or administrator may attach files to this reply')
            self.uploads_authorized(work.tasks, actor, policy, project_id)
        prepared = self.prepare_attachment(stream, filename)
        # Preserve the existing root upload fingerprint. A reply owner is an
        # additional immutable field; no old operation changes meaning.
        intent = [project_id, task_id, 'upload_attachment', prepared['filename'], prepared['sha256']]
        if comment_id is not None:
            intent.append(comment_id)
        fingerprint = sha256(json.dumps(intent).encode()).hexdigest()
        with self.work(write=True) as work:
            repo = work.tasks
            policy = self.authorize(repo, actor, project_id)
            self.uploads_authorized(repo, actor, policy, project_id)
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError("operation_conflict", "operation_id already used for another task operation")
                return receipt["result"]
            task = self.task(repo, project_id, task_id)
            if comment_id is not None and not repo.has_comment(task_id, comment_id):
                raise EditError('not_found', 'Reply not found in task')
            if comment_id is not None and not policy['admin'] and repo.comment_author(task_id, comment_id) != actor.user_id:
                raise EditError('forbidden', 'Only the reply author or administrator may attach files to this reply')
            self.attachment_quota(repo, task_id, [prepared])
            identity = repo.add_attachment(task_id, actor.user_id, prepared['filename'], prepared['content'],
                                           prepared['sha256'], comment_id=comment_id, media_type=prepared['media_type'])
            result = dict(success=True, task_id=task_id, attachment_id=identity, operation_id=operation)
            repo.record_activity(task_id, actor.user_id, "updated", task["revision"],
                                 {"attachment": {"after": dict(id=identity, filename=prepared['filename'], size=prepared['size'], comment_id=comment_id)}})
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
        self.emit(project_id, "task_updated", {"task_id": task_id})
        return result

    def delete_attachment(self, actor, project_id, task_id, identity, values):
        self.attachment_id(identity)
        if not isinstance(values, dict) or set(values) != {"operation_id"}:
            raise EditError("invalid", "operation_id required")
        operation = values["operation_id"]
        self.attachment_operation(operation)
        fingerprint = sha256(json.dumps([project_id, task_id, "delete_attachment", identity]).encode()).hexdigest()
        with self.work(write=True) as work:
            repo = work.tasks
            policy = self.authorize(repo, actor, project_id)
            if actor.user_id is None:
                raise EditError("sign_in_required", "Sign in required to delete task files")
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError("operation_conflict", "operation_id already used for another task operation")
                return receipt["result"]
            task = self.task(repo, project_id, task_id)
            row = repo.attachment(task_id, identity)
            if row is None:
                raise EditError("not_found", "Attachment not found in task")
            if not policy["admin"] and row["user_id"] != actor.user_id:
                raise EditError("forbidden", "Only the uploader or administrator can delete this file")
            repo.remove_attachment(task_id, identity)
            result = dict(success=True, task_id=task_id, attachment_id=identity, operation_id=operation)
            repo.record_activity(task_id, actor.user_id, "updated", task["revision"],
                                 {"attachment": {"before": dict(id=identity, filename=row["filename"], size=row["size"])}})
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
        self.emit(project_id, "task_updated", {"task_id": task_id})
        return result

    @staticmethod
    def reaction_post(repo, project_id, task_id, comment_id):
        Tasks.task(repo, project_id, task_id)
        if comment_id is not None and (not positive_id(comment_id) or not repo.has_comment(task_id, comment_id)):
            raise EditError('not_found', 'Reply not found in task')

    def reaction_users(self, actor, project_id, task_id, comment_id, values):
        if not isinstance(values, dict) or set(values) - {'reaction', 'limit', 'offset'} or values.get('reaction') not in REACTIONS:
            raise EditError('invalid', 'Supported reaction required')
        options = dict(limit=50, offset=0)
        for key, minimum, maximum in (('limit', 1, 50), ('offset', 0, 1000000)):
            raw = values.get(key, str(options[key]))
            if not isinstance(raw, str) or not re.fullmatch('[0-9]{1,7}', raw) or not minimum <= int(raw) <= maximum:
                raise EditError('invalid', 'Reaction pagination outside limits')
            options[key] = int(raw)
        with self.work() as work:
            self.authorize(work.tasks, actor, project_id)
            self.reaction_post(work.tasks, project_id, task_id, comment_id)
            return dict(success=True, **work.tasks.reaction_users(task_id, comment_id, values['reaction'], **options))

    def reaction_command(self, actor, project_id, task_id, comment_id, values):
        if not isinstance(values, dict) or set(values) != {'reaction', 'operation_id'}:
            raise EditError('invalid', 'reaction and operation_id required')
        operation, reaction = values['operation_id'], values['reaction']
        self.attachment_operation(operation)
        if reaction is not None and (not isinstance(reaction, str) or reaction not in REACTIONS):
            raise EditError('invalid', 'Supported reaction or null required')
        fingerprint = sha256(json.dumps([project_id, task_id, comment_id, 'reaction', reaction], sort_keys=True).encode()).hexdigest()
        with self.work(write=True) as work:
            repo = work.tasks
            self.authorize(repo, actor, project_id)
            if actor.user_id is None:
                raise EditError('sign_in_required', 'Sign in required to react')
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'operation_id already used for another task operation')
                return receipt['result']
            self.reaction_post(repo, project_id, task_id, comment_id)
            repo.react(task_id, comment_id, actor.user_id, reaction)
            result = dict(success=True, task_id=task_id, comment_id=comment_id, operation_id=operation,
                          reactions=repo.reactions(task_id, comment_id, actor.user_id))
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
        self.emit(project_id, 'task_updated', {'task_id': task_id})
        return result

    def emit(self, project_id, event, values):
        try:
            self.publish(project_id, event, values)
        except Exception:
            logging.getLogger(__name__).warning("Task saved; realtime notification failed", exc_info=True)

    def read(self, actor, project_id, task_id=None, *, comments=False, activity=False, query=None):
        if (comments or activity) and task_id is None:
            raise EditError("invalid", "Task ID required for replies")
        options = (
            self.query({} if query is None else query) if task_id is None else None
        )
        if comments:
            options = page_query({} if query is None else query)
        if activity:
            options = activity_query({} if query is None else query)
        with self.work() as work:
            repo = work.tasks
            policy = self.authorize(repo, actor, project_id)
            if task_id is None:
                page = repo.page(project_id, actor, **options)
                page["tasks"] = [
                    self.public(row, actor, policy) for row in page["tasks"]
                ]
                return {"success": True, **page}
            row = self.task(repo, project_id, task_id)
            if activity:
                return {"success": True, **repo.activity(task_id, **options)}
            if comments:
                if options["around"] is not None and not repo.has_comment(
                    task_id, options["around"]
                ):
                    raise EditError("not_found", "Reply not found in task")
                page = repo.comments(task_id, **options)
                attachments = repo.attachments(task_id)
                for comment in page['comments']:
                    comment['attachments'] = [self.attachment_public(item, actor, policy) for item in attachments
                                              if item['comment_id'] == comment['id']]
                    comment['reactions'] = repo.reactions(task_id, comment['id'], actor.user_id)
                return {"success": True, **page}
            return {"success": True, "task": self.public(row, actor, policy) | {
                'poll': self.public_poll(repo, row, actor, policy),
                'graphic_links': repo.graphic_links(project_id, task_id, actor.user_id),
                'attachments': [self.attachment_public(item, actor, policy) for item in repo.attachments(task_id)
                                if item['comment_id'] is None],
                'reactions': repo.reactions(task_id, None, actor.user_id)}}

    def mutate(self, actor, project_id, action, values, task_id=None, *, files=()):
        command = self.prepare_mutation(actor, project_id, action, values, task_id, files=files)
        with self.work(write=True) as work:
            result, recipients, changed = self.execute_in_work(work, actor, project_id, action, task_id, command)
            work.commit()
        if changed:
            self.publish_mutation(project_id, action, result, recipients)
        return result

    def mutate_in_work(self, work, actor, project_id, action, values, task_id=None):
        """Canonical command in the caller's writer; events happen after its commit."""
        command = self.prepare_mutation(actor, project_id, action, values, task_id)
        result, recipients, changed = self.execute_in_work(work, actor, project_id, action, task_id, command)
        if changed:
            work.after_commit(lambda: self.publish_mutation(project_id, action, result, recipients))
        return result

    def prepare_mutation(self, actor, project_id, action, values, task_id=None, *, files=()):
        if files and action not in {'create', 'reply', 'update'}:
            raise EditError('invalid', 'Files belong to task creation, editing or a new reply')
        if len(files) > MAX_TASK_ATTACHMENTS:
            raise EditError('too_large', 'Supply up to 20 task files')
        if action == 'create' and isinstance(values, dict) and (
            type(values.get('command_version')) is not int or values['command_version'] != 2
        ):
            raise EditError('unsupported_command',
                            'Task create command requires version 2. Keep the title and body, '
                            'inspect the task list, then explicitly create a new command.')
        fields = {
            "create": CREATE_FIELDS,
            "reply": {"text"},
            "update": EDIT_FIELDS | {"expected_revision"},
            "delete": {"expected_revision"},
        }
        if (
            action not in fields
            or not isinstance(values, dict)
            or set(values) - fields[action] - {"operation_id"}
        ):
            raise EditError("invalid", "Unsupported task fields")
        operation = values.get("operation_id")
        if not isinstance(operation, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", operation
        ):
            raise EditError(
                "invalid", "operation_id of 16–128 URL-safe characters required"
            )
        data = {key: value for key, value in values.items() if key != "operation_id"}
        if action == "create":
            workspace = workspace_values(data)
            poll = {}
            if 'kind' in data:
                if not isinstance(data['kind'], str) or data['kind'] not in {'task', 'poll'}:
                    raise EditError('invalid', 'kind must be task or poll')
                poll['kind'] = data['kind']
            if data.get('kind') == 'poll':
                options = data.get('poll_options')
                if not isinstance(options, list) or not 2 <= len(options) <= 10:
                    raise EditError('invalid', 'A poll requires 2 to 10 options')
                normalized = [text(option, 'poll option', 200, required=True) for option in options]
                keys = [unicodedata.normalize('NFKC', option).casefold() for option in normalized]
                if len(set(keys)) != len(keys):
                    raise EditError('invalid', 'Poll options must be unique')
                poll['poll_options'] = normalized
            elif 'poll_options' in data:
                raise EditError('invalid', 'poll_options require kind=poll')
            data = {
                "command_version": 2,
                "title": text(data.get("title"), "title", 300, required=True),
                "body": text(data.get("body", ""), "body", 100000),
                "category": data.get("category", "other"),
                "assigned_to": data.get("assigned_to"),
                "assign_everyone": data.get("assign_everyone", False),
                "entry_id": data.get("entry_id"),
                "document_id": data.get("document_id"),
                **workspace,
                **poll,
            }
            if type(data["assign_everyone"]) is not bool or (
                data["assigned_to"] is not None and not positive_id(data["assigned_to"])
            ):
                raise EditError(
                    "invalid", "Valid assignee and boolean assign_everyone required"
                )
            if data["assign_everyone"] and data["assigned_to"] is not None:
                raise EditError("invalid", "Choose one assignee or everyone")
            document_id = data['document_id']
            if document_id is not None and (not unicode_text(document_id) or not 1 <= len(document_id) <= 128):
                raise EditError('invalid', 'document_id must be a document ID or null')
            if data['entry_id'] is not None and (not positive_id(data['entry_id']) or document_id is None):
                raise EditError('invalid', 'Positive entry_id requires document_id')
        elif action == "reply":
            data = {"text": text(data.get("text", ''), "text", 10000, required=not files)}
        else:
            if (
                type(data.get("expected_revision")) is not int
                or data["expected_revision"] < 0
            ):
                raise EditError(
                    "invalid", "expected_revision required; reload the task"
                )
            if action == "update":
                if not EDIT_FIELDS & data.keys():
                    raise EditError("invalid", "Task metadata required")
                data.update(workspace_values(data))
                for key, maximum in (("title", 300), ("body", 100000)):
                    if key in data:
                        data[key] = text(data[key], key, maximum, required=key == "title")
                if "assign_everyone" in data and type(data["assign_everyone"]) is not bool:
                    raise EditError("invalid", "assign_everyone must be boolean")
                if "assigned_to" in data and data["assigned_to"] is not None and not positive_id(data["assigned_to"]):
                    raise EditError("invalid", "Valid assignee required")
        for name, choices in (("status", STATUSES), ("category", CATEGORIES)):
            if name in data and (
                not isinstance(data[name], str) or data[name] not in choices
            ):
                raise EditError("invalid", f"Invalid {name}")
        prepared = []
        if files:
            with self.work() as work:
                policy = self.authorize(work.tasks, actor, project_id)
                self.uploads_authorized(work.tasks, actor, policy, project_id)
                if action in {'reply', 'update'} and not work.tasks.receipt(actor.key, operation):
                    self.task(work.tasks, project_id, task_id)
            for stream, filename in files:
                prepared.append(self.prepare_attachment(stream, filename))
                if sum(item['size'] for item in prepared) > MAX_TASK_ATTACHMENT_BYTES:
                    raise EditError('too_large', 'Task attachment quota: 20 files and 32 MiB')
        intent = [project_id, task_id, action, data]
        if prepared:
            intent.append(self.attachment_intent(prepared))
        fingerprint = sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
        return operation, data, prepared, fingerprint

    def execute_in_work(self, work, actor, project_id, action, task_id, command):
        operation, data, prepared, fingerprint = command
        repo = work.tasks
        policy = self.authorize(repo, actor, project_id)
        if (action == 'create' and data.get('document_id') is not None
                and policy.get('modules', {}).get('dialogues') is False):
            raise EditError('forbidden', 'Dialogue access is required to link a task to a dialogue')
        if action in {"create", "reply", "delete"} and actor.user_id is None:
            raise EditError("sign_in_required", "Sign in required")
        if action == "update" and actor.user_id is None and set(data) - {"status", "category", "expected_revision"}:
            raise EditError("sign_in_required", "Sign in required to edit task metadata")
        if prepared:
            self.uploads_authorized(repo, actor, policy, project_id)
        # Current project authority is checked even for a deleted-task replay.
        receipt = repo.receipt(actor.key, operation)
        if receipt:
            if receipt["fingerprint"] != fingerprint:
                raise EditError(
                    "operation_conflict",
                    "operation_id already used for another task operation",
                )
            return receipt["result"], (), False
        row = self.task(repo, project_id, task_id) if action != "create" else None
        if action == "delete" and not (
            policy["admin"] or row["created_by"] == actor.user_id
        ):
            raise EditError(
                "forbidden",
                "Only the creator or administrator can delete this task",
            )
        if (
            action in {"update", "delete"}
            and data["expected_revision"] != row["revision"]
        ):
            raise EditError("conflict", "Task changed; reload it before saving")
        comment_id = None
        notified = set()
        if action == "create":
            if data["assigned_to"] is not None and not repo.can_assign(
                project_id, data["assigned_to"]
            ):
                raise EditError("forbidden", "Assignee not in project")
            entry_id = data["entry_id"]
            if data['document_id'] is not None and not repo.document(project_id, data['document_id']):
                raise EditError('not_found', 'Document not found in project')
            if entry_id is not None:
                entry = repo.entry(entry_id)
                if not entry or entry["project_id"] != project_id:
                    raise EditError("not_found", "Entry not found in project")
                if data['document_id'] != entry['document_id']:
                    raise EditError(
                        "invalid", "Task context does not match the entry"
                    )
            task_id = repo.create(project_id, actor.user_id, data)
            repo.record_activity(task_id, actor.user_id, "created", 0, {"title": {"after": data["title"]}})
            if (
                data["assigned_to"] is not None
                and data["assigned_to"] != actor.user_id
            ):
                repo.notify(
                    data["assigned_to"],
                    repo.get(project_id, task_id),
                    actor.user_id,
                )
                notified.add(data['assigned_to'])
        elif action == "reply":
            comment_id = repo.reply(task_id, actor.user_id, data["text"])
            repo.record_activity(task_id, actor.user_id, "replied", row["revision"], {"comment_id": {"after": comment_id}})
        elif action == "update":
            changes = {key: value for key, value in data.items() if key != "expected_revision"}
            assigned_to = changes.get("assigned_to", row["assigned_to"])
            everyone = changes.get("assign_everyone", bool(row["assign_everyone"]))
            if assigned_to is not None and everyone:
                raise EditError("invalid", "Choose one assignee or everyone")
            if "assigned_to" in changes and assigned_to is not None and not repo.can_assign(project_id, assigned_to):
                raise EditError("forbidden", "Assignee not in project")
            status = changes.get("status", row["status"])
            if status == "resolved":
                if "progress" in changes and changes["progress"] != 100:
                    raise EditError("invalid", "Resolved tasks have progress 100")
                changes["progress"] = 100
            repo.update(task_id, changes)
            repo.record_activity(task_id, actor.user_id, "updated", row["revision"] + 1,
                                 repo.activity_changes(row, changes))
            if assigned_to is not None and assigned_to != row["assigned_to"] and assigned_to != actor.user_id:
                repo.notify(assigned_to, repo.get(project_id, task_id), actor.user_id)
                notified.add(assigned_to)
        else:
            repo.delete(task_id)
        attachment_ids = []
        if prepared:
            self.attachment_quota(repo, task_id, prepared)
            for item in prepared:
                attachment_ids.append(repo.add_attachment(task_id, actor.user_id, item['filename'], item['content'],
                    item['sha256'], comment_id=comment_id, media_type=item['media_type']))
                if action == 'update':
                    repo.record_activity(task_id, actor.user_id, 'updated', row['revision'] + 1,
                        {'attachment': {'after': dict(id=attachment_ids[-1], filename=item['filename'],
                                                    size=item['size'], comment_id=None)}})
        mention_text = data.get('text') if action == 'reply' else data.get('body') if action in {'create', 'update'} else None
        if actor.user_id is not None and mention_text is not None:
            recipients = repo.recipients(project_id)
            mentioned = mentioned_account_ids(mention_text, recipients)
            if action == 'update':
                mentioned -= mentioned_account_ids(row['body'] or '', recipients)
            mentioned -= notified | {actor.user_id}
            if mentioned:
                target = repo.get(project_id, task_id)
                for recipient in sorted(mentioned):
                    repo.notify_mention(recipient, target, actor.user_id, mention_text)
                    notified.add(recipient)
        result = {"success": True, "task_id": task_id, "operation_id": operation}
        if prepared:
            result['attachment_ids'] = attachment_ids
        if comment_id is not None:
            result["comment_id"] = comment_id
        if action != "delete":
            result["revision"] = repo.get(project_id, task_id)["revision"]
        repo.record(actor.key, operation, fingerprint, result)
        return result, tuple(sorted(notified)), True

    def publish_mutation(self, project_id, action, result, notified):
        task_id = result['task_id']
        from .notification_events import notification_changed
        for recipient in sorted(notified):
            notification_changed(self.notifications_changed, recipient)
        self.emit(
                project_id,
                {
                    "create": "task_created",
                    "reply": "task_comment_added",
                    "update": "task_updated",
                    "delete": "task_deleted",
                }[action],
                {"task_id": task_id},
        )
