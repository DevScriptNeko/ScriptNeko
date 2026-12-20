# SPDX-License-Identifier: GPL-3.0-only
"""Detached one-carrier archive adapter for linked Silver Case contact labels."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
import json

from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.freeze import mapping
from plugins.vn_unity_container.grasshopper_message import locale_envelope
from plugins.vn_unity_container.grasshopper_native import GrasshopperSerialized, V15_VARIANT
from plugins.vn_unity_container.silver_case_contact import CONFIG as CONTACT_CONFIG, SilverCaseContactLabels
from plugins.vn_unity_container.silver_case_resources import CONTACTS
from plugins.vn_unity_container.silver_case_ui_package import externals, resolve
from plugins.vn_unity_container.v15_wire import Refusal
from scriptneko.sdk import JsonFormat
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .face_contact_names import PATHS, parse, rebuild

ID = 'vn_silver_case_face_names:linked-chapter-contact-text'
CONFIG = {'variant': 'steam-476650-english-face-contact-14-prefabs-v1'}
NATIVE = {'variant': V15_VARIANT, 'unity_version': '5.4.1p4'}
NAME = 'Visible-contact-names.json'
KEY = 'visible-contact-names'
MAX_PROJECTION = 256 * 1024
EN_ALIAS_WORDS = frozenset(('Akamimi', 'Red'))
SHA = '259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875'
SOURCE = 'TheSilverCase_Data/resources.assets'


class LinkedFaceJson(JsonFormat):
    format_id = 'vn_silver_case_face_names:linked-face-json'
    version = '1.0.0'


@dataclass(frozen=True)
class State:
    native: ArchiveIndex
    keys: tuple
    original: tuple
    edits_blocked_by_other_routes: frozenset
    payload: bytes


def fail(code, message):
    raise GameAssetError(code, message)


def projection(entries):
    rows = [{'id': key, 'name': title} for key, title in entries]
    return json.dumps(rows, ensure_ascii=False).encode('utf-8')


class SilverCaseFaceNamesArchive:
    api_version = 1
    version = '1.0.0'
    codec_id = ID
    can_write = True

    def __init__(self):
        self.native = GrasshopperSerialized()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the verified Silver Case English contact label layout')

    def inspect(self, source, config):
        self.validate_config(config)
        controls = EN_ALIAS_WORDS
        index = self.native.inspect(source, NATIVE)
        files = externals(index)
        if resolve(1, files) != 'globalgamemanagers.assets':
            fail('source', 'The face manager reference does not resolve to the original script table')
        originals, keys, entries, included = [], [], [], set()
        labels = SilverCaseContactLabels()
        for member in sorted(index.members, key=lambda member: member.state.path_id):
            item = member.state
            if item.path_id not in PATHS and item.path_id not in CONTACTS:
                continue
            raw = self.native.read(source, index.state.data_offset + item.relative_offset, item.size)
            if item.path_id in CONTACTS:
                if item.class_id != 49:
                    fail('source', 'Original contact list binding changed')
                controls |= frozenset(unit.source for unit in labels.parse(locale_envelope('en') + raw, CONTACT_CONFIG).units)
                continue
            if item.class_id != 114:
                fail('source', 'Original face manager class changed')
            try:
                rows = parse(raw)
            except (Refusal, UnicodeError) as error:
                raise GameAssetError('variant', 'Original face manager shape is unsupported') from error
            keys.append((item.path_id, member.key))
            originals.append((item.path_id, raw))
            for position, row in enumerate(rows):
                if row.name_en and row.name_en not in included:
                    entries.append((f'{item.path_id}:{position}', row.name_en))
                    included.add(row.name_en)
        if {path for path, _ in keys} != PATHS or len(entries) != 62 or included & controls:
            fail('source', 'Original face manager identities or title aliases differ')
        payload = projection(entries)
        state = State(index, tuple(keys), tuple(originals), controls, payload)
        return ArchiveIndex(ID, (ArchiveMember(KEY, NAME, len(payload)),), state)

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if index != fresh or index.state != fresh.state:
            fail('source', 'Original contact names changed since the workspace snapshot')
        return fresh.state

    def read_member(self, source, index, member_key, output, config):
        index.member(member_key)
        if _aliases(source, output):
            fail('stream', 'Contact label projection requires a separate output')
        _write(output, self.checked(source, index, config).payload)

    def rebuild(self, source, index, replacements, output, config):
        replacements = mapping(replacements, 1)
        state = self.checked(source, index, config)
        changes = {}
        if replacements:
            incoming = replacements.get(KEY)
            if incoming is None or any(_aliases(incoming, stream) for stream in (source, output)):
                fail('stream', 'Contact label replacement must match the one exact roster')
            size = _size(incoming)
            if not 0 < size <= MAX_PROJECTION:
                fail('limit', 'Contact labels exceed the projection limit')
            raw = self.native.read(incoming, 0, size)
            if _size(incoming) != size or self.native.read(incoming, 0, size) != raw:
                fail('source', 'Contact label projection changed while reading')
            try:
                projected = json.loads(raw)
                prior = json.loads(state.payload)
                edits = {}
                pairs = []
                for before, after in zip(prior, projected, strict=True):
                    if type(after) is not dict or set(after) != {'id', 'name'} or before['id'] != after['id']:
                        fail('identity', 'Contact label IDs and ordering must be preserved')
                    pairs.append((after['id'], after['name']))
                    edits[before['name']] = after['name']
                if projection(pairs) != raw:
                    fail('identity', 'Contact label projection must use the canonical host encoding')
                originals = dict(state.original)
                rebuilt = rebuild(originals, edits, state.edits_blocked_by_other_routes)
                changes = {key: BytesIO(rebuilt[path]) for path, key in state.keys if rebuilt[path] != originals[path]}
            except (Refusal, UnicodeError, ValueError, TypeError) as error:
                raise GameAssetError('variant', 'Keep the supported distinct, nonempty contact titles and layout') from error
        self.native.rebuild(source, state.native, changes, output, NATIVE)


def profile():
    return {'profile_id': 'profile_silver_case_face_names:windows-steam-476650-contact-labels',
            'version': '1.0.0', 'name': 'The Silver Case — English face-contact names',
            'engine': 'Exact Unity 5.4.1p4 FaceManager components', 'edition': 'Windows Steam app 476650',
            'source_locales': ['en'], 'vndb_id': 'v20032', 'sources': [
                {'name': SOURCE, 'sha256': SHA,
                 'archive': {'codec_id': ID, 'version': '1.0.0', 'config': dict(CONFIG)},
                 'rules': [{'pattern': NAME, 'kind': 'dialogue', 'codec': {'codec_id': LinkedFaceJson.format_id, 'version': '1.0.0',
                             'config': {'mapping': {'records': [{'each': True}],
                                 'id': {'mode': 'field', 'value': {'pointer': '/id'}},
                                 'sources': [{'pointer': '/name'}], 'targets': ['/name'],
                                 'target_mode': 'overwrite'}}}}]}]}
