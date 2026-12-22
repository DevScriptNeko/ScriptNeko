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

from .archive import PackageError, read_checked
from .recipe_mappings import recipe_hash


def _review_value(entry, history, previous, fallback):
    """Rewind to the review, then follow only uninterrupted NULL targets.

    A stale placeholder may predate several source reviews. The transferred
    output picks one value to prove; no combinations of revisions are tried.
    """
    revision = entry['revision']
    if previous is None or previous > revision:
        return None
    source, target = entry['source_text'], entry['target_text']
    while revision > previous or (fallback is not None and source != fallback):
        if not revision:
            return None
        revision -= 1
        change = history.get((entry['id'], revision))
        if not change or (change['new_source_text'], change['new_text']) != (source, target):
            return None
        source, target = change['old_source_text'], change['old_text']
        if source is None or (fallback is not None and target is not None):
            return None
    return (source if target is None else target), revision


def _verified_rows(registry, raw, recipe, baseline, output_hash, entries, history, read_output=None):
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

    if not fallbacks or not any(entries[key]['target_text'] is not None for key in values):
        return {}
    if matches(values, output_hash):
        return fallbacks
    if not baseline['output_hash'] or read_output is None:
        return {}

    # A source review updates SQLite, not the physical file. Its baseline
    # records the output hash and each revision *before* that import. Check
    # both the reviewed file and the later file after unrelated edits.
    output = registry.parse(recipe['template_type'], read_output(), config)
    observed = {u.key: u.source if u.target is None else u.target for u in output.units}
    if observed.keys() != values.keys():
        return {}
    before = {}
    changed = False
    for key in values:
        entry = entries[key]
        previous = snapshot['revisions'].get(str(entry['id']))
        fallback = observed[key] if key in fallbacks else None
        state = _review_value(entry, history, previous, fallback)
        if state is None:
            return {}
        before[key] = state[0]
        if fallback is not None and fallback != values[key]:
            changed = True
            values[key] = fallback
            fallbacks[key] = state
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
    history = {}
    for row in package.sections['translator_editor_history']:
        if row['revision'] is not None:
            key = row['entry_id'], row['revision'] - 1
            history[key] = row if key not in history else None  # ambiguous before-image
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
                or source['sha256'] != baseline['source_hash']
                or name not in layouts or layouts[name] != baseline['recipe_hash']
                or not any(e['target_text'] is None for e in entries[original].values())
                or not any(e['target_text'] is not None for e in entries[original].values())):
            continue
        raw = read_checked(archive, archive.getinfo('project/' + key), source, maximum=MAX_DOCUMENT_BYTES)

        def read_output():
            return read_checked(archive, archive.getinfo('project/output/' + key), output, maximum=MAX_DOCUMENT_BYTES)

        try:
            rows = _verified_rows(registry, raw, recipe, baseline, output['sha256'], entries[original], history, read_output)
        except PackageError:
            raise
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
