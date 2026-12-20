"""One inert project navigation target, never a URL or write command."""
from scriptneko.services.edits import EditError
from .ai_assistant_tools import integer


MODULES = ('dialogues', 'tasks', 'translation', 'characters', 'glossary', 'statistics', 'graphics')
FIELDS = {'dialogue': ('document_id', 'entry_id'), 'document': ('document_id',),
          'graphic': ('graphic_id',), 'task': ('task_id',), 'module': ('module',)}


def validate(target, facts, modules):
    if target is None:
        return None
    from .ai_assistant import fields, identity
    if type(target) is not dict or type(target.get('kind')) is not str or target['kind'] not in FIELDS:
        raise EditError('response_invalid', 'Unknown assistant navigation target')
    if type(modules) not in (list, tuple) or any(type(name) is not str or name not in MODULES for name in modules):
        raise EditError('response_invalid', 'Invalid assistant navigation module ceiling')
    kind = target['kind']
    fields(target, {'kind', *FIELDS[kind]})
    if kind == 'module':
        if type(target['module']) is not str or target['module'] not in MODULES or target['module'] not in modules:
            raise EditError('response_invalid', 'Assistant module navigation is unavailable')
        return dict(target)
    for name in ('document_id', 'graphic_id'):
        if name in target:
            identity(target[name])
    for name in ('entry_id', 'task_id'):
        if name in target:
            integer(target[name])
    dialogues, documents, graphics, tasks = [], [], [], []
    for value in facts.values():
        if type(value) is not dict or value.get('unavailable'):
            continue
        dialogues.extend(item for item in value.get('dialogues', []) if type(item) is dict)
        documents.extend(item for item in value.get('documents', []) if type(item) is dict)
        graphics.extend(item for item in value.get('graphics', []) if type(item) is dict)
        tasks.extend(item for item in value.get('tasks', []) if type(item) is dict)
        if type(value.get('graphic')) is dict:
            graphics.append(value['graphic'])
        if type(value.get('task')) is dict:
            tasks.append(value['task'])
    if kind == 'dialogue':
        known = any(row.get('document_id') == target['document_id'] and row.get('id') == target['entry_id'] for row in dialogues)
    elif kind == 'document':
        known = (any(row.get('document_id') == target['document_id'] for row in dialogues)
                 or any(row.get('id') == target['document_id'] for row in documents))
    elif kind == 'graphic':
        known = any(row.get('id') == target['graphic_id'] for row in graphics)
    else:
        known = any(row.get('id') == target['task_id'] for row in tasks)
    if not known:
        raise EditError('response_invalid', 'Assistant navigation requires supplied project evidence')
    return dict(target)
