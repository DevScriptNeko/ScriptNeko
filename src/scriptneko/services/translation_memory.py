"""Authorized suggestions and a bounded, per-runtime cache of committed indexes."""
from collections import OrderedDict
from threading import RLock

from scriptneko.domain.translation_memory import MemoryIndex
from .edits import EditError
from .file_catalog import FileCatalog


class TranslationMemory:
    def __init__(self, work):
        self.work = work
        self._indexes = OrderedDict()
        self._lock = RLock()

    def suggest(self, actor, project_id, body, *, surface='editor'):
        if surface not in {'editor', 'review'}:
            raise EditError('invalid', 'Unknown translation memory surface')
        if not isinstance(body, dict) or set(body) - {'source', 'limit'}:
            raise EditError('invalid', 'Expected source and optional limit')
        source, limit = body.get('source'), body.get('limit', 5)
        if not isinstance(source, str) or len(source) > 10000:
            raise EditError('invalid', 'Source must contain at most 10000 characters')
        try:
            source.encode('utf-8')
        except UnicodeEncodeError as error:
            raise EditError('invalid', 'Source must be Unicode') from error
        if type(limit) is not int or not 1 <= limit <= 20:
            raise EditError('invalid', 'Limit must be an integer from 1 to 20')
        # Serialize index publication; score outside both the lock and transaction.
        # Authority, locales, generation and rows all come from one DB snapshot.
        with self._lock, self.work(surface=surface) as work:
            FileCatalog.authorize(work.memory, actor, project_id)
            context = work.memory.context(project_id)
            response = dict(success=True, project_id=project_id,
                            source_locale=context[0], target_locale=context[1])
            if not source.strip():
                return response | {'suggestions': []}
            exact = work.memory.exact(project_id, context, source)
            if exact and exact['target_text'].strip():
                return response | {'suggestions': [exact | {'similarity': 1.0, 'match_type': 'exact'}]}
            cached = self._indexes.get(project_id)
            if cached is None or cached[0] != context:
                index = MemoryIndex(work.memory.rows(project_id, context))
                self._indexes[project_id] = (context, index)
            else:
                index = cached[1]
            self._indexes.move_to_end(project_id)
            while len(self._indexes) > 16:
                self._indexes.popitem(last=False)
        return response | {'suggestions': index.suggest(source, limit)}
