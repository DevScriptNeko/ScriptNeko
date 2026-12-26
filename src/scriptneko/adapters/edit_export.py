"""Projection of committed entry changes into legacy output files.

The original remains intact. Replace is atomic; errors leave an outbox event
pending. File locking is local to one installation process (supported profile).
"""

from pathlib import Path
from contextlib import nullcontext
import threading
from scriptneko.paths import within
from hashlib import sha256
import json
from .format_files import atomic_write
from .persistence.edits import ENTRY_SELECT
from .persistence.projects import DocumentsRepository
from scriptneko.formats import FormatError
from .export_blobs import ExportBlobs
from .document_transfers import digest, recipe_digest, output_value, separate_plugin_target, direct_ocr_recording


def _projection(entry, publish):
    return {
        "id": entry["id"],
        "revision": entry["revision"],
        "local": publish,
        "fallback": digest(entry["source_text"].encode()) if entry["target_text"] is None else None,
    }


class EditExporter:
    def __init__(self, root, templates, work, *, boundary=None, export_limits=None):
        self.root, self.templates, self.work = root, templates, work
        self.lock = threading.RLock()
        self.boundary = boundary if boundary is not None else nullcontext()
        self.blobs = ExportBlobs(within(Path(root).parent, 'exports'), export_limits)

    def __call__(self, event):
        if event["surface"] == "import" or "target_text" not in event["changes"]:
            return
        with self.boundary, self.lock:
            with self.work() as work:
                entry = work.edits.entry(event["entry_id"])
            if not entry:
                return
            self._publish(entry["project_id"], entry["document_id"], {entry["id"]})

    def receive_many(self, events):
        """Project each document once; acknowledge only successfully handled events.

        The outbox supplies at most one receipt batch. Source/recipe/render
        failures are isolated by document, with retry owned by the outbox.
        """
        acknowledged = set()
        groups = {}
        with self.boundary, self.lock:
            with self.work() as work:
                for event in events:
                    if event["surface"] == "import" or "target_text" not in event["changes"]:
                        acknowledged.add(event["event_id"])
                        continue
                    entry = work.edits.entry(event["entry_id"])
                    if not entry:
                        acknowledged.add(event["event_id"])
                        continue
                    key = (entry["project_id"], entry["document_id"])
                    ids, event_ids = groups.setdefault(key, (set(), set()))
                    ids.add(entry["id"])
                    event_ids.add(event["event_id"])
            # No database transaction remains open during format/plugin I/O.
            for (project_id, document_id), (ids, event_ids) in groups.items():
                try:
                    self._publish(project_id, document_id, ids)
                except Exception:
                    continue
                acknowledged.update(event_ids)
        return acknowledged

    def _publish(self, project_id, document_id, entry_ids):
        with self.work() as work:
            location = DocumentsRepository(work.connection).location(document_id)
        if not location or location['project_id'] != project_id:
            return
        source = within(self.root, location['folder'], location['file_key'])
        # DB-only documents do not require an output projection.
        if not source.is_file():
            return
        self.artifact(project_id, document_id, only_ids=entry_ids, publish=True)

    def artifact(self, project_id, document_id, *, only_ids=None, publish=False):
        """Build detached immutable bytes and provenance; paths are bounded cache."""
        # Hold the installation fence through the final output replacement,
        # after the artifact's SQLite commit releases its own writer lock.
        # Always enter it before self.lock, matching mutating HTTP use cases.
        with self.boundary, self.lock:
            with self.work() as work:
                location = DocumentsRepository(work.connection).location(document_id)
                if not location or location['project_id'] != project_id:
                    raise FormatError('document', 'Document not found in project')
            folder, file_key = location['folder'], location['file_key']
            source = within(self.root, folder, file_key)
            output = within(self.root, folder, "output", file_key)
            template = self.templates.get_template_for_file(project_id, str(source))
            with self.work() as work:
                baseline = work.connection.execute(
                    "SELECT b.snapshot,b.recipe_hash FROM document_baselines b WHERE b.document_id=?",
                    (document_id,),
                ).fetchone()
            if baseline:
                name = json.loads(baseline["snapshot"]).get("recipe_name")
                if name:
                    template = next(
                        (
                            item
                            for item in self.templates.get_project_templates(project_id)
                            if item.name == name
                        ),
                        None,
                    )
                if (
                    template
                    and recipe_digest(template.recipe) != baseline["recipe_hash"]
                ):
                    raise FormatError(
                        "recipe_changed",
                        "Recipe changed; review import before exporting",
                    )
            if not template:
                raise FormatError("recipe", "No matching format for export")
            document = template.read(source)
            if output.is_file() and output.stat().st_size > 64 * 1024 * 1024:
                raise FormatError("size", "Output exceeds the 64 MiB document limit")
            original_output = output.read_bytes() if output.is_file() else None
            mutable = any(d.code == "mutable_id" for d in document.diagnostics)
            # Without an existing projection there is nothing to preserve for
            # the other rows. Reconstruct every saved target, including blanks,
            # rather than silently replacing them with source text.
            projection_ids = only_ids if original_output is not None and not mutable else None
            base = (
                template.registry.parse(
                    template.template_type, original_output, template.config
                )
                if projection_ids is not None
                else document
            )
            with self.work() as work:
                entries = [
                    dict(row)
                    for row in work.connection.execute(
                        ENTRY_SELECT + " AND p.id=? AND e.document_id=?",
                        (project_id, document_id),
                    )
                ]
            if not entries:
                raise FormatError("entries", "Import the document before exporting")
            by_key = {u.key: u for u in document.units}
            known = {e["unit_id"]: e for e in entries}
            missing = set(by_key) - {unit.key for unit in base.units}
            rebase = projection_ids is not None and any(
                key in known and known[key]["id"] in projection_ids for key in missing
            )
            # Rebasing adds *all* missing source rows, even when only one
            # triggered the save. Validate and stamp each one before writing.
            required = by_key.keys() if projection_ids is None else missing if rebase else set()
            if required - known.keys():
                raise FormatError(
                    "new_source", "Source has new keys; review import before exporting"
                )
            if rebase:
                projection_ids = projection_ids | {known[key]["id"] for key in missing}
            translated = {}
            revisions = {}
            separate = separate_plugin_target(template.recipe) or direct_ocr_recording(file_key, template.recipe)
            for entry in entries:
                if projection_ids is not None and entry["id"] not in projection_ids:
                    continue
                unit = by_key.get(entry["unit_id"])
                if not unit:
                    if only_ids is not None and entry["id"] in only_ids:
                        raise FormatError(
                            "missing_source",
                            "Edited key no longer exists in source; review import",
                            entry["unit_id"],
                        )
                    continue  # explicitly absent source units are never resurrected in output
                if entry["source_text"] != unit.source:
                    raise FormatError(
                        "source_changed",
                        "Source differs from imported text; review import before export",
                        entry["unit_id"],
                    )
                # The adapter writes a separate target slot. Do not invent a
                # translation, even when other rows force a complete rebuild.
                # An explicit target equal to the source is still an edit.
                if separate and entry["target_text"] is None:
                    continue
                value = (
                    entry["target_text"]
                    if entry["target_text"] is not None
                    else entry["source_text"]
                )
                translated[entry["unit_id"]] = value
                revisions[entry["unit_id"]] = _projection(entry, publish)
            if rebase:
                # A reviewed new source key may not yet exist in output. Rebase
                # onto source, preserving other output translations by stable ID.
                retained = {
                    unit.key: value
                    for unit in base.units
                    if unit.key in by_key
                    and (value := output_value(unit, template.recipe)) is not None
                }
                translated = retained | translated
                base = document
            rendered = template.render(base, translated)
            if (
                source.read_bytes() != document.raw
                or (output.read_bytes() if output.is_file() else None)
                != original_output
            ):
                raise FormatError(
                    "file_changed",
                    "File changed while rendering; retry from a new snapshot",
                )
            # Save the physical base once per sparse map. A downloaded ZIP
            # can sit between two local saves without being their parent.
            original_hash = digest(original_output)
            if projection_ids is not None and revisions:
                next(iter(revisions.values()))["base"] = original_hash
            if publish and rendered == original_output:
                # After an interrupted acknowledgement the base is now the
                # completed projection. Reuse its original stamps on retry.
                with self.work() as work:
                    prior = work.connection.execute(
                        "SELECT revisions FROM export_artifacts WHERE document_id=? AND output_hash=? "
                        "AND source_hash=? AND recipe=? ORDER BY rowid DESC LIMIT 1",
                        (document_id, original_hash, document.digest, json.dumps(template.recipe)),
                    ).fetchone()
                if prior:
                    previous = json.loads(prior[0])
                    if all(isinstance(previous.get(key), dict) and
                           all(previous[key].get(k) == v for k, v in stamp.items() if k != "base")
                           for key, stamp in revisions.items()):
                        revisions = previous
            # The same projection retried after an interrupted acknowledgement
            # reuses its artifact instead of creating another full file copy.
            identity = sha256(json.dumps([entries[0]['document_id'], document.digest,
                sha256(rendered).hexdigest(), revisions, template.recipe], sort_keys=True).encode()).hexdigest()
            with self.work() as work:
                project_documents = {row['id'] for row in work.connection.execute(
                    'SELECT id FROM documents WHERE project_id=?', (project_id,))}
                committed_hashes = {row['output_hash'] for row in work.connection.execute(
                    'SELECT DISTINCT output_hash FROM export_artifacts WHERE document_id=?',
                    (document_id,))}
            artifact_path = self.blobs.store(
                document_id, source.suffix, rendered,
                project_documents=project_documents, committed_hashes=committed_hashes,
                current_hash=original_hash,
                publishing=publish,
            )
            with self.work(write=True) as work:
                work.connection.execute(
                    "INSERT OR IGNORE INTO export_artifacts(id,document_id,source_hash,output_hash,revisions,recipe) VALUES (?,?,?,?,?,?)",
                    (
                        identity,
                        entries[0]["document_id"],
                        document.digest,
                        sha256(rendered).hexdigest(),
                        json.dumps(revisions),
                        json.dumps(template.recipe),
                    ),
                )
                work.commit()
            if publish:
                output.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(output, rendered)
            return {
                "id": identity,
                "path": artifact_path,
                "bytes": rendered,
                "revisions": revisions,
                "source_hash": document.digest,
                "output_hash": sha256(rendered).hexdigest(),
            }
