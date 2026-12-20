"""Existing-job control: current credentials, CAS and atomic durable receipts."""

from hashlib import sha256
import json
import re
import time
from .accounts import AccountError
from .projects import ProjectError
from .jobs import change_job
from .translation_events import ignore_translation_change, notify_translation


class JobControls:
    def __init__(self, work, identity, clock=time.time, *, changed=ignore_translation_change):
        self.work, self.identity, self.clock = work, identity, clock
        self.changed = changed

    def authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials, uid, stamp, token)
        if user["role"] != "admin":
            raise AccountError("forbidden", "Administrator required")

    def read(self, uid, stamp, token, project_id, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            key = query.get("file_key")
            if (
                set(query) != {"file_key"}
                or not isinstance(key, str)
                or not 1 <= len(key) <= 1024
                or any(c in key for c in ("\\", ":", "\0"))
                or any(p in {"", ".", ".."} for p in key.split("/"))
            ):
                raise ProjectError("invalid", "One relative file_key required")
            try:
                key.encode("utf-8")
            except UnicodeError as error:
                raise ProjectError("invalid", "File key must be Unicode") from error
            if work.jobs.project(project_id) is None:
                raise ProjectError("not_found", "Project not found")
            rows = work.jobs.summaries(project_id=project_id, key=key)
            return dict(
                success=True,
                project_id=project_id,
                file_key=key,
                job=rows[0] if rows else None,
            )

    def control(self, uid, stamp, token, identity, action, command):
        with self.work(write=True) as work:
            self.authorize(work, uid, stamp, token)
            if not isinstance(command, dict) or set(command) != {
                "revision",
                "operation_id",
                "confirm_retry",
            }:
                raise ProjectError(
                    "invalid", "Expected revision, operation_id and confirm_retry"
                )
            revision, operation = command["revision"], command["operation_id"]
            if (
                type(revision) is not int
                or not 0 <= revision < (1 << 53) - 1
                or type(command["confirm_retry"]) is not bool
                or not isinstance(operation, str)
                or not re.fullmatch("[A-Za-z0-9_-]{16,128}", operation)
                or action not in {"pause", "resume", "cancel"}
            ):
                raise ProjectError("invalid", "Invalid job command")
            row = work.jobs.get(identity)
            if not row or work.jobs.project(row["project_id"]) is None:
                raise ProjectError("not_found", "Job not found")
            if action == 'resume':
                from scriptneko.domain.module_access import require_module
                from .edits import EditError
                try:
                    for module in ('dialogues', 'translation'):
                        require_module(work.connection, uid, row['project_id'], module)
                except EditError as error:
                    raise ProjectError(error.code, str(error)) from None
            fingerprint = sha256(
                json.dumps(
                    dict(job_id=identity, action=action, **command), sort_keys=True
                ).encode()
            ).hexdigest()
            old = work.jobs.receipt(operation)
            if old:
                if (
                    old["actor_id"] != uid
                    or old["job_id"] != identity
                    or old["request_hash"] != fingerprint
                ):
                    raise ProjectError(
                        "conflict",
                        "Operation identity already used for another command",
                    )
                return old["result"] | {"replayed": True}
            if row["control_revision"] != revision:
                raise ProjectError(
                    "conflict",
                    "Job changed; review its current state before a new command",
                )
            change_job(
                work.jobs,
                row,
                action,
                self.clock(),
                confirm_retry=command["confirm_retry"],
            )
            result = dict(
                success=True,
                operation_id=operation,
                job_id=identity,
                previous_revision=revision,
                action=action,
                job=work.jobs.summaries(identity=identity)[0],
                replayed=False,
            )
            work.jobs.save(operation, uid, identity, fingerprint, result)
            work.commit()
        notify_translation(self.changed, row['project_id'], identity)
        return result
