"""Per-runtime hook cache and cursor. All project state shares one lock."""
from threading import Lock, RLock
from scriptneko.domain.hook_matching import HookIndex
from .edits import EditError


class HookLookup:
    def __init__(self, load_pairs, changed, *, load_ids=None):
        self.load_pairs, self.changed, self.load_ids = load_pairs, changed, load_ids
        self._guard = Lock()
        self._locks, self._indexes, self._states, self._navigation = {}, {}, {}, {}

    def _lock(self, project_id):
        with self._guard:
            return self._locks.setdefault(project_id, RLock())

    def _index(self, project_id):
        if project_id not in self._indexes:
            self._indexes[project_id] = HookIndex(self.load_pairs(project_id))
            self._navigation[project_id] = tuple(pair['id'] for pair in self._indexes[project_id].pairs)
        return self._indexes[project_id]

    def translate(self, project_id, text):
        if not isinstance(text, str) or len(text) > 10000:
            raise EditError('invalid', 'Hook text must contain at most 10000 characters')
        if not text.strip():
            return dict(success=True, result=text, match='none')
        with self._lock(project_id):
            index = self._index(project_id)
            state = self._states.setdefault(project_id, dict(history=[], last_idx=-1))
            previous = state['last_idx']
            result = index.lookup(text, state)
            if state['last_idx'] != previous:
                self.changed(project_id)
            return result

    def snapshot(self, project_id):
        with self._lock(project_id):
            if project_id not in self._navigation:
                self._navigation[project_id] = (tuple(self.load_ids(project_id)) if self.load_ids else
                                                tuple(pair['id'] for pair in self.load_pairs(project_id)))
            return self._navigation[project_id], self._states.get(project_id, {}).get('last_idx', -1)

    def invalidate(self, project_id):
        with self._lock(project_id):
            self._indexes.pop(project_id, None)
            self._navigation.pop(project_id, None)
            self._states.pop(project_id, None)
            self.changed(project_id)
