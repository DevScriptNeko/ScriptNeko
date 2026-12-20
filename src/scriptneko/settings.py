"""Typed boundaries for existing project, user and desktop settings.

Unknown fields remain with their owning adapter for compatibility. These records
validate the fields currently used by the host, without inventing new storage.
"""
from dataclasses import dataclass
import re
from scriptneko.paths import components


def boolean(data, key, default):
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f'{key} must be boolean')
    return value


@dataclass(frozen=True)
class ProjectSettings:
    folder: str
    allow_guest_edit: bool = False
    stats_public: bool = False
    allow_chat: bool = True

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get('folder'), str):
            raise ValueError('Project requires a folder')
        # Pure validation; no project lookup or directory creation.
        folder = data['folder']
        if len(components(folder)) != 1:
            raise ValueError('Invalid project folder')
        for name in ('download_allow_user', 'download_allow_guest'):
            if name in data:
                boolean(data, name, False)
        return cls(folder, boolean(data, 'allow_guest_edit', False),
                   boolean(data, 'stats_public', False), boolean(data, 'allow_chat', True))


@dataclass(frozen=True)
class UserSettings:
    user_id: int
    username: str
    role: str
    active: bool

    @classmethod
    def parse(cls, record):
        if type(record.get('id')) is not int or record['id'] < 1:
            raise ValueError('Invalid user ID')
        if not isinstance(record.get('username'), str) or not record['username']:
            raise ValueError('Invalid username')
        if record.get('role') not in {'admin', 'translator'} or record.get('is_active') not in (True, False, 0, 1):
            raise ValueError('Invalid account settings')
        return cls(record['id'], record['username'], record['role'], bool(record['is_active']))


@dataclass(frozen=True)
class DeviceSettings:
    geometry: str
    font_size: int
    background_opacity: int
    text_opacity: int

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError('Device settings must be an object')
        geometry = data.get('geometry', '520x300+80+80')
        if not isinstance(geometry, str) or not re.fullmatch(r'\d+x\d+(?:\+-?\d+|-\d+){2}', geometry):
            raise ValueError('Invalid desktop geometry')
        values = {}
        for name, default, low, high in [('font_size', 16, 6, 120), ('background_opacity', 75, 0, 100),
                                       ('text_opacity', 100, 0, 100), ('window_opacity', 100, 0, 100)]:
            value = data.get(name, default)
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f'Invalid {name}')
            values[name] = int(value)
        for name in ('show_speaker', 'show_source', 'show_navigation', 'show_copy_button',
                     'spellcheck', 'auto_expand_height', 'auto_hide_header'):
            if name in data:
                boolean(data, name, True)
        if 'spellcheck_language' in data:
            language = data['spellcheck_language']
            if (not isinstance(language, str) or len(language) > 63
                    or (language and not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', language))):
                raise ValueError('Invalid spellcheck_language')
        return cls(geometry, values['font_size'], values['background_opacity'], values['text_opacity'])
