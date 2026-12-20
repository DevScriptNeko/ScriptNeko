"""Bounded recipe snapshots, CAS and latest-command receipts under one host lock.

The launcher excludes another writer process. Offline manual edits are supported;
concurrent hostile filesystem mutation is outside this adapter's trust boundary.
"""
import hashlib
from copy import deepcopy
from pathlib import Path
from threading import RLock
from uuid import uuid4
from .recipe_storage import (
    STORAGE_VERSION, MAX_FILES, MAX_FILE_BYTES, MAX_SCAN_BYTES,
    atomic_write, decode, digest, encoded, read_bytes, require_version,
    safe_path, scan_paths, validate_record,
)
from scriptneko.services.recipes import RecipeError
from scriptneko.services.recipe_previews import MAX_PREVIEW_BYTES


class RecipeStore:
    def __init__(self, directory, registry):
        self.directory = Path(directory)
        self.registry, self.lock = registry, RLock()

    def _scan(self):
        require_version(self.directory)
        records, budget = {}, MAX_SCAN_BYTES
        for path in scan_paths(self.directory, MAX_FILES):
            raw = read_bytes(path, self.directory, min(MAX_FILE_BYTES, budget))
            budget -= len(raw)
            record = validate_record(decode(raw))
            name = record['name']
            if name in records:
                raise RecipeError('conflict', 'Duplicate recipe name; resolve duplicate files first')
            records[name] = (path, record)
        return records

    def definitions(self):
        with self.lock:
            return [record['recipe'] for _, record in self._scan().values() if not record['deleted']]

    @staticmethod
    def _summaries(records):
        items = []
        for _, record in records.values():
            if record['deleted']:
                continue
            recipe = record['recipe']
            # Disabled format plugins remain visible/editable in the catalog.
            items.append(dict(name=recipe['name'], description=recipe.get('description', ''),
                file_extension=recipe['file_extension'], template_type=recipe['template_type'],
                schema_version=recipe['schema_version'], type='GenericFileTemplate',
                revision=record['revision']))
        if len(encoded(items)) > MAX_PREVIEW_BYTES:
            raise RecipeError('too_large', 'Recipe catalog response exceeds 2 MiB')
        return sorted(items, key=lambda item: item['name'])

    def list(self):
        with self.lock:
            return self._summaries(self._scan())

    def get(self, name):
        with self.lock:
            path, record = self._scan().get(name, (None, None))
            if record is None or record['deleted']:
                raise RecipeError('not_found', 'Recipe not found')
            return dict(success=True, template=record['recipe'], revision=record['revision'])

    def plan_package(self, definitions, operation_id):
        """Reuse exact definitions; reserve distinct names for imported conflicts.

        Caller holds lock through publication and the project transaction. A
        package never changes a definition used by another project.
        """
        from scriptneko.services.recipes import validate_content
        with self.lock:
            existing = self._scan()
            reserved = set(existing)
            mapping, files = {}, []
            for index, (name, definition) in enumerate(sorted(definitions.items())):
                definition = validate_content(deepcopy(definition))
                current = existing.get(name)
                if current and not current[1]['deleted'] and current[1]['recipe'] == definition:
                    mapping[name] = name
                    continue
                target = name
                suffix = 1
                while target in reserved:
                    suffix += 1
                    target = name[:220] + ' (import ' + str(suffix) + ')'
                reserved.add(target)
                mapping[name] = target
                definition['name'] = target
                record = dict(name=target, revision=digest(definition), deleted=False,
                              recipe=definition, creations=[], receipt=None)
                raw = encoded(dict(storage_version=STORAGE_VERSION, record=record))
                if len(raw) > MAX_FILE_BYTES:
                    raise RecipeError('too_large', 'Imported recipe exceeds storage limits')
                files.append(dict(filename='recipe-' + operation_id + '-' + str(index) + '.json',
                                  digest=hashlib.sha256(raw).hexdigest(), content=raw))
                existing[target] = (self.directory / files[-1]['filename'], record)
            if len(existing) > MAX_FILES:
                raise RecipeError('too_large', 'Imported recipes exceed catalog limits')
            self._summaries(existing)
            if sum(path.stat().st_size for path, _ in existing.values() if path.exists()) + sum(len(item['content']) for item in files) > MAX_SCAN_BYTES:
                raise RecipeError('too_large', 'Imported recipes exceed catalog byte limit')
            return mapping, files

    def publish_package(self, files):
        """Publish only newly reserved files; recovery owns the durable journal."""
        with self.lock:
            for item in files:
                path = safe_path(self.directory / item['filename'], self.directory)
                if path.exists():
                    if hashlib.sha256(path.read_bytes()).hexdigest() != item['digest']:
                        raise RecipeError('conflict', 'Package recipe publication conflicts with a file')
                    continue
                atomic_write(path, item['content'])

    def execute(self, name, actor_id, command, delete, prepare, authorize, reload):
        fingerprint = digest(dict(actor_id=actor_id, command=command, delete=delete))

        def replay(current):
            receipt = current['receipt'] if current else None
            if receipt and receipt['operation_id'] == command['operation_id']:
                if receipt['fingerprint'] != fingerprint:
                    raise RecipeError('conflict', 'Operation ID was already used for another command')
                authorize()
                reload()
                return dict(success=True, name=name, revision=current['revision'], deleted=current['deleted'])

        with self.lock:
            records = self._scan()
            path, current = records.get(name, (None, None))
            result = replay(current)
            if result is not None:
                return result
            creations = current['creations'] if current else []
            if command['operation_id'] in creations:
                raise RecipeError('conflict', 'Creation already superseded; reload the catalog')
            if command['revision'] is None:
                if len(creations) >= 1000:
                    raise RecipeError('too_large', 'Recipe creation history limit exceeded')
                creations = [*creations, command['operation_id']]
            live = current is not None and not current['deleted']
            if (command['revision'] is None and live) or (command['revision'] is not None and
                    (not live or command['revision'] != current['revision'])):
                raise RecipeError('conflict', 'Recipe changed; reload before replacing or deleting it')
            if path is None and len(records) >= MAX_FILES:
                raise RecipeError('too_large', 'Recipe catalog exceeds 1000 files')
            expected = deepcopy(current)
            previous = deepcopy(current['recipe']) if live else None

        # Lazy format loading can initialize PluginState. Package capture takes
        # that state boundary before this lock, so parsing must happen outside it.
        recipe = None if delete else prepare(previous)

        with self.lock:
            records = self._scan()
            path, current = records.get(name, (None, None))
            result = replay(current)
            if result is not None:
                return result
            if current != expected:
                raise RecipeError('conflict', 'Recipe changed; reload before replacing or deleting it')
            if path is None and len(records) >= MAX_FILES:
                raise RecipeError('too_large', 'Recipe catalog exceeds 1000 files')
            revision = hashlib.sha256(uuid4().bytes).hexdigest()
            record = dict(name=name, revision=revision, deleted=delete, recipe=recipe, creations=creations,
                receipt=dict(operation_id=command['operation_id'], fingerprint=fingerprint))
            self._summaries(records | {name:(path, record)})
            content = encoded(dict(storage_version=STORAGE_VERSION, record=record))
            # Refuse a publication that would make the catalog unreadable.
            total = sum(p.stat().st_size for p, _ in records.values() if p != path)
            if len(content) > MAX_FILE_BYTES or total + len(content) > MAX_SCAN_BYTES:
                raise RecipeError('too_large', 'Recipe storage limit exceeded')
            if path is None:
                path = self.directory / ('recipe-' + uuid4().hex + '.json')
                while path.exists():
                    path = self.directory / ('recipe-' + uuid4().hex + '.json')
            safe_path(path, self.directory)
            authorize()  # After parsing, immediately before atomic publication.
            atomic_write(path, content)
            # A tombstone is the durable deletion receipt.
            reload()
            return dict(success=True, name=name, revision=revision, deleted=delete)
