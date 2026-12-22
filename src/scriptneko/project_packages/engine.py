"""Project-only portable transfer; caller owns authorization, locks and commit.

capture() runs under the host mutation boundary and a single SQLite snapshot.
pack() performs compression afterwards. apply() never commits, publishes files,
loads a runtime, dispatches an AI job or invokes an extension callback.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath
import json
import tempfile
from uuid import uuid4
import zipfile
import zlib

from scriptneko.paths import within, components
from .archive import (FORMAT_VERSION, PackageError, PackageLimits, CapturedPackage, ExportedPackage,
                      ValidatedPackage, StageResult, ImportResult, strict_json,
                      check_json, json_bytes, safe_path, folded_path, zip_inventory,
                      read_checked, tree_snapshot, file_digest, write_member,
                      write_stream_member, extract_stream_member, ZipPaths)
from .schema import SECTIONS, BY_NAME, CHAT, METADATA_FIELDS, relations_for
from . import ai_team as team_portability
from . import dialogue_tags as tag_portability
from . import graphics as graphic_portability
from . import graphic_ai_workflow as graphic_workflow_portability
from . import native_game_assets as native_portability
from .output_provenance import restore_output_stamps
from .zip_index import preflight_zip


# Host-owned sidecars have already been adopted into canonical metadata/assets.
# Unknown game files are retained; queues, credentials and caches never are.
EXCLUDED_FILES = {'prompt.txt', 'prompt.txt.done', 'characters.csv', 'glossary.csv',
                  'names.json', 'project.json', 'projects.json', '.scriptneko-project-import.json',
                  '.scriptneko-project-creation.json'}
EXCLUDED_DIRS = {'attachments', 'avatars', '.cache', '__pycache__', '.git',
                 '.scriptneko', '.scriptneko-cache'}


def table_exists(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def portable_metadata(value, effective_prompt):
    if not isinstance(value, dict):
        raise PackageError('invalid', 'Stored project metadata is not an object')
    result = {key: deepcopy(value[key]) for key in METADATA_FIELDS if key in value}
    if result.get('prompt_mode', 'default') == 'default':
        if not isinstance(effective_prompt, str) or not effective_prompt.strip():
            raise PackageError('invalid', 'Resolve inherited project instructions before exporting')
        context = result.get('_configuration')
        if not isinstance(context, dict):
            raise PackageError('invalid', 'Project context requires migration review')
        context['prompt'] = effective_prompt
    result['prompt_mode'] = 'custom'
    validate_metadata(result)
    return result


def validate_metadata(value):
    from scriptneko.services.projects import validate_metadata as project_validate
    from scriptneko.services.project_configuration import validate_content
    from scriptneko.services.glossary import validate_state
    from scriptneko.languages import LanguagePair, locale
    if not isinstance(value, dict) or value.keys() - METADATA_FIELDS:
        raise PackageError('invalid', 'Unknown or secret project metadata field')
    check_json(value)
    try:
        project_validate(value)
        if value.get('prompt_mode') != 'custom':
            raise ValueError('Package project instructions must be explicit')
        context = value['_configuration']
        if not isinstance(context, dict) or set(context) != {'version', 'prompt', 'characters', 'story_context'} or type(context['version']) is not int or context['version'] != 3:
            raise ValueError('Unsupported project context')
        validate_content(dict(prompt_mode='custom', glossary=[], **{key: context[key] for key in ('prompt', 'characters', 'story_context')}))
        glossary = value['_glossaries']
        if not isinstance(glossary, dict) or set(glossary) != {'version', 'pairs'} or type(glossary['version']) is not int or glossary['version'] != 2 or not isinstance(glossary['pairs'], dict):
            raise ValueError('Unsupported glossary aggregate')
        for pair, state in glossary['pairs'].items():
            source, target = pair.split(':')
            if pair != LanguagePair(locale(source), locale(target)).key:
                raise ValueError('Noncanonical glossary locale pair')
            validate_state(state)
        if '_ai_team' in value:
            team_portability.validate_settings(value['_ai_team'])
        if '_graphics_ai' in value:
            graphic_workflow_portability.validate_settings(value['_graphics_ai'])
        for name in ('allow_chat', 'allow_user_uploads', 'stats_public', 'allow_graphics', 'download_allow_user', 'download_allow_guest'):
            if name in value and type(value[name]) is not bool:
                raise ValueError('Project feature flags must be boolean')
        if 'info_text' in value and (not isinstance(value['info_text'], str) or len(value['info_text']) > 1_000_000):
            raise ValueError('Invalid project notes')
    except (ValueError, KeyError, TypeError) as error:
        raise PackageError('invalid', str(error)) from error


def _needed_recipes(metadata, sections):
    names = set(metadata['templates'])
    for row in sections.get('document_baselines', []):
        value = row['snapshot']
        if isinstance(value, dict) and value.get('recipe_name'):
            names.add(value['recipe_name'])
    return names


class PackageEngine:
    def __init__(self, *, limits=None, extension_validator=None):
        self.limits = limits or PackageLimits()
        self.extension_validator = extension_validator

    def _extensions(self, values):
        from scriptneko.sdk.project_transfer import validate_project_extension
        from scriptneko.sdk.contracts import PluginError
        if not isinstance(values, (list, tuple)):
            raise PackageError('invalid', 'Extensions must be an array')
        result, seen = [], set()
        for value in values:
            try:
                converted = validate_project_extension(value)
                # SDK may return an immutable DTO or the validated mapping.
                if hasattr(converted, 'to_dict'):
                    converted = converted.to_dict()
                if converted is None:
                    converted = value
                converted = deepcopy(dict(converted))
                if self.extension_validator:
                    self.extension_validator(converted)
            except (ValueError, TypeError, PluginError) as error:
                raise PackageError('invalid', 'Invalid plugin project extension') from error
            if converted['plugin_id'] in seen:
                raise PackageError('invalid', 'Duplicate plugin extension')
            seen.add(converted['plugin_id'])
            result.append(converted)
        return result

    def _extension_contexts(self, values, extensions, target_project_id):
        if not isinstance(values, (list, tuple)):
            raise PackageError('invalid', 'Extension contexts must be an array')
        plugin_ids = {value['plugin_id'] for value in extensions}
        result, seen, total = [], set(), 0
        fields = {'plugin_id', 'source_project_id', 'target_project_id', 'document_ids',
                  'entry_ids', 'character_ids', 'revision_ids', 'version_ids', 'row_ids'}

        def mapping(pairs, kind):
            nonlocal total
            if not isinstance(pairs, list):
                raise PackageError('invalid', 'Extension identity map must contain pairs')
            keys = set()
            for pair in pairs:
                if not isinstance(pair, list) or len(pair) != 2 or any(type(value) is not kind or not value or kind is int and value < 1 for value in pair) or pair[0] in keys:
                    raise PackageError('invalid', 'Invalid extension identity map pair')
                keys.add(pair[0])
            total += len(pairs)
            if total > self.limits.max_rows:
                raise PackageError('too_large', 'Extension identity maps exceed limits')

        for value in values:
            if not isinstance(value, dict) or set(value) != fields or value['plugin_id'] not in plugin_ids or value['plugin_id'] in seen or not isinstance(value['source_project_id'], str) or not value['source_project_id'] or value['target_project_id'] != target_project_id:
                raise PackageError('invalid', 'Invalid extension remapping context')
            seen.add(value['plugin_id'])
            for key, kind in (('document_ids', str), ('entry_ids', int), ('character_ids', str), ('revision_ids', int), ('version_ids', int)):
                mapping(value[key], kind)
            if not isinstance(value['row_ids'], dict):
                raise PackageError('invalid', 'Extension row maps must be an object')
            for table, pairs in value['row_ids'].items():
                if table not in BY_NAME or 'id' not in BY_NAME[table].fields:
                    raise PackageError('invalid', 'Unknown extension row identity table')
                mapping(pairs, str if BY_NAME[table].fields['id'] == 's' else int)
            result.append(deepcopy(value))
        return result

    @staticmethod
    def _compose_extension_contexts(package, maps, project_id):
        original = {value['plugin_id']: value for value in package.extension_contexts}
        result = {}
        kinds = {'document_ids': 'documents', 'entry_ids': 'translator_editor_entries', 'character_ids': 'characters'}
        for extension in package.extensions:
            context = original.get(extension['plugin_id'])
            value = dict(plugin_id=extension['plugin_id'],
                         source_project_id=context['source_project_id'] if context else package.manifest['source']['project_id'],
                         target_project_id=project_id, revision_ids=[], version_ids=[])
            for field, table in kinds.items():
                value[field] = [[old, maps[table][current]] for old, current in context[field]] if context else [[old, new] for old, new in maps[table].items()]
            if context:
                value['row_ids'] = {table: [[old, maps[table][current]] for old, current in pairs] for table, pairs in context['row_ids'].items()}
                value['revision_ids'], value['version_ids'] = deepcopy(context['revision_ids']), deepcopy(context['version_ids'])
            else:
                value['row_ids'] = {table: [[old, new] for old, new in mapping.items()] for table, mapping in maps.items() if table in BY_NAME}
            result[extension['plugin_id']] = value
        return result

    def capture(self, conn, project_id, snapshot_directory, *, project_root,
                recipes, effective_prompt=None, attachment_root=None,
                include_chat=False, include_ai_history=False, extensions=(),
                extension_contexts=(), native_source=None):
        """Freeze DB, recipes and exact project bytes while caller holds its lock.

        conn must already be in a read/write transaction (or be a private SQLite
        backup). No independent connection is opened, so all sections share it.
        recipes may be a mapping or a callable returning a mapping; the latter is
        checked again before capture returns to detect concurrent recipe changes.
        """
        if not conn.in_transaction:
            raise PackageError('invalid', 'Project capture requires one SQLite snapshot transaction')
        if type(include_chat) is not bool or type(include_ai_history) is not bool:
            raise PackageError('invalid', 'Package options must be boolean')
        record = conn.execute('SELECT id,folder,metadata,created_at FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone()
        if record is None:
            raise PackageError('not_found', 'Project not found')
        record = dict(record)
        original_metadata = strict_json(record['metadata'].encode())
        if bool(original_metadata.get('_game_assets_import')) != (native_source is not None):
            raise PackageError('invalid', 'Native project requires its complete portable baseline')
        metadata = portable_metadata(strict_json(record['metadata'].encode()), effective_prompt)
        if metadata['folder'] != record['folder']:
            raise PackageError('invalid', 'Project metadata folder mismatch')
        root = Path(project_root)
        if not root.is_dir() or root.is_symlink() or hasattr(root, 'is_junction') and root.is_junction():
            raise PackageError('not_found', 'Project source directory is missing or linked')
        directory = Path(snapshot_directory)
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            raise PackageError('conflict', 'Package snapshot directory must be empty')
        attachments = Path(attachment_root) if attachment_root is not None else root / 'attachments'
        before = tree_snapshot(root)
        attachment_before = tree_snapshot(attachments) if attachments.is_dir() else {}
        recipe_source = recipes() if callable(recipes) else recipes
        recipe_source = deepcopy(recipe_source)
        if not isinstance(recipe_source, dict):
            raise PackageError('invalid', 'Recipe definitions must be a mapping')
        sections, files, participants = {}, {}, {}
        from scriptneko.adapters.persistence import package_people as people
        have_people = table_exists(conn, 'package_people')
        user_cache = {}
        row_bytes, row_count, blob_bytes = 0, 0, 0

        def participant(table, row, field, historic=None):
            person = historic
            if person is None and have_people and table in people.ATTRIBUTABLE_FIELDS:
                person = people.export_person(conn, table, row[people.ROW_KEYS[table]], field)
            if person:
                key = 'person:' + person['id']
                participants[key] = dict(id=key, label=person['label'], source_identity=person['source_identity'])
                return key
            identity = row[field]
            if identity is None:
                return None
            if identity not in user_cache:
                user = conn.execute('SELECT username FROM translator_users WHERE id=?', (identity,)).fetchone()
                if user is None:
                    raise PackageError('invalid', 'Project references a missing account')
                user_cache[identity] = user[0]
            key = 'user:' + str(identity)
            participants[key] = dict(id=key, label=user_cache[identity], source_identity=key)
            return key

        for spec in SECTIONS:
            if spec.table in CHAT and not include_chat:
                continue
            fields = ','.join(spec.fields)
            rows = []
            cursor = conn.execute('SELECT ' + fields + ' FROM ' + spec.table + ' WHERE ' + spec.scope + ' ORDER BY ' + ','.join(spec.key), (project_id,) * spec.scope.count('?'))
            for stored_row in cursor:
                row = dict(stored_row)
                for name in spec.json_fields:
                    if row[name] is not None:
                        row[name] = strict_json(row[name].encode(), maximum=self.limits.max_json_line_bytes, depth=self.limits.max_depth)
                if spec.table == 'ai_team_runs':
                    row['snapshot'] = team_portability.portable_snapshot(row['snapshot'],workflow=graphic_workflow_portability.is_workflow(row))
                elif spec.table == 'ai_team_attempts' and row['role'] in graphic_workflow_portability.ROLES:
                    row['request']=graphic_workflow_portability.portable_request(row['request'],conn,project_id)
                elif spec.table == graphic_workflow_portability.TABLE:
                    row=graphic_workflow_portability.portable_checkpoint(row,conn,project_id)
                elif spec.table in {'ai_team_proposals','ai_team_graphic_proposals'}:
                    row['execution'] = team_portability.portable_execution(row['execution'],conn,project_id)
                if spec.table == 'project_graphic_activity' and row['action'] == 'task_linked':
                    task_id = row['changes'].get('task_id')
                    if task_id is not None and not conn.execute('SELECT 1 FROM translator_tasks WHERE id=? AND project_id=?', (task_id,project_id)).fetchone():
                        row['changes']['task_id'] = None
                        row['changes']['task_deleted'] = True
                if spec.table == 'project_graphic_activity' and row['action'] in {'comment_added','comment_edited','task_linked'}:
                    comment_id = row['changes'].get('comment_id')
                    if comment_id is not None and not conn.execute('SELECT 1 FROM project_graphic_comments WHERE id=?', (comment_id,)).fetchone():
                        row['changes']['comment_id'] = None
                for name in spec.actors:
                    row[name] = participant(spec.table, row, name)
                if spec.table in {'task_activity', 'project_graphic_activity'} and isinstance(row['changes'], dict):
                    changes = row['changes'].get('assigned_to')
                    if isinstance(changes, dict):
                        for side in ('before', 'after'):
                            identity = changes.get(side)
                            if identity is None:
                                continue
                            if isinstance(identity, dict) and set(identity) == {'participant', 'label'}:
                                if not isinstance(identity['participant'], str) or not identity['participant'].startswith('person:'):
                                    raise PackageError('invalid', 'Unsupported historical assignee reference')
                                person = conn.execute('SELECT id,label,source_identity,mapped_user_id FROM package_people WHERE project_id=? AND id=?', (project_id, identity['participant'][7:])).fetchone()
                                if person is None:
                                    raise PackageError('invalid', 'Historical assignee participant is missing')
                                key = participant('activity_assignee', {}, 'user_id', dict(person))
                            elif type(identity) is int:
                                key = participant('activity_assignee', {'user_id': identity}, 'user_id')
                            else:
                                raise PackageError('invalid', 'Unsupported historical assignee identity')
                            changes[side] = dict(participant=key, label=participants[key]['label'])
                for name in spec.blob_fields:
                    if row[name] is not None:
                        raw = bytes(row[name])
                        asset = 'assets/' + sha256(raw).hexdigest() + '.bin'
                        if asset not in files:
                            write_member(directory, asset, raw, files, 'blob')
                            blob_bytes += len(raw)
                        row[name] = {'asset': asset}
                line_size = len(json_bytes(row))
                row_bytes += line_size
                row_count += 1
                if line_size > self.limits.max_json_line_bytes or row_bytes > self.limits.max_data_bytes or row_bytes + blob_bytes > self.limits.max_bytes or row_count > self.limits.max_rows:
                    raise PackageError('too_large', 'Project records exceed package limits')
                rows.append(row)
            sections[spec.table] = rows
        if have_people:
            votes = people.portable_poll_votes(conn, [row['id'] for row in sections['translator_tasks']])
            for vote in votes:
                sections['task_poll_votes'].append(dict(task_id=vote['task_id'], option_id=vote['option_id'],
                    updated_at=vote['updated_at'], user_id=participant('task_poll_votes', {}, 'user_id', vote['participant'])))

        needed = _needed_recipes(metadata, sections)
        definitions = {}
        from scriptneko.formats.recipes import validate_recipe
        for name in sorted(needed):
            if name not in recipe_source:
                raise PackageError('not_found', 'Missing recipe definition: ' + str(name))
            recipe = deepcopy(recipe_source[name])
            try:
                recipe = validate_recipe(recipe)
            except ValueError as error:
                raise PackageError('invalid', 'Invalid recipe definition: ' + str(name)) from error
            if recipe.get('name') != name:
                raise PackageError('invalid', 'Recipe name differs from its definition')
            definitions[name] = recipe
        section_index = {}
        for name, rows in sections.items():
            path = 'data/' + name + '.jsonl'
            self._write_jsonl(directory, path, rows, files)
            section_index[name] = dict(path=path, rows=len(rows))
        write_member(directory, 'data/project.json', json_bytes(metadata, pretty=True), files)
        write_member(directory, 'data/recipes.json', json_bytes(definitions, pretty=True), files)
        extension_data = self._extensions(extensions)
        write_member(directory, 'data/extensions.json', json_bytes(extension_data, pretty=True), files)
        contexts = self._extension_contexts(extension_contexts, extension_data, project_id)
        write_member(directory, 'data/extension-contexts.json', json_bytes(contexts, pretty=True), files)
        history = self._ai_history(conn, project_id, sections, participant) if include_ai_history else []
        write_member(directory, 'data/participants.json', json_bytes(list(participants.values()), pretty=True), files)
        self._write_jsonl(directory, 'data/ai-history.jsonl', history, files)

        project_files = self._source_files(before)
        if sum(before[key][1] for key in project_files) + sum(item['size'] for item in files.values()) > self.limits.max_bytes:
            raise PackageError('too_large', 'Project files exceed package limits')
        for row in sections['documents']:
            if row['file_key'] not in project_files:
                raise PackageError('not_found', 'Source document is missing: ' + row['file_key'])
        for relative in project_files:
            expected = before[relative]
            with within(root, relative).open('rb') as stream:
                write_stream_member(directory, 'project/' + relative, stream, files,
                    size=expected[1], digest=expected[2], limits=self.limits, kind='project', relative_path=relative)
        native_portability.capture(native_source, directory, files, sections, self.limits, metadata=metadata)
        for row in sections['translator_editor_attachments']:
            if len(components(row['filename'])) != 1:
                raise PackageError('invalid', 'Invalid editor attachment filename')
            path = within(attachments, str(row['entry_id']), row['filename'])
            if not path.is_file():
                raise PackageError('not_found', 'Editor attachment is missing: ' + row['filename'])
            from scriptneko.services.attachment_limits import MAX_FILE_BYTES
            with path.open('rb') as stream:
                raw = stream.read(MAX_FILE_BYTES + 1)
            if not 0 < len(raw) <= MAX_FILE_BYTES:
                raise PackageError('too_large', 'Editor attachment exceeds file limits')
            stored_size = conn.execute('SELECT size FROM translator_editor_attachments WHERE id=?', (row['id'],)).fetchone()[0]
            if stored_size is not None and stored_size != len(raw):
                raise PackageError('conflict', 'Editor attachment size changed')
            write_member(directory, 'attachments/' + str(row['entry_id']) + '/' + row['filename'], raw, files,
                         'attachment', entry_id=row['entry_id'], relative_path=row['filename'])
        if tree_snapshot(root) != before:
            raise PackageError('conflict', 'Project files changed during export')
        if (tree_snapshot(attachments) if attachments.is_dir() else {}) != attachment_before:
            raise PackageError('conflict', 'Editor attachments changed during export')
        if callable(recipes) and recipe_source != recipes():
            raise PackageError('conflict', 'Recipe definitions changed during export')
        version = conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]
        manifest = dict(format='scriptneko-project', version=FORMAT_VERSION,
                        created_at=datetime.now(timezone.utc).isoformat(),
                        source=dict(project_id=project_id, folder=record['folder'], created_at=record['created_at'], schema_version=version),
                        options=dict(chat=include_chat, ai_history=include_ai_history),
                        sections=section_index, ai_history_rows=len(history), files=files,
                        counts={name: len(rows) for name, rows in sections.items()} | dict(
                            ai_history=len(history), project_files=len(project_files),
                            editor_attachment_files=len(sections['translator_editor_attachments'])))
        write_member(directory, 'manifest.json', json_bytes(manifest, pretty=True), {})
        self._capture_limits(directory, manifest)
        return CapturedPackage(directory, manifest)

    def _write_jsonl(self, directory, path, rows, files):
        target = within(directory, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest, size = sha256(), 0
        used = sum(item['size'] for item in files.values())
        data_used = sum(item['size'] for item in files.values() if item['kind'] == 'data')
        with target.open('xb') as stream:
            for row in rows:
                raw = json_bytes(row)
                size += len(raw)
                if len(raw) > self.limits.max_json_line_bytes or used + size > self.limits.max_bytes or data_used + size > self.limits.max_data_bytes:
                    raise PackageError('too_large', 'Project JSONL exceeds package limits')
                digest.update(raw)
                stream.write(raw)
        files[path] = dict(size=size, sha256=digest.hexdigest(), kind='data')

    @staticmethod
    def _source_files(snapshot):
        result = []
        for relative, value in snapshot.items():
            if value[0] != 'file':
                continue
            parts = relative.split('/')
            lower = [part.casefold() for part in parts]
            if lower[0] in EXCLUDED_DIRS or lower[-1] in EXCLUDED_FILES or lower[-1].startswith('glossary.') and lower[-1].endswith('.csv'):
                continue
            if any(part.startswith('.scriptneko-') for part in lower):
                continue
            if lower[-1].endswith('.done') or lower[0] == 'output' and lower[-1].endswith('.progress'):
                continue
            result.append(relative)
        return result

    def _capture_limits(self, directory, manifest):
        paths = list(manifest['files']) + ['manifest.json']
        names = ZipPaths(self.limits)
        for name in paths:
            names.add(name)
        if len(paths) > self.limits.max_files or sum(within(directory, name).stat().st_size for name in paths) > self.limits.max_bytes:
            raise PackageError('too_large', 'Project package exceeds expanded limits')
        if sum(item['size'] for item in manifest['files'].values() if item['kind'] == 'data') > self.limits.max_data_bytes:
            raise PackageError('too_large', 'Package structured data exceeds aggregate limits')
        if (directory / 'manifest.json').stat().st_size > self.limits.max_manifest_bytes:
            raise PackageError('too_large', 'Package manifest exceeds limits')
        if sum(section['rows'] for section in manifest['sections'].values()) + manifest['ai_history_rows'] > self.limits.max_rows:
            raise PackageError('too_large', 'Project package exceeds row limits')

    def pack(self, snapshot, destination):
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + '.' + uuid4().hex + '.part')
        try:
            self._capture_limits(snapshot.directory, snapshot.manifest)
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name in ['manifest.json', *sorted(snapshot.manifest['files'])]:
                    source = within(snapshot.directory, name)
                    if name != 'manifest.json':
                        descriptor = snapshot.manifest['files'][name]
                        if source.stat().st_size != descriptor['size'] or file_digest(source) != descriptor['sha256']:
                            raise PackageError('conflict', 'Captured package changed before compression')
                    archive.write(source, name)
            # The same parser/limits govern every package produced by this host.
            validated = self.preview(temporary)
            temporary.replace(destination)
            return ExportedPackage(destination, validated.digest, validated.manifest)
        finally:
            temporary.unlink(missing_ok=True)

    def export(self, conn, project_id, destination, **options):
        with tempfile.TemporaryDirectory(prefix='scriptneko-package-') as temporary:
            return self.pack(self.capture(conn, project_id, Path(temporary), **options), destination)

    def _ai_history(self, conn, project_id, sections, participant):
        if table_exists(conn, 'package_ai_history'):
            retained = [strict_json(row[0].encode()) for row in conn.execute('SELECT payload FROM package_ai_history WHERE project_id=? ORDER BY position', (project_id,))]
        else:
            retained = []
        for row in retained:
            identity = row.get('participant')
            if identity is None:
                continue
            if not isinstance(identity, str) or not identity.startswith('person:'):
                raise PackageError('invalid', 'Retained AI history participant is invalid')
            person = conn.execute('SELECT id,label,source_identity,mapped_user_id FROM package_people WHERE project_id=? AND id=?', (project_id, identity[7:])).fetchone()
            if person is None:
                raise PackageError('invalid', 'Retained AI history participant is missing')
            row['participant'] = participant('ai_history', {}, 'user_id', dict(person))
        # Select SDK request evidence explicitly. Transport settings, receipts,
        # revision baselines and arbitrary provider/job snapshots stay local.
        for job in conn.execute("SELECT id,file_key,provider,state,created_at,updated_at,error_code,actor_id,json_extract(snapshot,'$.settings.model') AS model FROM translation_jobs WHERE project_id=? AND state IN ('completed','cancelled','failed') ORDER BY created_at,id", (project_id,)):
            job = dict(job)
            model = job.pop('model')
            model = model if isinstance(model, str) else None
            actor = participant('ai_history', {'user_id': job.pop('actor_id')}, 'user_id')
            attempts = []
            for stored in conn.execute('''SELECT b.position,n.number AS batch_number,json_extract(b.snapshot,'$.request') AS request,
                json_extract(b.snapshot,'$.rows') AS rows,json_extract(b.snapshot,'$.units') AS units,b.result,
                a.number,a.state,a.started_at,a.finished_at,a.error_code,a.response_text,a.response_tokens,
                a.number=(SELECT MAX(previous.number) FROM translation_attempts previous WHERE previous.batch_id=b.id) AS latest_attempt
                FROM translation_batches b JOIN translation_attempts a ON a.batch_id=b.id LEFT JOIN translation_batch_numbers n ON n.batch_id=b.id
                WHERE b.job_id=? ORDER BY b.position,a.number''', (job.pop('id'),)):
                attempt = dict(stored)
                evidence = {}
                for key in ('request', 'rows', 'units'):
                    raw = attempt.pop(key)
                    evidence[key] = strict_json(raw.encode(), maximum=self.limits.max_json_line_bytes, depth=self.limits.max_depth) if raw is not None else None
                result = attempt.pop('result')
                latest = attempt.pop('latest_attempt')
                # The durable parsed result belongs to the batch's latest
                # attempt. Older raw responses remain exact evidence; never
                # assign a later retry's translated targets to an earlier one.
                result = strict_json(result.encode(), maximum=self.limits.max_json_line_bytes, depth=self.limits.max_depth) if result is not None and latest else None
                request = evidence['request']
                attempt['sent'] = None
                if isinstance(request, dict):
                    attempt['sent'] = {name: request.get(name) for name in ('system', 'user', 'source_locale', 'target_locale', 'timeout')}
                    attempt['sent'].update(model=model, surface=request.get('surface', 'translator'))
                attempt['rows'] = None
                if evidence['rows'] is None and isinstance(evidence['units'], list) and isinstance(request, dict):
                    # Older snapshots froze SDK units before labelled rows were
                    # introduced. Recover literal sent source and original
                    # speaker only; current character configuration is unrelated.
                    from scriptneko.domain.translation import request_sources
                    try:
                        sources = request_sources(request['user'])
                        evidence['rows'] = [dict(unit_id=str(unit[0]), speaker=unit[3],
                            character_name=None, source=sources[str(unit[0])]) for unit in evidence['units']
                            if isinstance(unit, list) and len(unit) == 4 and type(unit[0]) in (str, int)]
                        if len(evidence['rows']) != len(evidence['units']):
                            raise ValueError()
                    except (ValueError, KeyError, TypeError) as error:
                        raise PackageError('invalid', 'Frozen AI unit evidence is invalid') from error
                if isinstance(evidence['rows'], list):
                    attempt['rows'] = [dict(unit_id=row.get('unit_id'), speaker=row.get('speaker'),
                        character_name=row.get('character_name'), source=row.get('source'),
                        target=result.get(row.get('unit_id')) if isinstance(result, dict) and attempt['state'] == 'received' else None)
                        for row in evidence['rows'] if isinstance(row, dict)]
                    if len(attempt['rows']) != len(evidence['rows']):
                        raise PackageError('invalid', 'Frozen AI dialogue row is invalid')
                attempts.append(attempt)
            retained.append(dict(version=1, job=job, participant=actor, attempts=attempts))
        return retained

    def preview(self, archive_path):
        path = Path(archive_path)
        try:
            if path.stat().st_size > self.limits.max_compressed_bytes:
                raise PackageError('too_large', 'Compressed package exceeds limits')
            preflight_zip(path, self.limits)
            original_digest = file_digest(path)
            with zipfile.ZipFile(path) as archive:
                inventory = zip_inventory(archive, path, self.limits)
                if 'manifest.json' not in inventory:
                    raise PackageError('invalid', 'Portable project manifest is missing')
                info = inventory['manifest.json']
                if info.file_size > self.limits.max_manifest_bytes:
                    raise PackageError('too_large', 'Package manifest exceeds limits')
                manifest = strict_json(archive.read(info), maximum=self.limits.max_manifest_bytes, depth=self.limits.max_depth)
                self._manifest(manifest, inventory)
                data = {}
                for name, descriptor in manifest['files'].items():
                    raw = read_checked(archive, inventory[name], descriptor, capture=descriptor['kind'] == 'data')
                    if descriptor['kind'] == 'data':
                        data[name] = raw
                metadata = strict_json(data['data/project.json'], maximum=self.limits.max_bytes)
                metadata = team_portability.upgrade_archived_metadata(metadata, manifest['source']['schema_version'])
                metadata = graphic_workflow_portability.upgrade_archived_metadata(metadata, manifest['source']['schema_version'])
                validate_metadata(metadata)
                if metadata['folder'] != manifest['source']['folder']:
                    raise PackageError('invalid', 'Project folder differs from manifest')
                participants = strict_json(data['data/participants.json'], maximum=self.limits.max_bytes)
                self._participants(participants)
                recipes = strict_json(data['data/recipes.json'], maximum=self.limits.max_bytes)
                extensions = self._extensions(strict_json(data['data/extensions.json'], maximum=self.limits.max_bytes))
                native = strict_json(data[native_portability.DATA_PATH], maximum=64 * 1024**2)
                contexts = self._extension_contexts(strict_json(data['data/extension-contexts.json'], maximum=self.limits.max_bytes), extensions, manifest['source']['project_id'])
                sections = {}
                count = 0
                for name, descriptor in manifest['sections'].items():
                    raw = data[descriptor['path']]
                    if raw and not raw.endswith(b'\n'):
                        raise PackageError('invalid', 'JSONL section must end with a newline')
                    rows = []
                    for line in raw.splitlines():
                        if not line.strip():
                            raise PackageError('invalid', 'Empty JSONL record')
                        rows.append(strict_json(line, maximum=self.limits.max_json_line_bytes, depth=self.limits.max_depth))
                    count += len(rows)
                    if len(rows) != descriptor['rows'] or count > self.limits.max_rows:
                        raise PackageError('invalid', 'Package row count mismatch')
                    sections[name] = rows
                # Archived schema 44–49 predates AI-team content. The
                # explicit schema introduction boundary supplies empty sections.
                for spec in SECTIONS:
                    if spec.introduced_version > manifest['source']['schema_version']:
                        sections[spec.table] = []
                team_portability.upgrade_archived_sections(sections, manifest['source']['schema_version'])
                graphic_workflow_portability.upgrade_archived_sections(sections, manifest['source']['schema_version'])
                history = [strict_json(line, maximum=self.limits.max_json_line_bytes) for line in data['data/ai-history.jsonl'].splitlines()]
                if data['data/ai-history.jsonl'] and not data['data/ai-history.jsonl'].endswith(b'\n'):
                    raise PackageError('invalid', 'AI history JSONL must end with a newline')
                if len(history) != manifest['ai_history_rows'] or count + len(history) > self.limits.max_rows:
                    raise PackageError('invalid', 'AI history row count mismatch')
                if manifest['source']['schema_version'] < 61:
                    from .recipe_mappings import adopt_sections
                    adopt_sections(recipes, sections)
                self._validate_rows(manifest, metadata, participants, recipes, sections, history)
                native_portability.validate(native, manifest['files'], sections, metadata=metadata,
                                            max_bytes=self.limits.max_bytes)
                self._validate_images(archive, manifest, sections)
                digest = file_digest(path)
                if digest != original_digest:
                    raise PackageError('conflict', 'Project package changed during validation')
                return ValidatedPackage(path, digest, manifest, metadata, participants, recipes, extensions, sections, history, contexts, native)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error, UnicodeError) as error:
            raise PackageError('invalid', 'Invalid or unsupported project package') from error
        except OSError as error:
            raise PackageError('unavailable', 'Project package storage unavailable') from error
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            if isinstance(error, PackageError):
                raise
            raise PackageError('invalid', 'Invalid project package records') from error

    @staticmethod
    def _validate_images(archive, manifest, sections):
        """Imported images cross the same decoder boundary as multipart uploads."""
        from scriptneko.adapters.image_validation import validate_upload
        from scriptneko.services.edits import EditError
        from scriptneko.services.attachment_limits import MAX_FILE_BYTES
        from scriptneko.services.project_covers import MAX_BYTES
        image_assets = {}
        for row in sections['translator_editor_attachments']:
            asset = 'attachments/' + str(row['entry_id']) + '/' + row['filename']
            image_assets[asset] = (MAX_FILE_BYTES, set())
        for name in ('project_covers', 'character_portraits', 'task_attachments'):
            for row in sections[name]:
                mime = row['media_type'] if name == 'task_attachments' else row['mime']
                if row['content'] is not None and mime is not None:
                    asset = row['content']['asset']
                    maximum, declared = image_assets.setdefault(asset, (MAX_FILE_BYTES if name == 'task_attachments' else MAX_BYTES, set()))
                    declared.add(mime)
        from scriptneko.domain.project_graphics import MAX_FILE_BYTES as MAX_GRAPHIC_BYTES
        graphic_dimensions = {}
        for row in sections.get('project_graphic_blobs', []):
            asset = row['content']['asset']
            maximum, declared = image_assets.setdefault(asset, (MAX_GRAPHIC_BYTES, set()))
            declared.add(row['mime'])
            graphic_dimensions.setdefault(asset, set()).add((row['width'], row['height']))
        for asset, (maximum, declared) in image_assets.items():
            if not 0 < manifest['files'][asset]['size'] <= maximum:
                raise PackageError('too_large', 'Imported image exceeds live upload limits')
            raw = read_checked(archive, archive.getinfo(asset), manifest['files'][asset], maximum=maximum)
            try:
                mime = validate_upload(raw)
                if any(mime != expected for expected in declared):
                    raise PackageError('invalid', 'Imported image does not match its MIME declaration')
                if asset in graphic_dimensions:
                    from io import BytesIO
                    from PIL import Image
                    from scriptneko.adapters.image_validation import decoder_slot
                    with decoder_slot(), Image.open(BytesIO(raw), formats=('PNG', 'JPEG')) as image:
                        if getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1:
                            raise PackageError('invalid', 'Animated PNG is not a localization asset')
                        if graphic_dimensions[asset] != {image.size}:
                            raise PackageError('invalid', 'Imported graphic dimensions do not match')
            except EditError as error:
                raise PackageError(error.code, str(error)) from error

    def _manifest(self, value, inventory):
        if not isinstance(value, dict) or set(value) != {'format', 'version', 'created_at', 'source', 'options', 'sections', 'ai_history_rows', 'files', 'counts'} or value['format'] != 'scriptneko-project' or type(value['version']) is not int or value['version'] != FORMAT_VERSION:
            raise PackageError('invalid', 'Unsupported portable project format/version')
        source = value['source']
        if not isinstance(source, dict) or set(source) != {'project_id', 'folder', 'created_at', 'schema_version'} or any(not isinstance(source[key], str) or not source[key] for key in ('project_id', 'folder', 'created_at')) or type(source['schema_version']) is not int or source['schema_version'] < 44:
            raise PackageError('invalid', 'Invalid source project identity')
        if len(components(source['folder'])) != 1 or not isinstance(value['created_at'], str):
            raise PackageError('invalid', 'Invalid source folder')
        options = value['options']
        if not isinstance(options, dict) or set(options) != {'chat', 'ai_history'} or any(type(item) is not bool for item in options.values()):
            raise PackageError('invalid', 'Invalid package options')
        sections = value['sections']
        required = {spec.table for spec in SECTIONS
                    if spec.introduced_version <= source['schema_version']
                    and (options['chat'] or spec.table not in CHAT)}
        if not isinstance(sections, dict) or set(sections) != required:
            raise PackageError('invalid', 'Missing or unknown project section')
        for name, item in sections.items():
            if not isinstance(item, dict) or set(item) != {'path', 'rows'} or item['path'] != 'data/' + name + '.jsonl' or type(item['rows']) is not int or item['rows'] < 0:
                raise PackageError('invalid', 'Invalid project section descriptor')
        if type(value['ai_history_rows']) is not int or value['ai_history_rows'] < 0 or not options['ai_history'] and value['ai_history_rows']:
            raise PackageError('invalid', 'Invalid AI history descriptor')
        files = value['files']
        if not isinstance(files, dict) or set(inventory) != {'manifest.json', *files}:
            raise PackageError('invalid', 'Package contains missing or undeclared files')
        fixed = {'data/project.json', 'data/participants.json', 'data/recipes.json', 'data/extensions.json', 'data/extension-contexts.json', 'data/ai-history.jsonl', native_portability.DATA_PATH}
        expected_data = fixed | {item['path'] for item in sections.values()}
        actual_data = set()
        for name, item in files.items():
            safe_path(name)
            if not isinstance(item, dict) or item.get('kind') not in {'data', 'blob', 'project', 'attachment', 'native'}:
                raise PackageError('invalid', 'Unknown package file kind')
            keys = {'kind', 'size', 'sha256'}
            if item['kind'] in {'project', 'attachment'}:
                keys.add('relative_path')
                safe_path(item.get('relative_path'))
            if item['kind'] == 'attachment':
                keys.add('entry_id')
                if type(item.get('entry_id')) is not int or item['entry_id'] <= 0 or len(components(item['relative_path'])) != 1 or name != 'attachments/' + str(item['entry_id']) + '/' + item['relative_path']:
                    raise PackageError('invalid', 'Invalid attachment asset path')
            elif item['kind'] == 'project' and name != 'project/' + item['relative_path']:
                raise PackageError('invalid', 'Invalid project asset path')
            elif item['kind'] == 'project' and not self._source_files({item['relative_path']: ['file', item['size'], item['sha256']]}):
                raise PackageError('invalid', 'Project asset uses a reserved host path')
            elif item['kind'] == 'blob' and not name.startswith('assets/'):
                raise PackageError('invalid', 'Invalid binary asset path')
            elif item['kind'] == 'native' and name != 'native/' + item.get('sha256', '') + '.bin':
                raise PackageError('invalid', 'Invalid native archive asset path')
            if set(item) != keys or type(item.get('size')) is not int or item['size'] < 0 or not isinstance(item.get('sha256'), str) or len(item['sha256']) != 64 or any(char not in '0123456789abcdef' for char in item['sha256']):
                raise PackageError('invalid', 'Invalid package checksum descriptor')
            if item['kind'] == 'data':
                actual_data.add(name)
        if actual_data != expected_data:
            raise PackageError('invalid', 'Missing or unknown package data file')
        if sum(item['size'] for item in files.values() if item['kind'] == 'data') > self.limits.max_data_bytes:
            raise PackageError('too_large', 'Package structured data exceeds aggregate limits')
        counts = {name: item['rows'] for name, item in sections.items()} | dict(
            ai_history=value['ai_history_rows'],
            project_files=sum(item['kind'] == 'project' for item in files.values()),
            editor_attachment_files=sum(item['kind'] == 'attachment' for item in files.values()))
        if not isinstance(value['counts'], dict) or value['counts'] != counts or any(type(item) is not int for item in value['counts'].values()):
            raise PackageError('invalid', 'Package inventory counts do not match its manifest')

    @staticmethod
    def _participants(rows):
        if not isinstance(rows, list):
            raise PackageError('invalid', 'Participants must be an array')
        identities = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {'id', 'label', 'source_identity'} or any(not isinstance(value, str) or not value or len(value) > 1024 for value in row.values()) or row['id'] in identities:
                raise PackageError('invalid', 'Invalid or duplicate portable participant')
            identities.add(row['id'])

    def _validate_rows(self, manifest, metadata, participants, recipes, sections, history):
        participant_ids = {row['id'] for row in participants}
        identities = {}
        blobs = set()
        for name, rows in sections.items():
            spec = BY_NAME[name]
            keys = set()
            for row in rows:
                if not isinstance(row, dict) or set(row) != set(spec.fields):
                    raise PackageError('invalid', 'Unexpected fields in section: ' + name)
                for key, datatype in spec.fields.items():
                    value = row[key]
                    if value is None and datatype.endswith('?'):
                        continue
                    kind = datatype[0]
                    valid = ((kind in ('s', 'a') and isinstance(value, str)) or
                             (kind == 'i' and type(value) is int and -(1 << 63) <= value < (1 << 63)) or
                             (kind == 'n' and type(value) in (int, float)) or
                             (kind == 'j' and value is not None) or
                             (kind == 'b' and isinstance(value, dict) and set(value) == {'asset'} and value.get('asset') in manifest['files'] and manifest['files'][value['asset']]['kind'] == 'blob'))
                    if not valid or kind == 'a' and value not in participant_ids:
                        raise PackageError('invalid', 'Invalid field ' + name + '.' + key)
                    if kind == 'b':
                        blobs.add(value['asset'])
                identity = tuple(row[key] for key in spec.key)
                if identity in keys:
                    raise PackageError('invalid', 'Duplicate section identity: ' + name)
                keys.add(identity)
                if 'id' in row and (not row['id'] or type(row['id']) is int and row['id'] < 1):
                    raise PackageError('invalid', 'Invalid row identity: ' + name)
            identities[name] = {row['id'] for row in rows} if 'id' in spec.fields else set()
        unique = {
            'translator_editor_entries': ('document_id', 'unit_id'),
            'translator_editor_file_groups': ('group_name',),
            'translator_glossary': ('source_locale', 'target_locale', 'term'),
            'translator_translation_memory': ('source_locale', 'target_locale', 'source_text'),
            'translator_dialogue_files': ('filename',),
            'translator_dialogues': ('dialogue_key',),
            'task_poll_options': ('task_id', 'position'),
        }
        for name, fields in unique.items():
            keys = [tuple(row[field] for field in fields) for row in sections[name]]
            if len(set(keys)) != len(keys):
                raise PackageError('invalid', 'Duplicate natural key: ' + name)
        identities['characters'] = {row['id'] for row in metadata['_configuration']['characters']}
        team_portability.validate_sections(sections, manifest['source'])
        tag_portability.validate_sections(sections, manifest['source'])
        graphic_portability.validate_sections(sections, manifest['source'], manifest['files'])
        source = manifest['source']
        documents = {row['id']: row for row in sections['documents']}
        entries = {row['id']: row for row in sections['translator_editor_entries']}
        groups = {row['id'] for row in sections['translator_editor_file_groups']}
        chat_groups = {row['id'] for row in sections.get('translator_chat_groups', [])}
        tasks = {row['id']: row for row in sections['translator_tasks']}
        comments = {row['id']: row for row in sections['translator_task_comments']}
        polls = {row['task_id'] for row in sections['task_polls']}
        options = {row['id']: row for row in sections['task_poll_options']}
        file_paths = set()
        for row in documents.values():
            safe_path(row['file_key'])
            folded = folded_path(row['file_key'])
            if folded in file_paths:
                raise PackageError('invalid', 'Ambiguous document file path')
            file_paths.add(folded)
            if 'project/' + row['file_key'] not in manifest['files']:
                raise PackageError('invalid', 'Source document bytes are missing')
        for name, rows in sections.items():
            for row in rows:
                if 'project_id' in row and row['project_id'] != source['project_id'] or 'project_folder' in row and row['project_folder'] != source['folder']:
                    raise PackageError('invalid', 'Cross-project package record')
                for field, target in relations_for(name).items():
                    if field in row and row[field] is not None and row[field] not in identities.get(target, set()):
                        raise PackageError('invalid', 'Unresolved package relation: ' + name + '.' + field)
                if 'group_id' in row and row['group_id'] not in (chat_groups if name.startswith('translator_chat_') else groups):
                    raise PackageError('invalid', 'Unresolved file/chat group')
                if row.get('entry_id') is not None and row.get('document_id') is not None and entries[row['entry_id']]['document_id'] != row['document_id']:
                    raise PackageError('invalid', 'Entry/document relationship mismatch')
                for field in ('revision', 'version', 'position', 'size', 'progress'):
                    if row.get(field) is not None and row[field] < 0:
                        raise PackageError('invalid', 'Negative project count/revision')
                if name == 'translator_comments':
                    if row['kind'] == 'editor':
                        valid = row['entry_id'] is not None and row['document_id'] is None and row['unit_id'] is None
                    else:
                        valid = row['kind'] == 'review' and row['entry_id'] is None and row['document_id'] is not None and row['unit_id'] is not None
                    if not valid:
                        raise PackageError('invalid', 'Invalid comment target')
                if name == 'translator_tasks':
                    if row['status'] not in {'todo', 'in_progress', 'resolved'} or row['priority'] not in {'low', 'normal', 'high', 'urgent'} or row['kind'] not in {'task', 'poll'} or row['assign_everyone'] not in (0, 1) or not 0 <= row['progress'] <= 100 or not isinstance(row['labels'], list) or not isinstance(row['checklist'], list):
                        raise PackageError('invalid', 'Invalid task workspace record')
                    self._context_snapshot(row, source, documents, entries)
                    from scriptneko.services.tasks import workspace_values
                    try:
                        workspace_values({key: row[key] for key in ('priority', 'due_date', 'labels', 'progress', 'checklist')})
                    except ValueError as error:
                        raise PackageError('invalid', 'Invalid task workspace metadata') from error
                    if (row['kind'] == 'poll') != (row['id'] in polls):
                        raise PackageError('invalid', 'Task poll kind/state mismatch')
                if name == 'task_polls' and (row['closed'] not in (0, 1) or tasks[row['task_id']]['kind'] != 'poll'):
                    raise PackageError('invalid', 'Invalid poll state')
                if name in {'task_poll_options', 'task_poll_votes'} and row['task_id'] not in polls:
                    raise PackageError('invalid', 'Poll child lacks a poll')
                if name == 'task_poll_options' and (not 0 <= row['position'] <= 9 or not 1 <= len(row['text']) <= 200):
                    raise PackageError('invalid', 'Invalid poll option')
                if name == 'task_poll_votes' and options[row['option_id']]['task_id'] != row['task_id']:
                    raise PackageError('invalid', 'Poll vote/option relationship mismatch')
                if name == 'task_activity' and row['action'] not in {'created', 'updated', 'replied'}:
                    raise PackageError('invalid', 'Invalid task activity')
                if name == 'task_activity':
                    self._activity_changes(row['changes'], participant_ids)
                if name == 'project_graphic_activity' and 'assigned_to' in row['changes']:
                    self._activity_changes({'assigned_to': row['changes']['assigned_to']}, participant_ids)
                if name in {'task_attachments', 'task_post_reactions'} and row['comment_id'] is not None and comments[row['comment_id']]['task_id'] != row['task_id']:
                    raise PackageError('invalid', 'Task post belongs to another task')
                if name == 'task_post_reactions':
                    from scriptneko.services.tasks import REACTIONS
                    if row['reaction'] not in REACTIONS or not 1 <= len(row['username']) <= 1024:
                        raise PackageError('invalid', 'Invalid task reaction')
                if name == 'task_attachments' and row['media_type'] not in {None, 'image/png', 'image/jpeg', 'image/webp', 'image/gif'}:
                    raise PackageError('invalid', 'Invalid task attachment media type')
                if name == 'task_attachments' and row['media_type'] is not None:
                    expected = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                                '.webp': 'image/webp', '.gif': 'image/gif'}.get(PurePosixPath(row['filename']).suffix.lower())
                    if expected != row['media_type']:
                        raise PackageError('invalid', 'Inline task image extension does not match its media type')
                if name == 'document_baselines':
                    self._baseline_snapshot(row, entries)
                if name == 'translator_editor_file_status' and row['status'] is not None and row['status'] not in {'complete', 'incomplete'}:
                    raise PackageError('invalid', 'Invalid file workflow status')
                if name == 'translator_dialogue_files' and (row['status'] is not None and row['status'] not in {'complete', 'incomplete'} or row['role'] is not None and row['role'] not in {'source', 'target'}):
                    raise PackageError('invalid', 'Invalid retained dialogue file state')
                if name in {'project_covers', 'character_portraits', 'task_attachments'}:
                    asset = manifest['files'][row['content']['asset']] if row['content'] else None
                    if row.get('version', 1) < 1 or asset and (asset['size'] < 1 or asset['size'] > (8 * 1024 * 1024 if name == 'task_attachments' else 5 * 1024 * 1024)):
                        raise PackageError('invalid', 'Invalid project asset size/version')
                    expected = row['sha256'] if name == 'task_attachments' else row['digest']
                    if asset and asset['sha256'] != expected or name == 'task_attachments' and asset['size'] != row['size']:
                        raise PackageError('invalid', 'Binary asset content does not match its record')
                    if name != 'task_attachments' and ((asset is None) != (row['mime'] is None and row['digest'] is None) or asset and row['mime'] not in {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}):
                        raise PackageError('invalid', 'Invalid image asset metadata')
        expected_attachments = {'attachments/' + str(row['entry_id']) + '/' + row['filename'] for row in sections['translator_editor_attachments']}
        actual_attachments = {name for name, item in manifest['files'].items() if item['kind'] == 'attachment'}
        if actual_attachments != expected_attachments or blobs != {name for name, item in manifest['files'].items() if item['kind'] == 'blob'}:
            raise PackageError('invalid', 'Missing or unused attachment/binary asset')
        from scriptneko.services.attachment_limits import validate_inventory
        from scriptneko.services.edits import EditError
        inventory = [(row['entry_id'], manifest['files']['attachments/' + str(row['entry_id']) + '/' + row['filename']]['size'])
                     for row in sections['translator_editor_attachments']]
        inventory += [(None, row['size']) for row in sections['task_attachments']]
        try:
            validate_inventory(inventory, graphics=[row['size'] for row in sections.get('project_graphic_versions', [])
                                                    if row['blob_id'] is not None])
            from scriptneko.services.tasks import MAX_TASK_ATTACHMENTS, MAX_TASK_ATTACHMENT_BYTES
            task_usage = {}
            for row in sections['task_attachments']:
                count, size = task_usage.get(row['task_id'], (0, 0))
                task_usage[row['task_id']] = count + 1, size + row['size']
                if count + 1 > MAX_TASK_ATTACHMENTS or size + row['size'] > MAX_TASK_ATTACHMENT_BYTES:
                    raise EditError('too_large', 'Task attachment capacity exceeded')
        except EditError as error:
            raise PackageError(error.code, str(error)) from error
        from scriptneko.formats.recipes import validate_recipe
        if not isinstance(recipes, dict) or set(recipes) != _needed_recipes(metadata, sections):
            raise PackageError('invalid', 'Missing or extraneous recipe definition')
        for name, recipe in recipes.items():
            try:
                recipes[name] = validate_recipe(recipe)
            except ValueError as error:
                raise PackageError('invalid', 'Invalid packaged recipe') from error
            if recipe['name'] != name:
                raise PackageError('invalid', 'Recipe definition name mismatch')
        for row in history:
            if not isinstance(row, dict) or set(row) != {'version', 'job', 'participant', 'attempts'} or type(row['version']) is not int or row['version'] != 1 or row['participant'] is not None and row['participant'] not in participant_ids or not isinstance(row['job'], dict) or set(row['job']) != {'file_key', 'provider', 'state', 'created_at', 'updated_at', 'error_code'} or row['job']['state'] not in {'completed', 'cancelled', 'failed'} or not isinstance(row['attempts'], list):
                raise PackageError('invalid', 'Invalid inert AI history')
            for attempt in row['attempts']:
                if not isinstance(attempt, dict) or set(attempt) != {'position', 'batch_number', 'number', 'state', 'started_at', 'finished_at', 'error_code', 'response_text', 'response_tokens', 'sent', 'rows'}:
                    raise PackageError('invalid', 'Unexpected AI history fields')
                if any(type(attempt[key]) is not int or attempt[key] < 0 for key in ('position', 'number')) or attempt['state'] not in {'dispatched', 'received', 'failed', 'uncertain'} or type(attempt['started_at']) not in (int, float) or attempt['finished_at'] is not None and type(attempt['finished_at']) not in (int, float) or attempt['response_tokens'] is not None and (type(attempt['response_tokens']) is not int or attempt['response_tokens'] < 0) or any(attempt[key] is not None and not isinstance(attempt[key], str) for key in ('error_code', 'response_text')):
                    raise PackageError('invalid', 'Invalid inert AI attempt values')
                if attempt['batch_number'] is not None and (type(attempt['batch_number']) is not int or attempt['batch_number'] < 1):
                    raise PackageError('invalid', 'Invalid historical AI batch number')
                sent = attempt['sent']
                if sent is not None:
                    if not isinstance(sent, dict) or set(sent) != {'system', 'user', 'source_locale', 'target_locale', 'timeout', 'model', 'surface'} or any(not isinstance(sent[key], str) for key in ('system', 'user', 'source_locale', 'target_locale', 'surface')) or sent['model'] is not None and not isinstance(sent['model'], str) or type(sent['timeout']) not in (int, float) or sent['timeout'] <= 0:
                        raise PackageError('invalid', 'Invalid inert SDK request evidence')
                rows = attempt['rows']
                if rows is not None:
                    if not isinstance(rows, list) or len(rows) > 1000:
                        raise PackageError('invalid', 'Invalid frozen AI dialogue rows')
                    identities = set()
                    for dialogue in rows:
                        if not isinstance(dialogue, dict) or set(dialogue) != {'unit_id', 'speaker', 'character_name', 'source', 'target'} or not isinstance(dialogue['unit_id'], str) or not dialogue['unit_id'] or dialogue['unit_id'] in identities or not isinstance(dialogue['source'], str) or any(dialogue[key] is not None and not isinstance(dialogue[key], str) for key in ('speaker', 'character_name', 'target')):
                            raise PackageError('invalid', 'Invalid frozen AI dialogue row')
                        identities.add(dialogue['unit_id'])
            if any(not isinstance(row['job'][key], str) for key in ('file_key', 'provider')) or any(type(row['job'][key]) not in (int, float) for key in ('created_at', 'updated_at')) or row['job']['error_code'] is not None and not isinstance(row['job']['error_code'], str):
                raise PackageError('invalid', 'Invalid inert AI job values')

    @staticmethod
    def _activity_changes(value, participant_ids):
        if not isinstance(value, dict):
            raise PackageError('invalid', 'Task activity changes must be an object')
        for field, changes in value.items():
            if not isinstance(changes, dict) or changes.keys() - {'before', 'after'}:
                raise PackageError('invalid', 'Unsupported task activity change envelope')
            for item in changes.values():
                if field in {'comment_id', 'entry_id'} and item is not None and (type(item) is not int or item <= 0):
                    raise PackageError('invalid', 'Invalid task activity row reference')
                if field == 'document_id' and item is not None and (not isinstance(item, str) or not item):
                    raise PackageError('invalid', 'Invalid task activity document reference')
                if field == 'assigned_to' and item is not None and (not isinstance(item, dict) or set(item) != {'participant', 'label'} or not isinstance(item.get('participant'), str) or item['participant'] not in participant_ids or not isinstance(item.get('label'), str)):
                    raise PackageError('invalid', 'Invalid task activity participant reference')
                if field == 'attachment' and (not isinstance(item, dict) or set(item) != {'id', 'filename', 'size'} or type(item['id']) is not int or item['id'] < 1 or not isinstance(item['filename'], str) or type(item['size']) is not int or item['size'] < 1):
                    raise PackageError('invalid', 'Invalid task activity attachment reference')

    @staticmethod
    def _baseline_snapshot(row, entries):
        value = row['snapshot']
        required = {'units', 'choices', 'revisions', 'recipe_name'}
        if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - {'package_source_recipe'} or not isinstance(value['units'], list) or not isinstance(value['choices'], dict) or not isinstance(value['revisions'], dict) or not isinstance(value['recipe_name'], str) or not value['recipe_name']:
            raise PackageError('invalid', 'Unsupported document baseline snapshot')
        for identity, revision in value['revisions'].items():
            if not isinstance(identity, str) or not identity.isascii() or not identity.isdecimal() or int(identity) < 1 or str(int(identity)) != identity or type(revision) is not int or revision < 0:
                raise PackageError('invalid', 'Invalid baseline revision identity')
            if int(identity) in entries and entries[int(identity)]['document_id'] != row['document_id']:
                raise PackageError('invalid', 'Baseline revisions belong to another document')
        if any(not isinstance(key, str) or value not in {'keep', 'import'} for key, value in value['choices'].items()):
            raise PackageError('invalid', 'Invalid baseline review choices')
        keys = set()
        for unit in value['units']:
            if not isinstance(unit, dict) or set(unit) != {'key', 'source', 'target', 'speaker', 'gender', 'order'} or not isinstance(unit['key'], str) or unit['key'] in keys or not isinstance(unit['source'], str) or unit['target'] is not None and not isinstance(unit['target'], str) or unit['speaker'] is not None and not isinstance(unit['speaker'], str) or not isinstance(unit['gender'], str) or type(unit['order']) is not int:
                raise PackageError('invalid', 'Invalid baseline source unit')
            keys.add(unit['key'])
        if 'package_source_recipe' in value:
            origin = value['package_source_recipe']
            if not isinstance(origin, dict) or set(origin) != {'name', 'sha256'} or not isinstance(origin['name'], str) or not isinstance(origin['sha256'], str) or len(origin['sha256']) != 64 or any(char not in '0123456789abcdef' for char in origin['sha256']):
                raise PackageError('invalid', 'Invalid source recipe provenance')

    @staticmethod
    def _context_snapshot(row, source, documents, entries):
        value = row['context_snapshot']
        required = {'version', 'project_id', 'folder', 'document_id', 'entry_id', 'file_key', 'unit_id'}
        if not isinstance(value, dict) or set(value) != required or type(value['version']) is not int or value['version'] != 1 or value['project_id'] != source['project_id'] or value['folder'] != source['folder']:
            raise PackageError('invalid', 'Unsupported task context snapshot')
        for key in ('document_id', 'file_key', 'unit_id'):
            if value[key] is not None and not isinstance(value[key], str):
                raise PackageError('invalid', 'Invalid historical task context')
        if value['entry_id'] is not None and (type(value['entry_id']) is not int or not 0 < value['entry_id'] < (1 << 63)):
            raise PackageError('invalid', 'Invalid historical task entry ID')
        if value['file_key']:
            safe_path(value['file_key'])
        if value['document_id'] in documents and value['file_key'] not in (None, '', documents[value['document_id']]['file_key']):
            raise PackageError('invalid', 'Task context document mismatch')
        if value['entry_id'] in entries and value['unit_id'] not in (None, '', entries[value['entry_id']]['unit_id']):
            raise PackageError('invalid', 'Task context entry mismatch')
        for key in ('document_id', 'entry_id'):
            if row[key] is not None and row[key] != value[key]:
                raise PackageError('invalid', 'Task live context differs from its snapshot')

    def apply(self, conn, package, *, project_id, folder, actor_map=None, recipe_map=None, participant_writer=None):
        """Insert a fresh project and its rows into the caller's transaction."""
        from scriptneko.domain.project_graphics import MAX_GLOBAL_BYTES
        incoming_graphics=sum(row['size'] for row in package.sections.get('project_graphic_blobs',[]))
        if incoming_graphics:
            retained=conn.execute('SELECT COALESCE(sum(size),0) FROM project_graphic_blobs').fetchone()[0]
            if retained+incoming_graphics > MAX_GLOBAL_BYTES:
                raise PackageError('too_large','Imported graphics exceed installation storage capacity')
        if not conn.in_transaction:
            raise PackageError('invalid', 'Package apply requires a caller-owned transaction')
        if not isinstance(project_id, str) or not project_id or len(components(folder)) != 1:
            raise PackageError('invalid', 'A new project ID and portable folder are required')
        if conn.execute('SELECT 1 FROM projects WHERE id=? OR storage_key=?', (project_id, folder.casefold())).fetchone():
            raise PackageError('conflict', 'Project identity or folder already exists')
        # Always revalidate the immutable archive before touching the database.
        verified = self.preview(package.path)
        if verified.digest != package.digest:
            raise PackageError('conflict', 'Project package changed after preview')
        package = verified
        actor_map, recipe_map = actor_map or {}, recipe_map or {}
        participants = {row['id']: row for row in package.participants}
        if not isinstance(actor_map, dict) or set(actor_map) - participants.keys():
            raise PackageError('invalid', 'Participant mappings contain unknown identities')
        for value in actor_map.values():
            if value is not None and (type(value) is not int or value < 1 or not conn.execute('SELECT 1 FROM translator_users WHERE id=?', (value,)).fetchone()):
                raise PackageError('invalid', 'Participant mapping requires a local account')
        if not isinstance(recipe_map, dict) or set(recipe_map) - package.recipes.keys() or any(not isinstance(value, str) or not value.strip() or value != value.strip() for value in recipe_map.values()):
            raise PackageError('invalid', 'Invalid recipe name mapping')
        if len(set(recipe_map.get(name, name) for name in package.recipes)) != len(package.recipes):
            raise PackageError('invalid', 'Recipe names collide after mapping')
        from scriptneko.adapters.persistence import package_people as people
        if participants and not table_exists(conn, 'package_people'):
            raise PackageError('unavailable', 'Portable participant storage requires migration V42')
        maps = self._allocate_maps(conn, package)
        metadata = deepcopy(package.metadata)
        native_portability.validate_context(package.native_game_assets, metadata)
        native = native_portability.remap(package.native_game_assets, maps)
        if native is not None:
            metadata['_game_assets_import'] = native['import_id']
        metadata['folder'] = folder
        metadata['templates'] = [recipe_map.get(name, name) for name in metadata['templates']]
        for row in metadata['_configuration']['characters']:
            row['id'] = maps['characters'][row['id']]
        # Guest admission is intentionally a fresh destination policy.
        metadata['allow_guest_edit'] = False
        if '_ai_team' in metadata:
            metadata['_ai_team']['enabled'] = False
        if '_graphics_ai' in metadata:
            metadata['_graphics_ai']['enabled'] = False
        conn.execute('INSERT INTO projects(id,folder,storage_key,metadata,created_at) VALUES (?,?,?,?,?)',
                     (project_id, folder, folder.casefold(), json.dumps(metadata, ensure_ascii=False, allow_nan=False), package.manifest['source']['created_at']))
        people_map = {}
        for identity, row in participants.items():
            writer = participant_writer or people.create_person
            people_map[identity] = writer(conn, project_id, row['label'], row['source_identity'], actor_map.get(identity))
        maps['participants'] = people_map
        counts = {}
        with zipfile.ZipFile(package.path) as archive:
            for spec in SECTIONS:
                if spec.table not in package.sections:
                    continue
                count = 0
                for original in package.sections[spec.table]:
                    row = deepcopy(original)
                    if spec.table == 'task_poll_votes':
                        people.record_poll_vote(conn, maps['translator_tasks'][row['task_id']], people_map[row['user_id']], maps['task_poll_options'][row['option_id']], row['updated_at'])
                        count += 1
                        continue
                    if 'id' in row:
                        row['id'] = maps[spec.table][row['id']]
                    if spec.table == 'task_post_reactions':
                        # Preserve distinct historical people even when explicitly
                        # mapped to the same account; live changes remain explicit.
                        row['origin'] = 'historical'
                    if spec.table == 'ai_team_runs':
                        row['state'] = 'imported'
                        row['settings']['enabled'] = False
                    elif spec.table == graphic_workflow_portability.TABLE and row['state'] in {'pending','running','waiting'}:
                        row['state']='failed'
                        row['error_code']='imported'
                    elif spec.table in {'ai_team_proposals','ai_team_graphic_proposals'} and row['state'] == 'pending':
                        row['state'] = 'superseded'
                    if 'project_id' in row:
                        row['project_id'] = project_id
                    if 'project_folder' in row:
                        row['project_folder'] = folder
                    for field, target in relations_for(spec.table).items():
                        if row.get(field) is not None:
                            row[field] = maps[target][row[field]]
                    if 'group_id' in row:
                        target = 'translator_chat_groups' if spec.table.startswith('translator_chat_') else 'translator_editor_file_groups'
                        row['group_id'] = maps[target][row['group_id']]
                    for field in spec.actors:
                        row[field] = actor_map.get(row[field])
                    for field in graphic_portability.REFERENCE_TEXT_FIELDS.get(spec.table, ()):
                        row[field] = graphic_portability.remap_reference_text(row[field], maps.get('project_graphics', {}))
                    for field in spec.json_fields:
                        if row[field] is not None:
                            row[field] = json.dumps(self._remap_json(spec.table, field, row[field], maps, project_id, folder, recipe_map, action=row.get('action')), ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                    if spec.table == 'document_baselines':
                        source_name = original['snapshot']['recipe_name']
                        target_name = recipe_map.get(source_name, source_name)
                        if source_name != target_name:
                            snapshot = json.loads(row['snapshot'])
                            snapshot.setdefault('package_source_recipe', dict(name=source_name, sha256=original['recipe_hash']))
                            row['snapshot'] = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                            definition = package.recipes[source_name] | {'name': target_name}
                            source_hash = sha256(json.dumps(package.recipes[source_name], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                            if original['recipe_hash'] == source_hash:
                                row['recipe_hash'] = sha256(json.dumps(definition, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    elif spec.table == 'translation_baselines':
                        payload = json.loads(row['payload'])
                        if isinstance(payload, dict):
                            for source_name, target_name in recipe_map.items():
                                definition = package.recipes[source_name]
                                digest = sha256(json.dumps(definition, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                                if source_name != target_name and payload.get('recipe_hash') == digest:
                                    payload.setdefault('package_source_recipe', dict(name=source_name, sha256=digest))
                                    payload['recipe_hash'] = sha256(json.dumps(definition | {'name': target_name}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                                    row['payload'] = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                    for field in spec.blob_fields:
                        if row[field] is not None:
                            asset = row[field]['asset']
                            row[field] = read_checked(archive, archive.getinfo(asset), package.files[asset])
                    if spec.table == 'translator_editor_attachments':
                        asset = 'attachments/' + str(original['entry_id']) + '/' + original['filename']
                        row['size'] = package.files[asset]['size']
                    fields = ','.join(row)
                    placeholders = ','.join('?' for _ in row)
                    if spec.table == 'project_context_versions':
                        conn.execute('UPDATE project_context_versions SET version=? WHERE project_id=?', (row['version'], project_id))
                    else:
                        conn.execute('INSERT INTO ' + spec.table + '(' + fields + ') VALUES (' + placeholders + ')', tuple(row.values()))
                    if spec.table in people.ATTRIBUTABLE_FIELDS:
                        for field in spec.actors:
                            if original[field] is not None:
                                people.attribute(conn, spec.table, row[people.ROW_KEYS[spec.table]], field, people_map[original[field]])
                    count += 1
                counts[spec.table] = count
            restore_output_stamps(conn, archive, package, maps, recipe_map, self.limits)
        if package.ai_history:
            if not table_exists(conn, 'package_ai_history'):
                raise PackageError('unavailable', 'Inert AI history storage requires package migration')
            for position, original in enumerate(package.ai_history):
                row = deepcopy(original)
                if row['participant'] is not None:
                    row['participant'] = 'person:' + people_map[row['participant']]
                conn.execute('INSERT INTO package_ai_history(project_id,position,payload) VALUES (?,?,?)', (project_id, position, json.dumps(row, ensure_ascii=False, allow_nan=False)))
        # Reserve detached historical integer references permanently. Otherwise
        # the next normal insertion could reuse one and attach old context to an
        # unrelated future entry/comment/file merely because its ID matches.
        for table, mapping in maps.items():
            if table not in BY_NAME or BY_NAME[table].fields.get('id') != 'i' or not mapping:
                continue
            maximum = max(mapping.values())
            if maximum >= (1 << 63):
                raise PackageError('too_large', 'Imported project exhausted integer identities')
            if conn.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (table,)).fetchone():
                conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?', (maximum, table))
            else:
                conn.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (table, maximum))
        if list(conn.execute('PRAGMA foreign_key_check')):
            raise PackageError('invalid', 'Imported project relationships failed validation')
        contexts = self._compose_extension_contexts(package, maps, project_id)
        return ImportResult(maps, metadata, counts, people_map, contexts, native)

    @staticmethod
    def _allocate_maps(conn, package):
        maps = {}
        for name, rows in package.sections.items():
            spec = BY_NAME[name]
            if 'id' not in spec.fields:
                continue
            if spec.fields['id'] == 's':
                maps[name] = {row['id']: uuid4().hex for row in rows}
            else:
                maximum = conn.execute('SELECT COALESCE(MAX(id),0) FROM ' + name).fetchone()[0]
                sequence = conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (name,)).fetchone()
                maximum = max(maximum, sequence[0] if sequence else 0)
                maximum = max(maximum, max((row['id'] for row in rows), default=0))
                maps[name] = {row['id']: maximum + index + 1 for index, row in enumerate(rows)}
        maps['characters'] = {row['id']: uuid4().hex for row in package.metadata['_configuration']['characters']}
        # Detached historical snapshots need new IDs too, without inventing live
        # rows or retaining an ID that happens to identify another target row.
        for row in package.sections['translator_tasks']:
            value = row['context_snapshot']
            for field, target in (('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                identity = value[field]
                if identity is not None and identity not in maps[target]:
                    maps[target][identity] = uuid4().hex if field == 'document_id' else max([0, *maps[target].values(), conn.execute('SELECT COALESCE(MAX(id),0) FROM translator_editor_entries').fetchone()[0]]) + 1
        missing = []
        for row in package.sections.get('ai_team_runs', []):
            for entry in row['snapshot'].get('entries',[]):
                missing.append(('translator_editor_entries', entry['id']))
            for character in row['snapshot']['context'].get('characters', []):
                maps['characters'].setdefault(character['id'], uuid4().hex)
            for graphic in ([] if graphic_workflow_portability.is_workflow(row) else row['snapshot'].get('graphics',[])):
                for link in graphic['task_links']:
                    missing.extend((target,link[field]) for field,target in (
                        ('id','task_graphic_links'),('task_id','translator_tasks')))
        for row in package.sections['document_baselines']:
            missing.extend(('translator_editor_entries', int(identity)) for identity in row['snapshot']['revisions'])
        for row in package.sections['task_activity']:
            changes = row['changes']
            if not isinstance(changes, dict):
                continue
            for field, target in (('comment_id', 'translator_task_comments'), ('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                if isinstance(changes.get(field), dict):
                    missing.extend((target, value) for side, value in changes[field].items() if side in ('before', 'after') and value is not None)
            if isinstance(changes.get('attachment'), dict):
                missing.extend(('task_attachments', value['id']) for side, value in changes['attachment'].items() if side in ('before', 'after') and isinstance(value, dict) and 'id' in value)
        for target, identity in missing:
            if identity not in maps[target]:
                maps[target][identity] = uuid4().hex if isinstance(identity, str) else max([identity, *maps[target].values(), conn.execute('SELECT COALESCE(MAX(id),0) FROM ' + target).fetchone()[0]]) + 1
        for context in package.extension_contexts:
            values = [(target, pairs) for target, pairs in context['row_ids'].items()]
            values += [(target, context[field]) for field, target in (('document_ids', 'documents'), ('entry_ids', 'translator_editor_entries'), ('character_ids', 'characters'))]
            for target, pairs in values:
                mapping = maps.setdefault(target, {})
                for _, identity in pairs:
                    if identity not in mapping:
                        if isinstance(identity, str):
                            mapping[identity] = uuid4().hex
                        else:
                            maximum = conn.execute('SELECT COALESCE(MAX(id),0) FROM ' + target).fetchone()[0]
                            mapping[identity] = max([identity, maximum, *mapping.values()]) + 1
        return maps

    @staticmethod
    def _remap_json(table, field, value, maps, project_id, folder, recipe_map, *, action=None):
        value = deepcopy(value)
        if table.startswith('ai_team_'):
            return team_portability.remap_json(table, field, value, maps, project_id)
        if table in tag_portability.TABLES:
            return tag_portability.remap_json(table, field, value, maps)
        if table in graphic_portability.TABLES:
            return graphic_portability.remap_json(table, field, value, maps, action=action)
        if table == 'translator_tasks' and field == 'context_snapshot':
            value['project_id'], value['folder'] = project_id, folder
            for key, target in (('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                if value[key] is not None:
                    value[key] = maps[target][value[key]]
        elif table == 'document_baselines' and field == 'snapshot' and isinstance(value, dict):
            if 'recipe_name' in value:
                value['recipe_name'] = recipe_map.get(value['recipe_name'], value['recipe_name'])
            if 'revisions' in value:
                if not isinstance(value['revisions'], dict):
                    raise PackageError('invalid', 'Unsupported baseline revisions')
                value['revisions'] = {str(maps['translator_editor_entries'].get(int(key), int(key))): revision for key, revision in value['revisions'].items()}
        elif table == 'project_enrichment_provenance' and field == 'baseline' and isinstance(value, dict):
            # Character provenance keys use character:<id>:<field> and portrait
            # ownership uses asset_source:character:<id>; values are user text.
            renamed = {}
            for key, item in value.items():
                parts = key.split(':')
                index = 1 if parts[0] in {'character', 'portrait'} else 2 if len(parts) > 2 and parts[:2] in (['asset_source', 'character'], ['asset_source', 'portrait']) else None
                if index is not None and len(parts) > index and parts[index] in maps['characters']:
                    parts[index] = maps['characters'][parts[index]]
                    key = ':'.join(parts)
                renamed[key] = item
            value = renamed
        elif table == 'task_activity' and field == 'changes' and isinstance(value, dict):
            # Only the typed context slot is rewritten. Titles/descriptions may
            # intentionally mention the old folder or number and stay exact.
            for key in ('context', 'context_snapshot'):
                snapshot = value.get(key)
                if isinstance(snapshot, dict) and snapshot.get('version') == 1 and 'project_id' in snapshot:
                    snapshot['project_id'], snapshot['folder'] = project_id, folder
                    for relation, target in (('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                        if snapshot.get(relation) is not None:
                            snapshot[relation] = maps[target].get(snapshot[relation], snapshot[relation])
            for key, target in (('comment_id', 'translator_task_comments'), ('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                if isinstance(value.get(key), dict):
                    for side in ('before', 'after'):
                        if value[key].get(side) is not None:
                            value[key][side] = maps[target][value[key][side]]
            if isinstance(value.get('attachment'), dict):
                for item in value['attachment'].values():
                    if isinstance(item, dict) and item.get('id') is not None:
                        item['id'] = maps['task_attachments'][item['id']]
            if isinstance(value.get('assigned_to'), dict):
                for item in value['assigned_to'].values():
                    if isinstance(item, dict) and item.get('participant') is not None:
                        item['participant'] = 'person:' + maps['participants'][item['participant']]
        return value

    def stage(self, package, directory, id_maps=None, *, native=None):
        """Stage checked game files and attachments after apply allocated IDs.

        The project directory includes attachments in their host-owned location;
        publishing this one directory atomically publishes every ordinary file.
        """
        verified = self.preview(package.path)
        if verified.digest != package.digest:
            raise PackageError('conflict', 'Project package changed after preview')
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        project = directory / 'project'
        project.mkdir(exist_ok=False)
        attachments = project / 'attachments'
        with zipfile.ZipFile(verified.path) as archive:
            for name, descriptor in verified.files.items():
                if descriptor['kind'] == 'project':
                    target = within(project, descriptor['relative_path'])
                elif descriptor['kind'] == 'attachment':
                    identity = descriptor['entry_id']
                    if id_maps is not None:
                        identity = id_maps['translator_editor_entries'][identity]
                    target = within(attachments, str(identity), descriptor['relative_path'])
                else:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                extract_stream_member(archive, archive.getinfo(name), descriptor, target,
                                      maximum=self.limits.max_bytes, reserve_bytes=self.limits.min_free_bytes)
            native_stage = native_portability.stage(verified, archive, directory, native, self.limits)
        return StageResult(project, attachments, tree_snapshot(project), native_stage)
