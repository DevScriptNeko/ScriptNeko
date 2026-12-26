"""Reviewed file imports; plans bind actor, bytes, recipe and entry revisions."""

from dataclasses import asdict, replace
from hashlib import sha256
import json
from uuid import uuid4
from scriptneko.formats import FormatError
from scriptneko.formats.selection import select_recipe
from scriptneko.paths import within, components
from scriptneko.services.edits import Edit, EditError, EditService, MAX_EDITS
from scriptneko.languages import LanguagePair
from scriptneko.services.imports import import_changes


def digest(raw):
    return sha256(raw).hexdigest() if raw is not None else None


def recipe_digest(recipe):
    return digest(json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode())


def separate_plugin_target(recipe):
    """Opt-in for plugin recipes whose missing translation must stay absent."""
    return ":" in recipe["template_type"] and recipe["config"].get("write_target") is True


def direct_ocr_recording(file_key, recipe):
    """Recognize the recorder's v2 layout even if a transferred recipe was renamed."""
    return (
        file_key.lower().endswith(".ocr.json") and recipe["file_extension"].lower() == ".ocr.json"
        and recipe["template_type"] == "json" and recipe["config"].get("mapping") == {
            "records": ["entries", {"each": True}],
            "id": {"mode": "field", "value": {"pointer": "/id"}},
            "sources": [{"pointer": "/text"}], "targets": ["/translation"], "target_mode": "separate",
        }
    )


def output_value(unit, recipe):
    """A missing separate translation field does not turn its source into a target."""
    if unit.target is not None:
        return unit.target
    config = recipe["config"]
    kind = recipe["template_type"]
    if kind == "json":
        mapping = config["mapping"]
        if mapping.get("targets") and mapping.get("target_mode") != "overwrite":
            return None
    elif (kind == "xml" and config.get("write_target")) or separate_plugin_target(recipe):
        return None
    elif kind in ("csv", "xlsx", "xls", "ods") and config.get("target_column") not in (
        None, config.get("text_column", 0)
    ):
        return None
    return unit.source


def _layout(recipe):
    # Only the parser and mapping affect what an output row means. Preview
    # approval and export still bind the entire recipe via recipe_digest.
    return recipe.get("template_type"), recipe.get("config")


def _projections(connection, document_id, output_hash, recipe, *, local_only=False):
    """Follow the physical base of each sparse write, newest to oldest."""
    parent = output_hash
    before = (1 << 63) - 1
    exact = True
    while True:
        # Walk disjoint rowid ranges. A missing parent means an external
        # edit. Its unchanged rows may still match the last local output.
        query = ("SELECT rowid,source_hash,recipe,revisions FROM export_artifacts "
                 "WHERE document_id=? AND rowid<=? ")
        args = (document_id, before)
        if parent:
            query += "AND output_hash=? "
            args += (parent,)
        row = connection.execute(query + "ORDER BY rowid DESC LIMIT 1", args).fetchone()
        if row is None:
            if not parent:
                return
            parent = None
            exact = False
            continue
        before = row["rowid"] - 1
        stamps = json.loads(row["revisions"])
        header = next(iter(stamps.values()), None)
        if not isinstance(header, dict):
            return  # historical numeric entry ID -> revision map
        if (not parent or local_only) and header.get("local") is False:
            continue
        if _layout(json.loads(row["recipe"])) != _layout(recipe):
            break
        yield row, stamps, exact, bool(parent)
        if "local" in header and "base" not in header:
            break  # full reconstruction with no inherited rows
        parent = header.get("base")


def _mutable_candidates(connection, document_id, document, translated, output_hash, recipe, baseline):
    # Text-as-ID exports are always full renders. An exact older projection
    # belongs to its own source order, even after additions or replacements.
    projection = next(_projections(connection, document_id, output_hash, recipe), None)
    if projection and projection[0]["source_hash"] != document.digest and projection[2]:
        return {}
    if len(translated.units) != len(document.units):
        raise FormatError(
            "mutable_id", "Output row count differs; text IDs cannot safely align. "
            "Use a stable ID column or an explicit row-ID recipe.",
        )
    if projection and not projection[2] and projection[0]["source_hash"] != document.digest:
        raise FormatError("mutable_id", "Source and output both changed. Review text IDs before importing.")
    if not projection and baseline:
        old_keys = [u["key"] for u in json.loads(baseline["snapshot"])["units"]]
        if old_keys != [u.key for u in document.units]:
            raise FormatError("mutable_id", "Source text IDs changed. Review output before importing.")
    return {u.key: row for u, row in zip(document.units, translated.units)}


def _legacy_sources(connection, document_id):
    return {(r[0], r[1] - 1): r[2] for r in connection.execute(
        "SELECT h.entry_id,h.revision,h.old_source_text "
        "FROM translator_editor_history h JOIN translator_editor_entries e ON e.id=h.entry_id "
        "WHERE e.document_id=? AND h.old_text IS NULL AND h.revision IS NOT NULL", (document_id,)
    )}


def _flag_previous_sources(connection, document_id, changes):
    """Warn about unverified matches. Never decide on the user's behalf."""
    pending = {}
    for change in changes:
        current, incoming = change["current"], change["incoming"]
        if not current or current["target_text"] is not None or not incoming or incoming["target"] is None:
            continue
        if incoming["target"] == current["source_text"] != incoming["source"]:
            change["possible_previous_source"] = True
        elif current["revision"] and incoming["target"] != incoming["source"]:
            pending[current["id"]] = change
    if not pending:
        return
    # One streaming query per affected document, independent of the number
    # of candidates. Keep the existing review choices even for exact matches.
    for entry_id, source in connection.execute(
        "SELECT h.entry_id,h.old_source_text FROM translator_editor_history h "
        "JOIN translator_editor_entries e ON e.id=h.entry_id "
        "WHERE e.document_id=? AND h.old_text IS NULL AND h.new_text IS NULL "
        "AND h.old_source_text<>h.new_source_text", (document_id,)
    ):
        change = pending.get(entry_id)
        if change and change["incoming"]["target"] == source:
            change["possible_previous_source"] = True
            del pending[entry_id]
            if not pending:
                break


def merge_output(connection, document_id, units, candidates, entries, output_hash, recipe, *, direct_ocr=False):
    """Only import output values that are not generated source placeholders."""
    existing = {entry["unit_id"]: entry for entry in entries}
    pending = {}
    for index, unit in enumerate(units):
        candidate = candidates.get(unit.key)
        if candidate is None:
            continue
        target = output_value(candidate, recipe)
        if target is None or (target == unit.source and candidate.target is None):
            continue
        entry = existing.get(unit.key)
        if direct_ocr and entry and entry["target_text"] == target:
            # A local copy of the current translation must not mask a newer
            # draft from the recorder. import_changes will compare the draft
            # to the last reviewed recording and keep web edits by default.
            continue
        if entry and entry["target_text"] != target:
            pending[unit.key] = (index, target)
        else:
            units[index] = replace(unit, target=target)
    if not pending:
        return
    legacy = None
    for _, stamps, exact, linked in _projections(connection, document_id, output_hash, recipe, local_only=direct_ocr):
        for key in pending.keys() & stamps.keys():
            index, target = pending[key]
            stamp = stamps[key]
            entry = existing[key]
            if isinstance(stamp, dict) and stamp.get("id") == entry["id"]:
                if direct_ocr and exact and stamp.get("local") is True:
                    # Import updates the DB, not the output file. A later sparse
                    # save can still inherit a superseded local translation. Only
                    # ignore that value along an exact, verified projection chain.
                    del pending[key]
                    continue
                fallback = stamp.get("fallback")
                if exact and "fallback" not in stamp and entry["target_text"] is None:
                    # In RC1 the state at revision r is the before-image of r+1.
                    if legacy is None:
                        legacy = _legacy_sources(connection, document_id)
                    rev = stamp.get("revision")
                    old = (entry["source_text"] if rev == entry["revision"]
                           else legacy.get((entry["id"], rev)))
                    fallback = digest(old.encode()) if old is not None else None
                if fallback == digest(target.encode()):
                    del pending[key]
                    continue
                if fallback and "local" not in stamp and not linked:
                    # Pre-fix ZIPs and local writes shared the same ledger.
                    # An unrelated generated value cannot supersede the
                    # actual placeholder inherited by a sparse local save.
                    continue
            del pending[key]
            units[index] = replace(units[index], target=target)
        if not pending:
            break
    for index, target in pending.values():
        units[index] = replace(units[index], target=target)


class DocumentTransfers:
    def __init__(self, root, templates, work, editing):
        self.root, self.templates, self.work, self.editing = (
            root,
            templates,
            work,
            editing,
        )

    @staticmethod
    def context(work, actor, project_id, surface="import"):
        EditService.validate_actor(actor)
        if not isinstance(project_id, str) or not project_id:
            raise EditError('invalid', 'Project ID required')
        work.edits.authorize(actor, project_id, surface)
        project = work.connection.execute(
            'SELECT folder,metadata FROM projects WHERE id=?', (project_id,)).fetchone()
        metadata = json.loads(project['metadata'])
        return {'import_version': 4, 'folder': project['folder'], 'languages': asdict(LanguagePair.from_metadata(metadata)),
                'templates': metadata['templates']}

    def authorize(self, actor, project_id):
        with self.work() as work:
            return self.context(work, actor, project_id)

    def _files(self, folder, file_key):
        components(file_key)
        source = within(self.root, folder, file_key)
        output = within(self.root, folder, "output", file_key)
        if not source.is_file():
            raise EditError("not_found", "Source document not found")

        def read(path):
            if not path.is_file():
                return None
            with path.open("rb") as stream:
                raw = stream.read(64 * 1024 * 1024 + 1)
            if len(raw) > 64 * 1024 * 1024:
                raise FormatError("limit", "File exceeds 64 MiB")
            return raw

        return read(source), read(output)

    def _template(self, project_id, folder, file_key, name=None):
        assigned = self.templates.get_project_templates(project_id)
        if name is None:
            name = self.selected_recipe(project_id, file_key)
        source = None if name else self._files(folder, file_key)[0]
        recipe = select_recipe(self.templates.registry, [template.recipe for template in assigned],
                               file_key, source, name)
        return next(template for template in assigned if template.name == recipe['name'])

    def selected_recipe(self, project_id, file_key):
        with self.work() as work:
            baseline = work.connection.execute(
                "SELECT b.snapshot FROM document_baselines b JOIN documents d ON d.id=b.document_id WHERE d.project_id=? AND d.file_key=?",
                (project_id, file_key),
            ).fetchone()
        return json.loads(baseline[0]).get("recipe_name") if baseline else None

    def preview(
        self, actor, project_id, selector, recipe_name=None, *, include_reviewed=False, surface="import"
    ):
        from scriptneko.services.document_imports import DocumentImports
        selector = DocumentImports.selector(selector)
        with self.work() as work:
            context = self.context(work, actor, project_id, surface)
            if 'document_id' in selector:
                document = work.connection.execute(
                    'SELECT file_key FROM documents WHERE id=? AND project_id=?',
                    (selector['document_id'], project_id)).fetchone()
                if not document:
                    raise EditError('not_found', 'Document not found in project')
                file_key = document['file_key']
            else:
                file_key = selector['source_key']
        folder = context['folder']
        try:
            components(file_key)
        except ValueError as exc:
            raise EditError("invalid", "Invalid document path") from exc
        if recipe_name is not None and (
            not isinstance(recipe_name, str) or not recipe_name
        ):
            raise EditError("invalid", "recipe_name must be a nonempty string")
        template = self._template(project_id, folder, file_key, recipe_name)
        source, output = self._files(folder, file_key)
        document = template.registry.parse(
            template.template_type, source, template.config
        )
        units = list(document.units)
        if output is not None:
            mutable = any(d.code == "mutable_id" for d in document.diagnostics)
            translated = template.registry.parse(
                template.template_type,
                output,
                template.config | ({"id_mode": "row"} if mutable else {}),
            )
            if not mutable:
                candidates = {u.key: u for u in translated.units}
        output_hash = digest(output)
        with self.work(write=True) as work:
            if self.context(work, actor, project_id, surface) != context:
                raise EditError('conflict', 'Project import settings changed; create a new preview')
            work.connection.execute(
                "INSERT OR IGNORE INTO documents(id,project_id,file_key) VALUES (?,?,?)",
                (uuid4().hex, project_id, file_key),
            )
            identity = work.connection.execute(
                "SELECT id FROM documents WHERE project_id=? AND file_key=?",
                (project_id, file_key),
            ).fetchone()[0]
            if 'document_id' in selector and identity != selector['document_id']:
                raise EditError('conflict', 'Document identity changed; refresh the catalogue')
            from .persistence.edits import ENTRY_SELECT

            entries = [
                dict(r)
                for r in work.connection.execute(
                    ENTRY_SELECT + " AND d.id=?", (identity,)
                )
            ]
            baseline = work.connection.execute(
                "SELECT * FROM document_baselines WHERE document_id=?", (identity,)
            ).fetchone()
            direct_ocr = direct_ocr_recording(file_key, template.recipe)
            if output is not None:
                if mutable:
                    candidates = _mutable_candidates(work.connection, identity, document, translated,
                                                     output_hash, template.recipe, baseline)
                merge_output(work.connection, identity, units, candidates, entries, output_hash, template.recipe,
                             direct_ocr=direct_ocr)
            previous = (
                json.loads(baseline["snapshot"])
                if baseline
                and baseline["recipe_hash"] == recipe_digest(template.recipe)
                else None
            )
            payload = {
                "id": uuid4().hex,
                "project_id": project_id,
                "surface": surface,
                "context": context,
                "folder": folder,
                "file_key": file_key,
                "document_id": identity,
                "source_hash": digest(source),
                "output_hash": output_hash,
                "recipe_hash": recipe_digest(template.recipe),
                "recipe_name": template.name,
                "units": [asdict(u) for u in units],
                "revisions": {str(e["id"]): e["revision"] for e in entries},
                "changes": import_changes(
                    units, entries, previous, include_reviewed=include_reviewed,
                    ignore_accepted_targets=direct_ocr,
                ),
                "baseline": dict(baseline) if baseline else None,
                "diagnostics": [asdict(d) for d in document.diagnostics],
            }
            _flag_previous_sources(work.connection, identity, payload["changes"])
            # A changed recipe still needs an explicit review, even when its
            # units are identical. Otherwise export stays blocked forever with
            # no applicable preview to refresh the baseline.
            if not payload["changes"] and (baseline is None or previous is not None) and (
                not recipe_name or (previous or {}).get("recipe_name") == recipe_name
            ):
                work.commit()
                return payload | {"id": None}
            recent = work.connection.execute(
                "SELECT payload FROM document_import_plans WHERE document_id=? AND actor_key=? AND applied_result IS NULL ORDER BY rowid DESC LIMIT 1",
                (identity, actor.key),
            ).fetchone()
            if recent:
                saved = json.loads(recent["payload"])
                if {k: v for k, v in saved.items() if k != "id"} == {
                    k: v for k, v in payload.items() if k != "id"
                }:
                    work.commit()
                    return saved
            work.connection.execute(
                "INSERT INTO document_import_plans(id,actor_key,document_id,payload) VALUES (?,?,?,?)",
                (payload["id"], actor.key, identity, json.dumps(payload)),
            )
            work.commit()
        return payload

    def apply(self, actor, project_id, plan_id, choices, *, surface="import"):
        if not isinstance(plan_id, str) or not plan_id:
            raise EditError("invalid", "plan_id must be a nonempty string")
        if not isinstance(choices, dict) or any(
            value not in ("keep", "import", "source", "target") for value in choices.values()
        ):
            raise EditError(
                "invalid", "Invalid import choice"
            )
        with self.work(write=True) as work:
            context = self.context(work, actor, project_id, surface)
            record = work.connection.execute(
                "SELECT * FROM document_import_plans WHERE id=? AND actor_key=?",
                (plan_id, actor.key),
            ).fetchone()
            if not record:
                raise EditError("not_found", "Import plan not found")
            plan = json.loads(record["payload"])
            if plan.get('project_id') != project_id:
                raise EditError("not_found", "Import plan not found in route project")
            project = work.connection.execute(
                "SELECT project_id FROM documents WHERE id=?", (plan["document_id"],)
            ).fetchone()
            if not project or project[0] != project_id:
                raise EditError('not_found', 'Import document not found in project')
            policy = work.edits.authorize(actor, project_id, surface)
            if plan.get("surface", "import") != surface:
                raise EditError("conflict", "Import plan belongs to another surface")
            if not policy['admin'] and any(
                change['kind'] == 'source_changed' and choices.get(change['key']) in ('import', 'source')
                for change in plan['changes']
            ):
                raise EditError('role_forbidden', 'Administrator required to replace source text')
            if record["applied_result"]:
                saved = json.loads(record["applied_result"])
                if saved["choices"] != choices:
                    raise EditError(
                        "operation_conflict",
                        "Plan was already applied with different choices",
                    )
                return saved["result"]
            baseline = work.connection.execute(
                'SELECT * FROM document_baselines WHERE document_id=?',
                (plan['document_id'],)).fetchone()
            if plan.get('context') != context or plan.get('baseline') != (dict(baseline) if baseline else None):
                raise EditError('conflict', 'Project settings or import decisions changed; create a new preview')
            source, output = self._files(plan["folder"], plan["file_key"])
            template = self._template(
                project_id, plan["folder"], plan["file_key"], plan["recipe_name"]
            )
            if (digest(source), digest(output), recipe_digest(template.recipe)) != (
                plan["source_hash"],
                plan["output_hash"],
                plan["recipe_hash"],
            ):
                raise EditError(
                    "conflict", "File or recipe changed; create a new import preview"
                )
            current = list(
                work.connection.execute(
                    "SELECT id,revision FROM translator_editor_entries WHERE document_id=?",
                    (plan["document_id"],),
                )
            )
            if {str(r["id"]): r["revision"] for r in current} != plan["revisions"]:
                raise EditError(
                    "conflict",
                    "Dialogue changed since import preview; create a new preview",
                )
            if set(choices) != {change["key"] for change in plan["changes"]}:
                raise EditError(
                    "invalid", "Choose explicitly for every proposed change"
                )
            edits = []
            for change in plan["changes"]:
                choice = choices[change["key"]]
                if choice == "keep":
                    continue
                if change["kind"] == "missing":
                    raise EditError(
                        "invalid", "Missing source units are retained; choose keep"
                    )
                unit, entry = change["incoming"], change["current"]
                if choice in ("source", "target") and (
                    change["kind"] != "source_changed" or unit["target"] is None
                ):
                    raise EditError("invalid", "Separate choices require both source and target changes")
                if entry is None:
                    cursor = work.connection.execute(
                        "INSERT INTO translator_editor_entries(document_id,unit_id,source_text,speaker,unit_order) VALUES (?,?,?,?,?)",
                        (
                            plan["document_id"],
                            unit["key"],
                            unit["source"],
                            unit["speaker"],
                            unit["order"],
                        ),
                    )
                    entry = work.edits.entry(cursor.lastrowid)
                changes = {}
                if choice != "target":
                    if unit["source"] != entry["source_text"]:
                        changes.update(source_text=unit["source"], entry_status="untranslated")
                    if unit["speaker"] != entry["speaker"]:
                        changes["speaker"] = unit["speaker"]
                    if unit["order"] != entry["unit_order"]:
                        changes["unit_order"] = unit["order"]
                if choice != "source" and unit["target"] is not None:
                    changes["target_text"] = unit["target"]
                if changes:
                    edits.append(
                        Edit(
                            entry["project_id"],
                            entry["document_id"],
                            entry["id"],
                            entry["revision"],
                            changes,
                        )
                    )
            # Commit once, including all subreceipts and the public plan receipt.
            # A veto or failed write in a later batch rolls back the entire plan.
            result = {"success": True, "entries": [], "operation_id": plan_id}
            for start in range(0, len(edits), MAX_EDITS):
                batch_id = plan_id if not start else f"{plan_id}_{start}"
                batch = self.editing.service.apply_in_work(
                    work, actor, edits[start:start + MAX_EDITS], batch_id, surface="import"
                )
                result["entries"].extend(batch["entries"])
            old_baseline = work.connection.execute(
                "SELECT snapshot FROM document_baselines WHERE document_id=?",
                (plan["document_id"],),
            ).fetchone()
            reviewed_choices = (
                json.loads(old_baseline[0]).get("choices", {}) if old_baseline else {}
            ) | {key: ("keep" if value in ("keep", "target") else "import")
                 for key, value in choices.items()}
            work.connection.execute(
                "INSERT INTO document_baselines(document_id,source_hash,output_hash,recipe_hash,snapshot) VALUES (?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET source_hash=excluded.source_hash,output_hash=excluded.output_hash,recipe_hash=excluded.recipe_hash,snapshot=excluded.snapshot",
                (
                    plan["document_id"],
                    plan["source_hash"],
                    plan["output_hash"],
                    plan["recipe_hash"],
                    json.dumps(
                        {
                            "units": plan["units"],
                            "choices": reviewed_choices,
                            "revisions": plan["revisions"],
                            "recipe_name": plan["recipe_name"],
                        }
                    ),
                ),
            )
            work.connection.execute(
                "UPDATE document_import_plans SET applied_result=? WHERE id=?",
                (json.dumps({"choices": choices, "result": result}), plan_id),
            )
            work.commit()
        self.editing.service.publish()
        return result
