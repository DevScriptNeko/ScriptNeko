"""One-time, atomic capture of historical queue evidence under the installation lease."""
from hashlib import sha256
import json
import os

from scriptneko.paths import within
from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
from scriptneko.adapters.queue_baselines import recipe_digest, text_digest
from scriptneko.adapters.translation_jobs import source_digest

MAX_MARKER_BYTES = 4 * 1024 * 1024


def marker_bytes(path):
    with path.open('rb') as stream:
        return stream.read(MAX_MARKER_BYTES + 1)


def progress_ids(raw):
    if len(raw) > MAX_MARKER_BYTES:
        raise ValueError('oversized_progress')
    try:
        values = json.loads(raw.decode('utf-8'))
    except (ValueError, RecursionError) as error:
        raise ValueError('invalid_progress') from error
    if not isinstance(values, list) or any(type(value) not in (str, int) for value in values):
        raise ValueError('invalid_progress')
    return sorted({str(value) for value in values})


def inventory(root):
    found = {}
    if not root.exists():
        return found
    def fail(error):
        raise error
    for directory, dirs, files in os.walk(root, onerror=fail):
        for name in dirs:
            within(root, (os.path.relpath(directory, root).replace('\\', '/') + '/' + name).removeprefix('./'))
        for name in files:
            relative = os.path.relpath(os.path.join(directory, name), root).replace('\\', '/')
            folded = relative.casefold()
            if folded.startswith('output/') and folded.endswith('.progress'):
                key, kind = relative[len('output/'):-len('.progress')], 'progress'
            elif not folded.startswith('output/') and folded.endswith('.done'):
                key, kind = relative[:-len('.done')], 'done'
            else:
                continue
            path = within(root, relative)
            raw = marker_bytes(path)
            if kind in found.get(key, {}):
                raise ValueError('Ambiguous queue marker names; reconcile their case before migration')
            # Keep a compact inventory, not every multi-megabyte marker in RAM.
            found.setdefault(key, {})[kind] = (relative, sha256(raw).hexdigest())
    return found


def capture(runtime, work, project, key, markers):
    value = dict(source_hash=None, recipe_hash=None, total=0, completed={}, requested=[],
                 issues=[], evidence={kind: dict(path=name, read_sha256=sha256(raw).hexdigest(),
                                                oversized=len(raw) > MAX_MARKER_BYTES)
                                     for kind, (name, raw) in markers.items()})
    # An existing durable job, including uncertainty, is always authoritative.
    if work.connection.execute('SELECT 1 FROM translation_jobs WHERE project_id=? AND file_key=?',
                               (project['id'], key)).fetchone():
        value.update(released=True, resolution='existing_job')
        return value
    # Preserve claimed IDs even when the source/parser cannot be opened yet.
    if 'progress' in markers:
        try:
            value['requested'] = progress_ids(markers['progress'][1])
        except ValueError as error:
            value['issues'].append(str(error))
    try:
        path = within(runtime.paths.projects, project['folder'], key)
        parent = within(runtime.paths.projects, project['folder'])
        for component in key.split('/'):
            if sum(child.name.casefold() == component.casefold() for child in parent.iterdir()) > 1:
                value['issues'].append('case_collision')
                return value
            parent = parent / component
        value['source_hash'] = source_digest(path)
        recipe = runtime.templates.get_template_for_file(json.loads(project['metadata']) | {'id': project['id']}, path)
        if not recipe:
            value['issues'].append('recipe_unavailable')
            return value
        value['recipe_hash'] = recipe_digest(recipe.recipe)
        units = recipe.extract_texts(path)
        if source_digest(path) != value['source_hash']:
            raise RuntimeError('Source changed during queue migration; retry with writers stopped')
        sources = {str(unit[0]): unit[2] for unit in units}
        value['total'] = len(units)
        if len(sources) != len(units) or any(not uid for uid in sources):
            value['issues'].append('ambiguous_units')
            return value
        if 'done' in markers:
            value['requested'] = sorted(set(value['requested']) | set(sources))
        entries = {row['unit_id']: row for row in work.connection.execute(
            '''SELECT e.unit_id,e.source_text,e.target_text FROM translator_editor_entries e
                JOIN documents d ON d.id=e.document_id WHERE d.project_id=? AND d.file_key=?''',
            (project['id'], key))}
        for uid in value['requested']:
            entry = entries.get(uid)
            if uid not in sources:
                value['issues'].append('unknown_unit')
            elif not entry or entry['source_text'] != sources[uid] or entry['target_text'] is None:
                value['issues'].append('unconfirmed_translation')
            else:
                value['completed'][uid] = text_digest(sources[uid])
    except (OSError, ValueError):
        value['issues'].append('source_unavailable')
    value['issues'] = sorted(set(value['issues']))
    return value


def migrate_queue(runtime):
    """Commit all baselines and the completion ledger together; retry after rollback."""
    with runtime.edit_work(write=True) as work:
        if work.connection.execute('SELECT completed FROM queue_adoption WHERE version=1').fetchone()[0]:
            return
        repo = BaselinesRepository(work.connection)
        projects = work.connection.execute('SELECT id,folder,metadata FROM projects WHERE metadata IS NOT NULL').fetchall()
        for project in projects:
            root = within(runtime.paths.projects, project['folder'])
            markers = inventory(root)
            folded = {}
            for key in markers:
                folded.setdefault(key.casefold(), []).append(key)
            for key, fingerprints in markers.items():
                evidence = {}
                for kind, (name, digest) in fingerprints.items():
                    raw = marker_bytes(within(root, name))
                    if sha256(raw).hexdigest() != digest:
                        raise RuntimeError('Queue markers changed during migration; retry with writers stopped')
                    evidence[kind] = (name, raw)
                value = capture(runtime, work, project, key, evidence)
                if len(folded[key.casefold()]) != 1:
                    value['issues'].append('case_collision')
                repo.save(project['id'], key, value)
                if value['source_hash'] is not None and source_digest(within(root, key)) != value['source_hash']:
                    raise RuntimeError('Source changed during queue migration; retry with writers stopped')
            if inventory(root) != markers:
                raise RuntimeError('Queue markers changed during migration; retry with writers stopped')
        work.connection.execute('UPDATE queue_adoption SET completed=1 WHERE version=1')
        work.commit()
