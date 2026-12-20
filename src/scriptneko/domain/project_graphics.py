"""Pure contracts for project graphics, immutable image versions and commands."""
from hashlib import sha256
import json
import re
import unicodedata

from scriptneko.languages import locale as language_locale
from scriptneko.paths import components
from scriptneko.services.edits import EditError
from scriptneko.text import unicode_text

MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_VERSIONS = 100
MAX_LOCALIZATIONS = 100
MAX_GLOBAL_BYTES = 64 * 1024 * 1024 * 1024
STATES = ('not_started', 'todo', 'in_progress', 'in_review', 'approved')
COLORS = ('purple', 'blue', 'green', 'yellow', 'red', 'pink', 'gray')


def identity(value):
    if not isinstance(value, str) or re.fullmatch('[a-f0-9]{32}', value) is None:
        raise EditError('invalid', 'Canonical graphics UUID required')
    return value


def revision(value):
    if type(value) is not int or not 0 <= value < (1 << 53):
        raise EditError('invalid', 'Nonnegative safe expected_revision required')
    return value


def fields(value, allowed, required=()):
    if type(value) is not dict or set(value) - set(allowed) or set(required) - set(value):
        raise EditError('invalid', 'Expected graphics command fields')
    return value


def text(value, name, maximum, *, required=False):
    if not unicode_text(value) or len(value) > maximum or '\0' in value:
        raise EditError('invalid', f'{name} must be Unicode text up to {maximum} characters')
    value = unicodedata.normalize('NFC', value).strip()
    if required and not value:
        raise EditError('invalid', f'{name} is required')
    return value


def locale(value):
    try:
        return language_locale(value)
    except (ValueError, TypeError):
        raise EditError('invalid', 'A supported canonical language code is required') from None


def game_path(value):
    if not unicode_text(value) or len(value) > 1024 or '\0' in value:
        raise EditError('invalid', 'game_path must be Unicode text up to 1024 characters')
    value = unicodedata.normalize('NFC', value)
    if value:
        try:
            components(value)
            if '\\' in value:
                raise ValueError()
        except ValueError:
            raise EditError('invalid', 'Use a safe relative game path') from None
    return value


def metadata(values):
    result = {}
    for name, maximum in (('name', 255), ('description', 10000), ('category', 80), ('source_text', 20000)):
        if name in values:
            result[name] = text(values[name], name, maximum, required=name == 'name')
    if 'game_path' in values:
        result['game_path'] = game_path(values['game_path'])
    if 'assigned_to' in values:
        user = values['assigned_to']
        if user is not None and (type(user) is not int or not 0 < user < (1 << 53)):
            raise EditError('invalid', 'An active project assignee ID or null is required')
        result['assigned_to'] = user
    return result


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                             separators=(',', ':')).encode()).hexdigest()


def page_query(value, *, listing=False):
    allowed = {'limit', 'offset'} | ({'q', 'locale', 'status', 'tag_id', 'assigned_to', 'category', 'archived', 'sort'} if listing else set())
    fields(value, allowed)
    result = {}
    for name, default, minimum, maximum in (('limit', 24, 1, 500 if listing else 100), ('offset', 0, 0, 1000000)):
        raw = value.get(name, default)
        if isinstance(raw, str) and raw.isascii() and raw.isdecimal() and len(raw) <= 7:
            raw = int(raw)
        if type(raw) is not int or not minimum <= raw <= maximum:
            raise EditError('invalid', f'Invalid {name}')
        result[name] = raw
    if listing:
        result.update(q=text(value.get('q', ''), 'q', 200), category=text(value.get('category', ''), 'category', 80))
        result['locale'] = locale(value['locale']) if 'locale' in value else None
        status = value.get('status', 'all')
        if status not in ('all', 'stale', *STATES):
            raise EditError('invalid', 'Invalid graphics status')
        result['status'] = status
        result['tag_id'] = identity(value['tag_id']) if value.get('tag_id') else None
        assignee = value.get('assigned_to', 'all')
        if isinstance(assignee, str) and assignee.isascii() and assignee.isdecimal() and len(assignee) <= 16:
            assignee = int(assignee)
        if assignee not in ('all', 'me', 'unassigned') and (type(assignee) is not int or not 0 < assignee < (1 << 53)):
            raise EditError('invalid', 'Invalid graphic assignee filter')
        result['assigned_to'] = assignee
        archived = value.get('archived', False)
        if archived in ('true', 'false'):
            archived = archived == 'true'
        if type(archived) is not bool:
            raise EditError('invalid', 'Boolean archived filter required')
        result['archived'] = archived
        order = value.get('sort', 'updated')
        if order not in ('updated', 'newest', 'oldest', 'name', 'size_asc', 'size_desc'):
            raise EditError('invalid', 'Invalid graphics sort')
        result['sort'] = order
    return result
