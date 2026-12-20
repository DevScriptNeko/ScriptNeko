"""Resolve only saved project identities under current read permissions."""
from scriptneko.domain.ai_assistant_navigation import validate
from scriptneko.domain.module_access import module_allowed
from scriptneko.paths import components
from .edits import Actor, EditError


def resolve(work, row, target):
    modules = row['context'].get('navigation_modules', [])
    target = validate(target, row['facts'], modules)
    if target is None:
        return None
    kind = target['kind']
    module = target['module'] if kind == 'module' else {
        'dialogue': 'dialogues', 'document': 'dialogues', 'graphic': 'graphics', 'task': 'tasks'}[kind]
    uid, pid = row['actor_id'], row['project_id']
    if module not in modules or not module_allowed(work.connection, uid, pid, module):
        raise EditError('forbidden', 'Assistant navigation module is unavailable')
    if module == 'graphics':
        work.graphics.authorize(Actor(uid), pid)
    if module == 'tasks':
        work.tasks.authorize(Actor(uid), pid)
    result = dict(target, project_id=pid)
    if kind in {'dialogue', 'document'}:
        if kind == 'dialogue':
            saved = work.connection.execute('''SELECT d.file_key FROM documents d
                JOIN translator_editor_entries e ON e.document_id=d.id
                WHERE d.project_id=? AND d.id=? AND e.id=?''',
                (pid, target['document_id'], target['entry_id'])).fetchone()
        else:
            saved = work.connection.execute('SELECT file_key FROM documents WHERE project_id=? AND id=?',
                (pid, target['document_id'])).fetchone()
        if saved is None:
            raise EditError('not_found', 'Assistant navigation document is no longer available')
        try:
            key = saved['file_key']
            if not 1 <= len(key) <= 1024 or '/'.join(components(key)) != key:
                raise ValueError()
            key.encode('utf-8')
        except (ValueError, UnicodeError):
            raise EditError('not_found', 'Assistant navigation file identity is unavailable') from None
        result['file_key'] = key
    elif kind == 'graphic':
        saved = work.connection.execute('SELECT id FROM project_graphics WHERE project_id=? AND id=? AND purged=0',
            (pid, target['graphic_id'])).fetchone()
        if saved is None:
            raise EditError('not_found', 'Assistant navigation graphic is no longer available')
    elif kind == 'task':
        saved = work.connection.execute('SELECT id FROM translator_tasks WHERE project_id=? AND id=?',
            (pid, target['task_id'])).fetchone()
        if saved is None:
            raise EditError('not_found', 'Assistant navigation task is no longer available')
    return result
