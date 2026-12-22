"""Rebuild verifiable output stamps for format-4 project transfers.

The archive carries exact source/output files, entries and reviewed baselines.
It deliberately omits the installation's export log and blob cache. Never trust
an archive-supplied receipt or run a plugin to reconstruct either of them.
"""
from collections import defaultdict
from hashlib import sha256
import json

from scriptneko.formats.builtins import default_registry
from scriptneko.formats.contracts import MAX_DOCUMENT_BYTES
from scriptneko.services.recipe_previews import MAX_RECIPE_BYTES, json_size

from .archive import read_checked
from .recipe_mappings import recipe_hash


def _verified_rows(registry, raw, recipe, baseline, output_hash, entries, history):
    """Return generated values only if rendering the *whole* document agrees."""
    config = recipe['config']
    document = registry.parse(recipe['template_type'], raw, config)
    snapshot = baseline['snapshot']
    reviewed = {unit['key']: unit for unit in snapshot['units']}
    values, fallbacks = {}, {}
    for unit in document.units:
        entry = entries.get(unit.key)
        if (not entry or entry['source_text'] != unit.source or unit.key not in reviewed
                or reviewed[unit.key]['source'] != unit.source):
            return {}
        target = entry['target_text']
        values[unit.key] = unit.source if target is None else target
        if target is None and unit.target is None and reviewed[unit.key]['target'] is None:
            fallbacks[unit.key] = (unit.source, entry['revision'])

    def matches(projection, expected):
        return sha256(registry.render(document, projection, config)).hexdigest() == expected

    if not fallbacks or not any(values[u.key] != u.source for u in document.units):
        return {}
    if matches(values, output_hash):
        return fallbacks
    if not baseline['output_hash']:
        return {}

    # A source review updates SQLite, not the physical file. Its baseline
    # records the output hash and each revision *before* that import. Check
    # both the reviewed file and the later file after unrelated edits.
    before = values.copy()
    changed = False
    for key in values:
        entry = entries[key]
        previous = snapshot['revisions'].get(str(entry['id']))
        if previous == entry['revision']:
            continue
        change = history.get((entry['id'], previous))
        if not change or previous >= entry['revision']:
            return {}
        old = change['old_source_text']
        before[key] = old if change['old_text'] is None else change['old_text']
        if key in fallbacks and old != entry['source_text']:
            if (entry['revision'] != previous + 1 or change['old_text'] is not None or change['new_text'] is not None
                    or change['new_source_text'] != entry['source_text'] or old is None):
                return {}
            changed = True
            values[key] = old
            fallbacks[key] = (old, previous)
    if changed and matches(before, baseline['output_hash']) and matches(values, output_hash):
        return fallbacks
    return {}


def restore_output_stamps(conn, archive, package, maps, recipe_map, limits):
    """Recreate local provenance in the same transaction, without publishing files."""
    if package.native_game_assets is not None or not package.sections['document_baselines']:
        return
    layouts = {name: recipe_hash(recipe) for name, recipe in package.recipes.items()
               if recipe['template_type'] in {'json', 'csv', 'msg'} and json_size(recipe) <= MAX_RECIPE_BYTES}
    if not layouts:
        return
    documents = {row['id']: row['file_key'] for row in package.sections['documents']}
    entries = defaultdict(dict)
    for entry in package.sections['translator_editor_entries']:
        entries[entry['document_id']][entry['unit_id']] = entry
    history = {(h['entry_id'], h['revision'] - 1): h for h in package.sections['translator_editor_history']
               if h['revision'] is not None}
    registry = default_registry()
    remaining = limits.max_data_bytes
    for baseline in package.sections['document_baselines']:
        original = baseline['document_id']
        key = documents[original]
        source = package.files.get('project/' + key)
        output = package.files.get('project/output/' + key)
        name = baseline['snapshot']['recipe_name']
        recipe = package.recipes[name]
        # Restrict automatic parsing to built-in bounded text adapters. No
        # nested archives, external selectors or runtime-supplied formats.
        if (not source or not output or max(source['size'], output['size']) > MAX_DOCUMENT_BYTES
                or source['sha256'] != baseline['source_hash'] or output['sha256'] == source['sha256']
                or name not in layouts or layouts[name] != baseline['recipe_hash']
                or not any(e['target_text'] is None for e in entries[original].values())
                or not any(e['target_text'] is not None for e in entries[original].values())):
            continue
        raw = read_checked(archive, archive.getinfo('project/' + key), source, maximum=MAX_DOCUMENT_BYTES)
        try:
            rows = _verified_rows(registry, raw, recipe, baseline, output['sha256'], entries[original], history)
        except (ValueError, LookupError, TypeError, RecursionError, OverflowError):
            # An opaque/unreadable file is still portable. Never infer a
            # fallback from a matching source string alone.
            continue
        if not rows:
            continue
        document_id = maps['documents'][original]
        recipe = recipe | {'name': recipe_map.get(name, name)}
        stamps = {unit: dict(id=maps['translator_editor_entries'][entries[original][unit]['id']],
                             revision=revision, local=True, fallback=sha256(text.encode()).hexdigest())
                  for unit, (text, revision) in rows.items()}
        # Repeated use of a shared recipe must not create unbounded data in
        # the receiving installation. Enforce the package's data budget.
        revisions = json.dumps(stamps, ensure_ascii=False)
        definition = json.dumps(recipe, ensure_ascii=False)
        remaining -= len(revisions.encode()) + len(definition.encode())
        if remaining < 0:
            return
        identity = sha256(json.dumps([document_id, source['sha256'], output['sha256'], stamps, recipe],
                                     sort_keys=True).encode()).hexdigest()
        conn.execute('''INSERT INTO export_artifacts(id,document_id,source_hash,output_hash,revisions,recipe)
                        VALUES (?,?,?,?,?,?)''',
                     (identity, document_id, source['sha256'], output['sha256'], revisions, definition))
