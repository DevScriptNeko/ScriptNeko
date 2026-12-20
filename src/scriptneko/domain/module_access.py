"""Restrictive module ceilings shared by services, live delivery and presentation.

These checks never grant project membership or an action role. Callers retain
their existing resource, guest, paid-AI and revision policies.
"""

import json


MODULES = ('dialogues', 'tasks', 'translation', 'characters', 'glossary',
           'statistics', 'graphics', 'movies', 'chat', 'ai_chat', 'notes')
PROJECT_MODULES = tuple(name for name in MODULES if name not in {'graphics', 'chat'})
LEGACY_FLAGS = {'graphics': ('allow_graphics', False), 'chat': ('allow_chat', True)}


def decode_modules(raw, names=MODULES):
    """An absent policy preserves established access; malformed data denies it."""
    if raw is None:
        return dict.fromkeys(names, True)
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Repeated module setting')
            result[key] = value
        return result
    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (TypeError, ValueError, RecursionError):
        return None
    # A previously configured ceiling must not silently grant a new permission.
    # Accept only the complete previous schema. Writes still require all keys.
    if (names in (MODULES, PROJECT_MODULES) and type(value) is dict
            and set(value) == set(names) - {'movies'}):
        value['movies'] = False
    if (type(value) is not dict or set(value) != set(names)
            or any(type(value[name]) is not bool for name in names)):
        return None
    return value


def project_modules(connection, project_id, *, metadata=None):
    if metadata is None:
        row = connection.execute(
            'SELECT metadata FROM projects WHERE id=? AND metadata IS NOT NULL',
            (project_id,),
        ).fetchone()
        if row is None:
            return dict.fromkeys(MODULES, False)
        try:
            metadata = json.loads(row[0])
        except (TypeError, ValueError, RecursionError):
            return dict.fromkeys(MODULES, False)
    if type(metadata) is not dict:
        return dict.fromkeys(MODULES, False)
    row = connection.execute(
        'SELECT modules FROM project_module_access WHERE project_id=?',
        (project_id,),
    ).fetchone()
    stored = decode_modules(row[0] if row else None, PROJECT_MODULES)
    if stored is None:
        return dict.fromkeys(MODULES, False)
    result = dict(stored)
    for name, (flag, default) in LEGACY_FLAGS.items():
        # Existing feature flags remain the only authority for these modules.
        result[name] = metadata.get(flag, default) is True
    return {name: result[name] for name in MODULES}


def account_modules(connection, user_id):
    if type(user_id) is not int or not 0 < user_id < 1 << 63:
        return dict.fromkeys(MODULES, False)
    user = connection.execute(
        'SELECT role,is_active FROM translator_users WHERE id=?', (user_id,),
    ).fetchone()
    if user is None or user[1] != 1:
        return dict.fromkeys(MODULES, False)
    if user[0] == 'admin':
        return dict.fromkeys(MODULES, True)
    row = connection.execute(
        'SELECT modules FROM account_module_access WHERE user_id=?', (user_id,),
    ).fetchone()
    return decode_modules(row[0] if row else None) or dict.fromkeys(MODULES, False)


def effective_modules(connection, user_id, project_id, *, metadata=None):
    project = project_modules(connection, project_id, metadata=metadata)
    # Guest authority is checked separately by its owning service. It cannot
    # borrow any account's ceilings, nor does this helper authorize a guest.
    account = (account_modules(connection, user_id) if user_id is not None
               else dict.fromkeys(MODULES, True))
    return {name: project[name] and account[name] for name in MODULES}


def module_allowed(connection, user_id, project_id, module, *, metadata=None):
    return (type(module) is str and module in MODULES
            and effective_modules(connection, user_id, project_id,
                                  metadata=metadata)[module])


def require_module(connection, user_id, project_id, module, *, metadata=None):
    from scriptneko.services.edits import EditError
    if not module_allowed(connection, user_id, project_id, module, metadata=metadata):
        raise EditError('forbidden', 'This module is unavailable for this account or project')

