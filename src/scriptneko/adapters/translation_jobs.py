"""Durable local queue. SQLite owns progress; the executor only supplies capacity.

No transaction spans a provider call. A committed dispatch without a committed
response is deliberately uncertain, never automatically billed again.
"""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import threading
import time
from uuid import uuid4

from scriptneko.adapters.persistence.jobs import JobRepository
from scriptneko.adapters.persistence.projects import DocumentsRepository
from scriptneko.adapters.translation_provider import execute_translation
from scriptneko.adapters.provider_request_records import request_from_record, request_to_record
from scriptneko.domain.translation import build_request, freeze_dialogue_rows
from scriptneko.services.edits import Actor, Edit
from scriptneko.services.jobs import JobError, change_job, classify, retry_delay
from scriptneko.services.translation_events import notify_projects, notify_translation
from scriptneko.sdk import Invocation, Cancellation
from scriptneko.sdk._scope import invocation_scope


def source_digest(path):
    digest = sha256()
    total = 0
    with path.open("rb") as stream:
        while raw := stream.read(min(64 * 1024, 64 * 1024 * 1024 + 1 - total)):
            total += len(raw)
            if total > 64 * 1024 * 1024:
                raise JobError("input", "Source exceeds the 64 MiB document limit")
            digest.update(raw)
    return digest.hexdigest()


class TranslationJobs:
    LEASE = 600

    def __init__(self, runtime, *, clock=time.time):
        self.runtime = runtime
        self.work = runtime.edit_work
        self.clock = clock
        self.changed = runtime.presence.translation_changed
        self.lock = threading.Lock()
        self.executor = None
        self.futures = []

    def get(self, identity):
        with self.work() as work:
            repo = JobRepository(work.connection)
            rows = repo.summaries(identity=identity)
            if not rows:
                raise JobError("not_found", "Job not found")
            return rows[0]

    def latest(self, project_id, key):
        with self.work() as work:
            repo = JobRepository(work.connection)
            rows = repo.summaries(project_id=project_id, key=key)
            return rows[0] if rows else None

    def list(self, *, project_ids=None):
        with self.work() as work:
            return JobRepository(work.connection).summaries(project_ids=project_ids)

    def authorize(self, work, actor_id, row, *, allow_disabled=False):
        work.edits.authorize(Actor(user_id=actor_id), row["project_id"], "ai",
                             module=None if allow_disabled else 'dialogues')

    def control(self, identity, actor_id, action, *, confirm_retry=False):
        with self.work(write=True) as work:
            repo = JobRepository(work.connection)
            row = repo.get(identity)
            if not row:
                raise JobError("not_found", "Job not found")
            self.authorize(work, actor_id, row, allow_disabled=action in {'pause', 'cancel'})
            change_job(repo, row, action, self.clock(), confirm_retry=confirm_retry)
            work.commit()
        notify_translation(self.changed, row['project_id'], identity)
        return self.get(identity)

    def provider_snapshot(self, provider, config):
        manager = self.runtime.plugins
        record = manager.records.get(provider)
        if not record or not manager.enabled(provider, config):
            raise JobError("input", "Select an enabled translation provider")
        schema = record["manifest"].get("settings", {})
        settings = manager.settings(provider, config)
        public = {
            k: v
            for k, v in settings.items()
            if schema[k]["type"] not in {"secret", "secret_list"}
        }
        digest = sha256()
        for path in sorted(record["path"].rglob("*.py")):
            digest.update(path.relative_to(record["path"]).as_posix().encode())
            digest.update(path.read_bytes())
        digest.update(json.dumps(record["manifest"], sort_keys=True).encode())
        return {
            "version": record["manifest"]["version"],
            "implementation_hash": digest.hexdigest(),
            "settings": public,
        }

    def create_file(self, project_id, key, config, template_name, actor_id, *, fresh=False):
        with self.work() as work:
            project = work.connection.execute(
                "SELECT id FROM projects WHERE id=? AND metadata IS NOT NULL",
                (project_id,),
            ).fetchone()
            if not project:
                raise JobError("not_found", "Project not found")
            self.authorize(work, actor_id, {"project_id": project["id"]})
        existing = self.latest(project_id, key)
        if existing and not fresh:
            # Recheck authorization even for an idempotent request.
            with self.work() as work:
                self.authorize(
                    work, actor_id, JobRepository(work.connection).get(existing["id"])
                )
            return existing
        if existing and existing["state"] not in {"completed", "cancelled"}:
            raise JobError(
                "state", "Cancel the previous job before starting a new snapshot"
            )
        prepared = self.prepare_file(project_id, key, config, template_name, existing)
        with self.work(write=True) as work:
            repo = JobRepository(work.connection)
            previous = repo.latest(project_id, key)
            self.authorize(work, actor_id, {"project_id": project["id"]})
            if previous and (not fresh or not existing or previous["id"] != existing["id"]
                             or previous["state"] not in {"completed", "cancelled"}):
                return repo.summaries(identity=previous['id'])[0]
            result = self.publish_file(work, prepared, actor_id, project["id"])
            work.commit()
        notify_translation(self.changed, project_id, result['id'])
        return result

    def prepare_file(self, project_id, key, config, template_name, existing=None):
        """Read/parse/build requests without any durable write or model dispatch."""
        from scriptneko.paths import within
        with self.runtime.project_work() as work:
            model = work.projects.get(project_id)
            if not model:
                raise JobError('not_found', 'Project not found')
            document_id = DocumentsRepository(work.connection).id_for(project_id, key)
            entries = {e['unit_id']: e for e in
                       self.runtime.editing.entries_in_work(work, project_id, document_id)} if document_id else {}
        folder = model.folder
        path = within(self.runtime.paths.projects, folder, key)
        if existing and (existing['project_id'] != project_id or existing['document_id'] != document_id):
            raise JobError('source_changed', 'Previous job belongs to another document')
        template = self.runtime.templates.get_template(template_name)
        if not template:
            raise JobError("input", "Recipe not found")
        raw_hash = source_digest(path)
        units = template.extract_texts(path)
        if source_digest(path) != raw_hash:
            raise JobError("source_changed", "Source changed while preparing the job")
        project = self.runtime.project_catalog.get(project_id)
        provider = project.get("engine", self.runtime.plugins.default_provider(config))
        snapshot = self.provider_snapshot(provider, config)
        snapshot.update(
            recipe=template.recipe,
            max_retries=min(5, max(0, int(config.get("MAX_RETRIES", 3)))),
            delay=min(300, max(0, float(config.get("BATCH_DELAY", 0) or 0))),
        )
        size = min(1000, max(1, int(config.get("BATCH_SIZE", 50))))
        batches = []
        completed = (self.runtime.queue_baselines.completed(model.id, key, raw_hash, template.recipe, entries)
                     if not existing else frozenset())
        done = [u for u in units if str(u[0]) in completed]
        todo = [u for u in units if str(u[0]) not in completed]
        context = self.runtime.project_configuration.context(project_id)
        for group, adopted in ((done, True), (todo, False)):
            for start in range(0, len(group), size):
                batch = group[start : start + size]
                bid = uuid4().hex
                request = build_request(batch, config, key, bid, context, project_id=context["id"])
                request = replace(request, timeout=min(300, max(1, request.timeout)))
                batches.append(
                    {
                        "id": bid,
                        "operation_id": uuid4().hex,
                        "completed": adopted,
                        "snapshot": {
                            "units": batch,
                            "request": request_to_record(request),
                            "rows": freeze_dialogue_rows(batch, request, context),
                            "entries": [],
                        },
                    }
                )
        return dict(project_id=project_id, document_id=document_id, project_metadata=model.metadata,
                    context=context, path=path, folder=folder, key=key, raw_hash=raw_hash,
                    units=units, provider=provider, snapshot=snapshot, batches=batches,
                    use_baseline=not bool(existing),
                    completed_targets={str(u[0]): entries[str(u[0])]["target_text"] for u in done})

    def publish_file(self, work, prepared, actor_id, project_id):
        """Import and queue in the caller's transaction; no nested commit."""
        current = work.connection.execute('SELECT folder,metadata FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone()
        if (prepared['project_id'] != project_id or current is None or current['folder'] != prepared['folder']
            or DocumentsRepository(work.connection).id_for(project_id, prepared['key']) != prepared['document_id']):
            raise JobError('source_changed', 'Prepared source identity changed before publication')
        if (json.loads(current['metadata']) != prepared['project_metadata']
            or self.runtime.project_configuration.context(project_id) != prepared['context']):
            raise JobError('source_changed', 'Translation context changed before publication')
        path, folder, key = (prepared[k] for k in ("path", "folder", "key"))
        from scriptneko.paths import within
        path = within(self.runtime.paths.projects, folder, key)
        raw_hash, snapshot, batches, provider = (prepared[k] for k in ("raw_hash", "snapshot", "batches", "provider"))
        if source_digest(path) != raw_hash:
            raise JobError("source_changed", "Source changed while preparing the job")
        recipe = self.runtime.templates.get_template(snapshot["recipe"]["name"])
        if recipe is None or recipe.recipe != snapshot["recipe"]:
            raise JobError("source_changed", "Recipe changed while preparing the job")
        document_id = DocumentsRepository(work.connection).ensure(project_id, key)
        conflicts = self.runtime.editing.import_units_in_work(
            work, Actor(actor_id), project_id, document_id,
            [{"unit_id": str(u[0]), "source_text": u[2], "speaker": u[3], "order": i}
             for i, u in enumerate(prepared["units"])])
        if conflicts:
            raise JobError("source_changed", "Resolve source import conflicts before running AI")
        entries = {e["unit_id"]: e for e in self.runtime.editing.entries_in_work(work, project_id, document_id)}
        if prepared['use_baseline']:
            completed = self.runtime.queue_baselines.completed(project_id, key, raw_hash, snapshot['recipe'], entries,
                                                               connection=work.connection)
            if completed != frozenset(prepared['completed_targets']):
                raise JobError('source_changed', 'Initial translation state changed during preparation')
        for uid, target in prepared["completed_targets"].items():
            if entries[uid]["target_text"] != target:
                raise JobError("source_changed", "Saved translation changed during preparation")
        for batch in batches:
            batch["snapshot"]["entries"] = [entries[str(u[0])] for u in batch["snapshot"]["units"]]
        identity = uuid4().hex
        repo = JobRepository(work.connection)
        repo.insert(
            {
                "id": identity,
                "folder": folder,
                "file_key": key,
                "project_id": project_id,
                "document_id": document_id,
                "actor_id": actor_id,
                "provider": provider,
                "source_hash": raw_hash,
                "snapshot": snapshot,
                "created_at": self.clock(),
            },
            batches,
        )
        return repo.summaries(identity=identity)[0]

    def validate(self, work, row):
        self.authorize(work, row["actor_id"], row)
        from scriptneko.paths import within
        location = DocumentsRepository(work.connection).location(row['document_id'])
        if (location is None or location['project_id'] != row['project_id']
            or location['folder'] != row['folder'] or location['file_key'] != row['file_key']):
            raise JobError('source_changed', 'Queued source location changed')
        path = Path(within(self.runtime.paths.projects, row["folder"], row["file_key"]))
        try:
            digest = source_digest(path)
        except OSError:
            raise JobError("source_changed", "Source is unavailable") from None
        if digest != row["source_hash"]:
            raise JobError("source_changed", "Source changed")
        recipe = self.runtime.templates.get_template(row["snapshot"]["recipe"]["name"])
        if recipe is None or recipe.recipe != row["snapshot"]["recipe"]:
            raise JobError("source_changed", "Recipe changed")

    def execute(self, row, batch, attempt):
        provider = row["provider"]
        config = self.runtime.config.get_all()
        current = self.provider_snapshot(provider, config)
        if (current["version"], current["implementation_hash"]) != (
            row["snapshot"]["version"],
            row["snapshot"]["implementation_hash"],
        ):
            raise JobError("provider_changed", "Provider changed")
        # Resolve secrets now, but keep all ordinary provider settings frozen.
        settings = self.runtime.plugins.settings(provider, config)
        settings.update(row["snapshot"]["settings"])
        config["PLUGINS"] = {
            **config.get("PLUGINS", {}),
            provider: {"enabled": True, "settings": settings},
        }
        request = request_from_record(batch['snapshot']['request'])
        if ((request.project_id, request.file_key, request.batch_id, request.surface) !=
                (row['project_id'], row['file_key'], batch['id'], 'translator')
                or request.actor_id is not None and request.actor_id != row['actor_id']):
            raise JobError('source_changed', 'Queued request identity changed')
        request = replace(request, attempt=attempt - 1, actor_id=row['actor_id'])
        def cancelled():
            if self.runtime.closing.is_set():
                return True
            with self.work() as work:
                current = JobRepository(work.connection).get(row['id'])
                return not current or bool(current['cancel_requested'])
        with invocation_scope(Invocation(project_id=row['project_id'], actor_id=row['actor_id'],
                              request_id=batch['id'], surface='translator', cancellation=Cancellation(cancelled))):
            return execute_translation(self.runtime.plugins, request,
                                       batch["snapshot"]["units"], provider, config,
                                       on_response=(lambda response: self.capture_response(row, batch, attempt, response))
                                       if row.get("lease_owner") else None)

    def capture_response(self, row, batch, number, response):
        """Commit exact model content without keeping a transaction over HTTP."""
        with self.work(write=True) as work:
            JobRepository(work.connection).owner(row["id"], row["lease_owner"], self.clock())
            updated = work.connection.execute("""UPDATE translation_attempts
                SET response_text=?,response_tokens=? WHERE batch_id=? AND number=?
                AND state='dispatched' AND response_text IS NULL
                AND batch_id IN (SELECT id FROM translation_batches WHERE job_id=?)""",
                (response.text, response.tokens, batch["id"], number, row["id"]))
            if updated.rowcount != 1:
                raise JobError("lease", "Provider attempt is no longer awaiting this response")
            work.commit()

    def stop_requested(self, repo, row):
        if row["cancel_requested"] or self.runtime.closing.is_set():
            repo.state(
                row["id"],
                "cancelled" if row["cancel_requested"] == 1 else "paused",
                self.clock(),
            )
            return True
        return False

    def run_once(self, identity=None):
        owner = uuid4().hex
        with self.work(write=True) as work:
            repo = JobRepository(work.connection)
            recovered = repo.recover(self.clock())
            row = repo.claim(
                owner, self.clock(), self.LEASE, identity
            )
            work.commit()
        notify_projects(self.changed, recovered + ([row] if row else []))
        if not row:
            return None
        identity = row["id"]
        attempt_id = None
        batch = None
        try:
            with self.work(write=True) as work:
                repo = JobRepository(work.connection)
                row = repo.owner(identity, owner, self.clock())
                if self.stop_requested(repo, row):
                    work.commit()
                    notify_translation(self.changed, row['project_id'], identity)
                    return self.get(identity)
                self.validate(work, row)
                batch = repo.next_batch(identity)
                if batch is None:
                    total_units = repo.total_units(identity)
                if batch and batch["state"] == "pending":
                    number = work.connection.execute(
                        "SELECT COUNT(*)+1 FROM translation_attempts WHERE batch_id=?",
                        (batch["id"],),
                    ).fetchone()[0]
                    attempt_id = uuid4().hex
                    work.connection.execute(
                        "INSERT INTO translation_attempts(id,batch_id,number,state,started_at) VALUES (?,?,?,'dispatched',?)",
                        (attempt_id, batch["id"], number, self.clock()),
                    )
                    work.connection.execute(
                        "UPDATE translation_batches SET state='dispatching' WHERE id=?",
                        (batch["id"],),
                    )
                work.commit()
            if attempt_id:
                notify_translation(self.changed, row['project_id'], identity,
                                   batch_id=batch['id'], area='logs')
                self.log("dispatched", row, batch["id"], attempt_id, batch["unit_count"])
                result = self.execute(row, batch, number)
                expected = {str(u[0]) for u in batch["snapshot"]["units"]}
                if (
                    not isinstance(result, dict)
                    or set(map(str, result)) != expected
                    or any(not isinstance(v, str) for v in result.values())
                ):
                    raise JobError("invalid", "Provider returned invalid result")
                result = {str(k): v for k, v in result.items()}
                with self.work(write=True) as work:
                    repo = JobRepository(work.connection)
                    repo.owner(identity, owner, self.clock())
                    work.connection.execute(
                        "UPDATE translation_batches SET state='received',result=? WHERE id=?",
                        (json.dumps(result), batch["id"]),
                    )
                    work.connection.execute(
                        "UPDATE translation_attempts SET state='received',finished_at=? WHERE id=?",
                        (self.clock(), attempt_id),
                    )
                    work.commit()
                batch["result"] = result
                notify_translation(self.changed, row['project_id'], identity,
                                   batch_id=batch['id'], area='logs')
                self.log("received", row, batch["id"], attempt_id, batch["unit_count"])
            if batch:
                with self.work(write=True) as work:
                    repo = JobRepository(work.connection)
                    row = repo.owner(identity, owner, self.clock())
                    if self.stop_requested(repo, row):
                        work.commit()
                        notify_translation(self.changed, row['project_id'], identity,
                                           batch_id=batch['id'])
                        return self.get(identity)
                    self.validate(work, row)
                    edits = [
                        Edit(
                            e["project_id"],
                            e["document_id"],
                            e["id"],
                            e["revision"],
                            {"target_text": batch["result"][e["unit_id"]]},
                        )
                        for e in batch["snapshot"]["entries"]
                    ]
                    self.runtime.edits.apply_in_work(
                        work,
                        Actor(user_id=row["actor_id"]),
                        edits,
                        batch["operation_id"],
                        surface="ai",
                    )
                    work.connection.execute(
                        "UPDATE translation_batches SET state='applied' WHERE id=?",
                        (batch["id"],),
                    )
                    repo.state(
                        identity,
                        "queued",
                        self.clock(),
                        next_run=self.clock() + row["snapshot"]["delay"],
                    )
                    work.commit()
                notify_translation(self.changed, row['project_id'], identity,
                                   batch_id=batch['id'])
                self.log("applied", row, batch["id"], attempt_id, batch["unit_count"])
                self.runtime.edits.publish()
            else:
                self.runtime.editing.deliver()
                pending = self.runtime.editing.pending_exports(
                    row['project_id'], row['document_id']
                )
                completed = False
                with self.work(write=True) as work:
                    repo = JobRepository(work.connection)
                    row = repo.owner(identity, owner, self.clock())
                    if not self.stop_requested(repo, row):
                        repo.state(
                            identity,
                            "export_pending" if pending else "completed",
                            self.clock(),
                            code="export_pending" if pending else None,
                            message="Translation saved in database; output export is pending retry"
                            if pending
                            else None,
                            next_run=self.clock() + 5 if pending else 0,
                        )
                        completed = not pending
                    work.commit()
                notify_translation(self.changed, row['project_id'], identity)
                if completed:
                    self.log("completed", row, unit_count=total_units)
        except Exception as exc:
            failure = classify(exc)
            with self.work(write=True) as work:
                repo = JobRepository(work.connection)
                current = repo.get(identity)
                # An obsolete worker must never change the successor's state.
                if (
                    current["lease_owner"] != owner
                    or (current["lease_until"] or 0) <= self.clock()
                ):
                    recovered = repo.recover(self.clock())
                    work.commit()
                    notify_projects(self.changed, recovered)
                    return self.get(identity)
                if attempt_id:
                    work.connection.execute(
                        "UPDATE translation_attempts SET state=CASE WHEN state='received' THEN state ELSE ? END,finished_at=?,error_code=? WHERE id=?",
                        ("uncertain" if failure.uncertain else "failed", self.clock(), failure.code, attempt_id),
                    )
                retry = (
                    failure.retryable
                    and not failure.uncertain
                    and attempt_id
                    and number <= row["snapshot"]["max_retries"]
                )
                if retry:
                    work.connection.execute(
                        "UPDATE translation_batches SET state='pending' WHERE id=? AND state='dispatching'",
                        (batch["id"],),
                    )
                if failure.uncertain and current["cancel_requested"] != 1:
                    repo.state(
                        identity,
                        "uncertain",
                        self.clock(),
                        code=failure.code,
                        message=failure.message,
                    )
                elif not self.stop_requested(repo, current):
                    repo.state(
                        identity,
                        "queued"
                        if retry
                        else "uncertain"
                        if failure.uncertain
                        else "failed",
                        self.clock(),
                        code=failure.code,
                        message="Automatic retry limit reached. Review the job before an explicit resume."
                        if failure.retryable and not retry
                        else failure.message,
                        next_run=self.clock() + retry_delay(number) if retry else 0,
                    )
                work.commit()
            notify_translation(self.changed, row['project_id'], identity,
                               batch_id=batch['id'] if batch else None)
            self.log(failure.code, row, batch["id"] if batch else None, attempt_id)
        return self.get(identity)

    def log(self, event, row, batch_id=None, attempt_id=None, unit_count=None):
        self.runtime.api_logger.info(
            json.dumps(
                {
                    "event": event,
                    "project_id": row["project_id"],
                    "job_id": row["id"],
                    "file_key": row["file_key"],
                    "provider": row["provider"],
                    "batch_id": batch_id,
                    "attempt_id": attempt_id,
                    "time": self.clock(),
                } | ({"unit_count": unit_count} if unit_count is not None else {})
            )
        )

    def tick(self):
        """Called by the runtime supervisor; bounded submissions, no task backlog."""
        with self.lock:
            for future in self.futures:
                if (
                    future.done()
                    and not future.cancelled()
                    and future.exception() is not None
                ):
                    self.runtime.error_logger.error('{"event":"job_worker_error"}')
            self.futures = [f for f in self.futures if not f.done()]
            if self.runtime.closing.is_set():
                return
            maximum = min(16, max(1, int(self.runtime.config.get("max_parallel", 5))))
            if self.executor is not None and maximum != self.capacity:
                # Drain admitted calls before resizing; do not refill the old
                # capacity while the user is lowering the concurrency limit.
                if self.futures:
                    return
                self.executor.shutdown(wait=True)
                self.executor = None
            if self.executor is None:
                self.executor = self.runtime.executor(maximum)
                self.capacity = maximum
            for _ in range(self.capacity - len(self.futures)):
                self.futures.append(self.executor.submit(self.run_once))
