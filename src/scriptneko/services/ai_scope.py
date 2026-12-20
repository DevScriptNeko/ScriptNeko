"""A private assistant turn cannot retain authority after a module is disabled.

Saved answers and provider exchanges are opaque: their content cannot be safely
redacted after generation. New turns freeze a ceiling of the content modules
available at admission; old turns use a conservative scope. This is additional
read isolation, never an account, project or paid-model grant.
"""

from scriptneko.domain.module_access import effective_modules
from scriptneko.services.edits import EditError


CONTENT_MODULES = ('dialogues', 'tasks', 'translation', 'characters', 'glossary',
                   'statistics', 'graphics')
CLASSIC_MODULES = tuple(name for name in CONTENT_MODULES if name != 'graphics')
TOOL_MODULES = {
    'list_documents': ('dialogues',),
    'recent_dialogues': ('dialogues',), 'search_dialogues': ('dialogues',),
    'dialogue_details': ('dialogues',), 'selected_dialogue': ('dialogues',), 'tag_catalog': ('dialogues',),
    'query_tagged_entries': ('dialogues',), 'list_tasks': ('tasks',),
    'task_details': ('tasks',), 'recent_activity': ('dialogues', 'tasks'),
    'weekly_progress': ('statistics',), 'project_summary': ('statistics',),
    'glossary': ('glossary',),
    **dict.fromkeys(('selected_graphic', 'selected_graphic_upload', 'list_graphics',
        'graphic_details', 'graphic_tag_catalog', 'graphic_upload_details',
        'graphic_image_edit_configuration', 'list_graphic_image_edits',
        'get_graphic_image_edit'), ('graphics',)),
}


def snapshot(connection, uid, pid):
    allowed = effective_modules(connection, uid, pid)
    return dict(version=1, modules=[name for name in CONTENT_MODULES if allowed[name]])


def _stored_scope(context):
    value = context.get('_module_scope')
    if (type(value) is not dict or set(value) != {'version', 'modules'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['modules']) is not list
            or any(type(name) is not str or name not in CONTENT_MODULES
                   for name in value['modules'])
            or len(set(value['modules'])) != len(value['modules'])):
        return None
    return set(value['modules'])


def tool_allowed(connection, uid, pid, name, *, context=None):
    required = TOOL_MODULES.get(name)
    if required is None:
        return False
    allowed = effective_modules(connection, uid, pid)
    if not all(allowed[module] for module in required):
        return False
    if context is not None and '_module_scope' in context:
        ceiling = _stored_scope(context)
        return ceiling is not None and set(required) <= ceiling
    return True


def row_allowed(connection, uid, pid, row):
    context, facts = row.get('context'), row.get('facts')
    if type(context) is not dict or type(facts) is not dict:
        return False
    exposed = set()
    for field, module in (('prompt', 'translation'),
            ('default_project_prompt', 'translation'), ('characters', 'characters'),
            ('story_context', 'characters'), ('glossary', 'glossary'),
            ('_graphic_image', 'graphics')):
        if context.get(field):
            exposed.add(module)
    for name, value in facts.items():
        if type(value) is not dict:
            return False
        if not value.get('unavailable'):
            required = TOOL_MODULES.get(name)
            if required is None:
                return False
            exposed.update(required)
            if name in {'dialogue_details','selected_dialogue'} and value.get('tasks'):
                exposed.add('tasks')
    if row.get('proposals') or row.get('tag_suggestions'):
        exposed.add('dialogues')
    if row.get('graphics_actions'):
        exposed.add('graphics')
    if '_module_scope' in context:
        required = _stored_scope(context)
        if required is None or not exposed <= required:
            return False
    else:
        # Earlier opaque answers may contain any classic project fact even if
        # the current evidence journal no longer makes that dependency visible.
        required = set(CLASSIC_MODULES) | exposed
    allowed = effective_modules(connection, uid, pid)
    return all(allowed[name] for name in required)


def require_row(connection, uid, pid, row):
    if not row_allowed(connection, uid, pid, row):
        raise EditError('forbidden', 'Assistant context contains a module that is no longer available')
