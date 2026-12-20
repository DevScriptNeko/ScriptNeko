"""Bounded, read-only dialogue snapshots through the canonical format registry."""

from hashlib import sha256
import json
import re

from scriptneko.formats import FormatError
from scriptneko.formats.selection import select_recipe
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from .project_sources import project_files

MAX_FILES = 5000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024


def stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def unchanged(path, before, expected_digest):
    """Recheck actual bytes too: Windows timestamps can be restored after edits."""
    if stamp(path) != before:
        return False
    fingerprint, size = sha256(), 0
    with path.open('rb') as stream:
        while chunk := stream.read(64 * 1024):
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                return False
            fingerprint.update(chunk)
    return stamp(path) == before and fingerprint.hexdigest() == expected_digest


class SpeakerSources:
    def __init__(self, root, templates, report):
        self.root, self.templates, self.report = root, templates, report

    def recipes(self, names):
        self.templates.load_definitions()
        catalog = self.templates.templates
        if any(name not in catalog for name in names):
            raise EditError('invalid', 'Select existing format recipes')
        return [catalog[name] for name in names]

    def __call__(self, project, names, consume):
        templates = self.recipes(names)
        recipes = [template.recipe for template in templates]
        recipe_bytes = json.dumps(recipes, sort_keys=True, ensure_ascii=False).encode('utf-8')
        fingerprint = sha256(recipe_bytes)
        fingerprint.update(project['id'].encode('utf-8'))
        folder = project['folder']
        try:
            keys = project_files(self.root, folder, templates, max_files=MAX_FILES)
            stamps, files, total = {}, [], 0
            for key in keys:
                path = within(self.root, folder, key)
                before = stamp(path)
                if before[2] > MAX_FILE_BYTES or total + before[2] > MAX_TOTAL_BYTES:
                    raise EditError('too_large', 'Source files exceed discovery byte limits')
                chunks, remaining = [], min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - total) + 1
                with path.open('rb') as stream:
                    while remaining:
                        chunk = stream.read(min(64 * 1024, remaining))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        remaining -= len(chunk)
                raw = b''.join(chunks)
                del chunks
                total += len(raw)
                if len(raw) > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise EditError('too_large', 'Source files exceed discovery byte limits')
                if stamp(path) != before:
                    raise EditError('conflict', 'Source files changed during discovery')
                source_digest = sha256(raw).hexdigest()
                stamps[key] = before, source_digest
                fingerprint.update(json.dumps([key, source_digest], ensure_ascii=False).encode('utf-8'))
                item = dict(file_key=key, status='parsed', recipe_name=None, count=0)
                try:
                    recipe = select_recipe(self.templates.registry, recipes, key, raw)
                    item['recipe_name'] = recipe['name']
                    document = self.templates.registry.parse(recipe['template_type'], raw, recipe['config'])
                    consume(key, document.units)
                    item['count'] = len(document.units)
                except FormatError as error:
                    code = error.diagnostic.code
                    if not isinstance(code, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', code):
                        code = 'parse'
                    item.update(status='error', code=code)
                    if code == 'ambiguous_recipe':
                        item['recipes'] = json.loads(error.diagnostic.location)
                except EditError:
                    raise
                except Exception:
                    self.report('speaker_discovery_parse_failed')
                    item.update(status='error', code='parse')
                files.append(item)
            if any(
                    not unchanged(within(self.root, folder, key), before, digest)
                    for key, (before, digest) in stamps.items()) or project_files(
                        self.root, folder, templates, max_files=MAX_FILES) != keys:
                raise EditError('conflict', 'Source files changed during discovery')
            try:
                current = [template.recipe for template in self.recipes(names)]
            except EditError as error:
                raise EditError('conflict', 'Format recipes changed during discovery') from error
            if current != recipes:
                raise EditError('conflict', 'Format recipes changed during discovery')
            return dict(files=files, source_revision=fingerprint.hexdigest())
        except FileNotFoundError as error:
            raise EditError('conflict', 'Source files changed during discovery') from error
        except OSError as error:
            raise EditError('unavailable', 'Project source storage unavailable') from error
        except ValueError as error:
            if isinstance(error, (EditError, FormatError)):
                raise
            raise EditError('invalid', 'Invalid project source path') from error
