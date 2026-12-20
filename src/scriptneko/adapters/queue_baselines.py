"""Read frozen initial progress, validated against the current source and entries."""
from hashlib import sha256
import json

from scriptneko.services.jobs import JobError
from .persistence.queue_baselines import BaselinesRepository


def recipe_digest(recipe):
    return sha256(json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def text_digest(text):
    return sha256(text.encode()).hexdigest()


def confirmed_units(baseline, digest, recipe, sources):
    """Validate frozen evidence against currently translated source units."""
    if not baseline or baseline.get('released'):
        return frozenset()
    if (baseline['issues'] or baseline['source_hash'] != digest
            or baseline['recipe_hash'] != recipe_digest(recipe)):
        raise JobError('adoption_conflict', 'Historical translation state needs review: use tools/queue_migration.py report')
    for uid, source in baseline['completed'].items():
        current = sources.get(uid)
        if not isinstance(current, str) or text_digest(current) != source:
            raise JobError('adoption_conflict', 'Saved translation changed after queue adoption; review the migration report')
    return frozenset(baseline['completed'])


def file_state(path, recipe, snapshot):
    """Project already authorized DB evidence without further database reads."""
    from .translation_jobs import source_digest
    if snapshot is None:
        return None
    baseline = snapshot['baseline']
    try:
        done = confirmed_units(baseline, source_digest(path), recipe.recipe, snapshot['sources'])
    except (JobError, OSError, ValueError):
        return dict(status='error', progress=0, error_code='adoption_conflict')
    total = baseline['total']
    return dict(status='completed' if len(done) == total else 'pending',
                progress=int(100 * len(done) / total) if total else 100, error=None)


class QueueBaselines:
    def __init__(self, runtime):
        self.runtime = runtime

    def read(self, project_id, key):
        with self.runtime.edit_work() as work:
            return BaselinesRepository(work.connection).get(project_id, key)

    def completed(self, project_id, key, digest, recipe, entries, *, connection=None):
        baseline = (BaselinesRepository(connection).get(project_id, key) if connection is not None
                    else self.read(project_id, key))
        sources = {uid: entry.get('source_text', '') for uid, entry in entries.items()
                   if entry.get('target_text') is not None}
        return confirmed_units(baseline, digest, recipe, sources)
