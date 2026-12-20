"""Durable attachment commands with recoverable file publication and deletion."""

from hashlib import sha256
import json
import re
import time
from uuid import uuid4
from .edits import EditError
from .file_catalog import FileCatalog
from .attachment_limits import require_capacity


class Attachments:
    def __init__(self, work, images, emit, report, clock=time.time):
        self.work, self.images, self.emit, self.report, self.clock = (
            work,
            images,
            emit,
            report,
            clock,
        )

    @staticmethod
    def identity(value):
        if type(value) is not int or not 0 < value < 1 << 53:
            raise EditError("invalid", "Positive safe ID required")

    @staticmethod
    def operation(value):
        if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", value
        ):
            raise EditError(
                "invalid", "operation_id of 16–128 URL-safe characters required"
            )

    def authorize_project(self, work, actor, project_id, *, upload=False, delete=False):
        policy = FileCatalog.authorize(work.attachments, actor, project_id)
        if delete and not policy["admin"]:
            raise EditError("role_forbidden", "Administrator required")
        if upload:
            if actor.user_id is None:
                raise EditError("sign_in_required", "Sign in required to upload images")
            if not policy["admin"] and not work.projects.get(project_id).metadata.get(
                "allow_user_uploads", True
            ):
                raise EditError("forbidden", "Image uploads disabled for this project")

    @staticmethod
    def entry(work, project_id, entry_id):
        entry = work.attachments.entry(entry_id)
        if not entry or entry["project_id"] != project_id:
            raise EditError("not_found", "Entry not found in project")
        return entry

    def authorize(self, work, actor, project_id, entry_id):
        self.identity(entry_id)
        self.authorize_project(work, actor, project_id)
        return self.entry(work, project_id, entry_id)

    def attachment(self, work, entry, identity):
        self.identity(identity)
        row = work.attachments.get(identity)
        if (
            not row
            or row["entry_id"] != entry["id"]
            or row["document_id"] != entry["document_id"]
            or row["project_id"] != entry["project_id"]
        ):
            raise EditError("not_found", "Attachment not found in entry")
        return row

    def list(self, actor, project_id, entry_id):
        with self.work() as work:
            entry = self.authorize(work, actor, project_id, entry_id)
            return dict(success=True, attachments=work.attachments.list(entry))

    def read(self, actor, project_id, entry_id, identity, *, thumbnail=False):
        with self.work() as work:
            entry = self.authorize(work, actor, project_id, entry_id)
            row = self.attachment(work, entry, identity)
        image = self.images.read(row)
        if thumbnail:
            image = self.images.thumbnails(image[0], 'attachment')
        with self.work() as work:
            entry = self.authorize(work, actor, project_id, entry_id)
            if self.attachment(work, entry, identity) != row:
                raise EditError("conflict", "Attachment changed; reload")
        return image

    def thumbnail(self, actor, project_id, entry_id, identity):
        return self.read(actor, project_id, entry_id, identity, thumbnail=True)

    @staticmethod
    def receipt(row, fingerprint):
        if row:
            if row["fingerprint"] != fingerprint:
                raise EditError(
                    "operation_conflict",
                    "Operation already used for another attachment command",
                )
            if row["state"] == "expired":
                raise EditError(
                    "conflict", "Unfinished upload expired; start a new operation"
                )
            if row["state"] == "complete":
                return json.loads(row["result"])

    def upload(self, actor, project_id, entry_id, operation, stream, filename):
        self.operation(operation)
        self.identity(entry_id)
        with self.work() as work:
            self.authorize_project(work, actor, project_id, upload=True)
        data, extension = self.images.prepare(stream, filename)
        fingerprint = sha256(
            json.dumps(
                ["upload", project_id, entry_id, sha256(data).hexdigest()]
            ).encode()
        ).hexdigest()
        with self.work(write=True) as work:
            self.authorize_project(work, actor, project_id, upload=True)
            repo = work.attachments
            row = repo.operation(actor.key, operation)
            result = self.receipt(row, fingerprint)
            if result:
                return result
            entry = self.entry(work, project_id, entry_id)
            if not row:
                require_capacity(work.connection, project_id, 1, len(data), entry_id=entry_id)
                repo.reserve(
                    actor.key,
                    operation,
                    fingerprint,
                    project_id,
                    entry,
                    uuid4().hex + extension,
                    "upload",
                    self.clock(),
                    size=len(data),
                )
                work.commit()
        # The reservation is durable before any image write. Bounded publication
        # runs under the DB writer lock, so expiry/retry cannot remove active files.
        with self.work(write=True) as work:
            self.authorize_project(work, actor, project_id, upload=True)
            repo = work.attachments
            row = repo.operation(actor.key, operation)
            result = self.receipt(row, fingerprint)
            if result:
                return result
            entry = self.entry(work, project_id, entry_id)
            if (
                row["target_document_id"] != entry["document_id"]
                or row["storage_folder"] != entry["folder"]
                or row["file_key"] != entry["file_key"]
            ):
                raise EditError(
                    "conflict", "Entry location changed; start a new operation"
                )
            require_capacity(work.connection, project_id, 1, len(data), entry_id=entry_id,
                             exclude_operation=(actor.key, operation))
            self.images.publish(row, data)
            identity = repo.add(entry, row["filename"], actor.user_id, size=len(data))
            result = dict(success=True, attachment_id=identity, operation_id=operation)
            repo.finish(actor.key, operation, result)
            work.commit()
        self.drain()
        return result

    def delete(self, actor, project_id, entry_id, identity, body):
        if not isinstance(body, dict) or set(body) != {"operation_id"}:
            raise EditError("invalid", "operation_id required")
        operation = body["operation_id"]
        self.operation(operation)
        self.identity(entry_id)
        self.identity(identity)
        fingerprint = sha256(
            json.dumps(["delete", project_id, entry_id, identity]).encode()
        ).hexdigest()
        with self.work(write=True) as work:
            self.authorize_project(work, actor, project_id, delete=True)
            repo = work.attachments
            result = self.receipt(repo.operation(actor.key, operation), fingerprint)
            if result:
                return result
            entry = self.entry(work, project_id, entry_id)
            row = self.attachment(work, entry, identity)
            repo.reserve(
                actor.key,
                operation,
                fingerprint,
                project_id,
                entry,
                row["filename"],
                "delete",
                self.clock(),
                size=row['size'],
            )
            repo.delete(
                identity
            )  # Trigger schedules physical cleanup in this transaction.
            result = dict(success=True, attachment_id=identity, operation_id=operation)
            repo.finish(actor.key, operation, result)
            work.commit()
        self.drain()
        return result

    def drain(self):
        try:
            self.tick()
        except Exception:
            # A committed command remains successful; durable effects retry later.
            self.report("attachment_effects_unavailable")

    def tick(self):
        now = self.clock()
        with self.work(write=True) as work:
            for row in work.attachments.pending(now - 86400):
                work.attachments.expire(row)
            cleanup = work.attachments.cleanup(now)
            events = work.attachments.events(now)
            work.commit()
        for row in cleanup:
            with self.work(write=True) as work:
                failed = False
                try:
                    if work.attachments.referenced(row):
                        raise OSError("Referenced image cannot be removed")
                    self.images.remove(row)
                except OSError, ValueError:
                    failed = True
                    self.report("attachment_cleanup_failed")
                work.attachments.cleaned(row, now, failed)
                work.commit()
        for row in events:
            failed = False
            try:
                self.emit(
                    row["project_id"],
                    dict(entry_id=row["entry_id"], document_id=row["target_document_id"]),
                )
            except Exception:
                failed = True
                self.report("attachment_event_failed")
            with self.work(write=True) as work:
                work.attachments.delivered(row, now, failed)
                work.commit()
