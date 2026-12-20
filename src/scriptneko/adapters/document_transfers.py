"""Reviewed file imports; plans bind actor, bytes, recipe and entry revisions."""

from dataclasses import asdict, replace
from hashlib import sha256
import json
from uuid import uuid4
from scriptneko.formats import FormatError
from scriptneko.formats.selection import select_recipe
from scriptneko.paths import within, components
from scriptneko.services.edits import Edit, EditError, EditService
from scriptneko.languages import LanguagePair
from scriptneko.services.imports import import_changes


def digest(raw):
    return sha256(raw).hexdigest() if raw is not None else None


def recipe_digest(recipe):
    return digest(json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode())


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
        return {'folder': project['folder'], 'languages': asdict(LanguagePair.from_metadata(metadata)),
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
            by_key = {u.key: u for u in translated.units}
            if mutable and len(translated.units) != len(units):
                raise FormatError(
                    "mutable_id",
                    "Output row count differs; text IDs cannot safely align. Use a stable ID column or an explicit row-ID recipe.",
                )
            for index, unit in enumerate(units):
                candidate = (
                    translated.units[index]
                    if mutable and index < len(translated.units)
                    else by_key.get(unit.key)
                )
                if candidate:
                    target = (
                        candidate.target
                        if candidate.target is not None
                        else candidate.source
                    )
                    if target != unit.source or candidate.target is not None:
                        units[index] = replace(unit, target=target)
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
                "output_hash": digest(output),
                "recipe_hash": recipe_digest(template.recipe),
                "recipe_name": template.name,
                "units": [asdict(u) for u in units],
                "revisions": {str(e["id"]): e["revision"] for e in entries},
                "changes": import_changes(
                    units, entries, None if include_reviewed else previous
                ),
                "baseline": dict(baseline) if baseline else None,
                "diagnostics": [asdict(d) for d in document.diagnostics],
            }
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
            value not in ("keep", "import") for value in choices.values()
        ):
            raise EditError(
                "invalid", "Import choices must map unit keys to keep or import"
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
                change['kind'] == 'source_changed' and choices.get(change['key']) == 'import'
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
                if choices[change["key"]] == "keep":
                    continue
                if change["kind"] == "missing":
                    raise EditError(
                        "invalid", "Missing source units are retained; choose keep"
                    )
                unit, entry = change["incoming"], change["current"]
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
                if unit["source"] != entry["source_text"]:
                    changes.update(
                        source_text=unit["source"], entry_status="untranslated"
                    )
                if unit["target"] is not None:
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
            result = (
                self.editing.service.apply_in_work(
                    work, actor, edits, plan_id, surface="import"
                )
                if edits
                else {"success": True, "entries": [], "operation_id": plan_id}
            )
            old_baseline = work.connection.execute(
                "SELECT snapshot FROM document_baselines WHERE document_id=?",
                (plan["document_id"],),
            ).fetchone()
            reviewed_choices = (
                json.loads(old_baseline[0]).get("choices", {}) if old_baseline else {}
            ) | choices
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
