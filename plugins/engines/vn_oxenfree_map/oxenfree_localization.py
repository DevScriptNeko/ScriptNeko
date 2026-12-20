"""Pinned OXENFREE Unity 6 LocalizationReference texts.

Older format corroboration: OxfJpModKit 7bc5b213439bb7b9c8b4f5cbb8e79eb8b36fda5a
(MIT), used for structural facts only. Original ScriptNeko implementation.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import unpack_from

from scriptneko.sdk import Document, FormatError, Unit
from .death_mark_ii import packed, string
from .freeze import configuration, mapping
from .oxenfree_dialogue import CONTROLS, number
from .snapshot import same

FORMAT = 'vn_unity_container:oxenfree-localization-reference'
VARIANT = 'oxenfree-unity6-localization-reference-v1'
MAX_OBJECT = 8 * 1024**2
MAX_STRING = 8192
CATEGORIES = frozenset((
    'Characters', 'Choices', 'Credits', 'Interactables', 'Labels', 'Map',
    'MiscImageRef', 'NoteText', 'Notes', 'PieCharts', 'Stations', 'System',
))
LANGUAGES = {
    'af': 0, 'ar': 1, 'eu': 2, 'be': 3, 'bg': 4, 'cs': 7, 'da': 8, 'nl': 9,
    'en': 10, 'fi': 13, 'fr': 14, 'de': 15, 'el': 16, 'he': 17, 'hu': 18,
    'id': 20, 'it': 21, 'ja': 22, 'ko': 23, 'no': 26, 'pl': 27, 'pt': 28,
    'ro': 29, 'ru': 30, 'hr': 31, 'es': 34, 'sv': 35, 'th': 36, 'tr': 37,
    'uk': 38, 'vi': 39, 'zh-Hans': 40, 'zh-Hant': 41,
}
# These English values are also literal runtime lookup keys in the pinned edition.
# The Map keys come from LocalizedLabel.auto and the same owner's Text m_Text.
ENGLISH_ANCHORS = {
    'Characters': frozenset(('ALEX',)),
    'Map': frozenset((
        '202240654', '285554076', '323350722', '426819964', '490448024',
        '525472882', '579053615', '797332754', '896573595', '901', '901746325',
        '903', '904', '908888572', '941089158',
    )),
    'System': frozenset(('200022', '200023')),
}
# Preserve the three scene auto lookups that deliberately fall back to original text.
MAP_UNMATCHED_LOOKUPS = frozenset((
    '50d80c0d4728ba312e1b83554986dae6b5d0560689d1464db7aa5eceefaa7a03',
    'ff00bfc5570d7ed9625f07b62f4761b7de6f028fe775998c533290c37da38153',
    '07e131c9b7d9905e4b8f3aa83b6ca0dd031be44f12322a6b9944e4bdcb5e0a36',
))

SCALAR = re.compile(r'[^\x00\r\n\t]{1,128}\Z')


@dataclass(frozen=True, slots=True)
class Literal:
    key: str
    label: str
    text: str
    start: int
    end: int


def selected_literals(raw, language, *, omit_anchors=True):
    if (type(raw) is not bytes or not 44 <= len(raw) <= MAX_OBJECT or any(raw[:12])
            or unpack_from('<12xiiq', raw) != (1, 1, 425)):
        raise FormatError('variant', 'Expected the pinned OXENFREE LocalizationReference object')
    name, pos = string(raw, 28, 128)
    prefix = 'LocalizationReference_'
    if not name.startswith(prefix) or name[len(prefix):] not in CATEGORIES:
        raise FormatError('variant', 'Unknown OXENFREE localization category')
    category = name[len(prefix):]
    anchors = ENGLISH_ANCHORS.get(category, ()) if language == 10 and omit_anchors else ()
    count = number(raw, pos, 4000)
    pos += 4
    found, identifiers = [], set()
    for _ in range(count):
        label, pos = string(raw, pos, 1024)
        key, pos = string(raw, pos, 256)
        if not label or SCALAR.fullmatch(key) is None or key in identifiers:
            raise FormatError('variant', 'Unsupported or duplicate OXENFREE localization identifier')
        identifiers.add(key)
        field_count = number(raw, pos, 64)
        pos += 4
        selected = False
        for _ in range(field_count):
            current = number(raw, pos, 64)
            start = pos + 4
            text, pos = string(raw, start, MAX_STRING)
            if current == language and not selected:
                selected = True
                if text.strip() and key not in anchors:
                    found.append(Literal(key, label, text, start, pos))
    if pos != len(raw):
        raise FormatError('variant', 'Unparsed bytes remain in OXENFREE localization table')
    return tuple(found)


def checked_config(config):
    try:
        cfg = configuration(config)
        if set(cfg) == {'variant', 'source_locale'} and cfg['variant'] == VARIANT:
            return LANGUAGES[cfg['source_locale']]
    except (KeyError, TypeError, ValueError) as error:
        raise FormatError('config', 'Invalid OXENFREE localization configuration') from error
    raise FormatError('config', 'Select an installed OXENFREE localization language')


class OxenfreeLocalizationReference:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        checked_config(config)

    @staticmethod
    def parse_selected(raw, language):
        rows = selected_literals(raw, language)
        return Document(FORMAT, raw, tuple(Unit(row.key, row.text, order=i) for i,row in enumerate(rows)), rows)

    def parse(self, raw, config):
        return self.parse_selected(raw, checked_config(config))

    def render(self, document, translations, config):
        language = checked_config(config)
        try:
            targets = mapping(translations, 4000)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid OXENFREE localization translations') from error
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected an original OXENFREE localization document')
        original = self.parse_selected(document.raw, language)
        if not same(document, original) or set(targets) - {u.key for u in original.units}:
            raise FormatError('snapshot', 'Unknown OXENFREE localization edit')
        name, _ = string(original.raw, 28, 128)
        category = name.removeprefix('LocalizationReference_')
        anchors = ENGLISH_ANCHORS.get(category)
        blocked = set()
        if targets and language == 10 and anchors:
            blocked.update(sha256(row.text.strip().encode()).hexdigest()
                           for row in selected_literals(original.raw, language, omit_anchors=False)
                           if row.key in anchors)
            if category == 'Map':
                blocked.update(MAP_UNMATCHED_LOOKUPS)
        chunks, at, size = [], 0, len(original.raw)
        for row in original.state:
            new = targets.get(row.key, row.text)
            if new == row.text:
                continue
            if (type(new) is not str or len(new) > MAX_STRING or not new.strip() or '\x00' in new
                    or CONTROLS.findall(new) != CONTROLS.findall(row.text)):
                raise FormatError('controls', 'Keep the localization formatting controls', row.key)
            try:
                field = packed(new)
            except UnicodeError as error:
                raise FormatError('encoding', 'OXENFREE localization text must be UTF-8', row.key) from error
            if blocked and sha256(new.strip().encode()).hexdigest() in blocked:
                raise FormatError('lookup', 'This English text would shadow a native localization lookup', row.key)
            size += len(field) - (row.end - row.start)
            if size > MAX_OBJECT or len(field) > MAX_STRING + 4:
                raise FormatError('limit', 'OXENFREE localization text exceeds its aligned field budget', row.key)
            chunks.extend((original.raw[at:row.start], field))
            at = row.end
        if not chunks:
            return original.raw
        changed = b''.join((*chunks,original.raw[at:]))
        reopened = self.parse_selected(changed, language)
        if tuple((u.key,u.source) for u in reopened.units) != tuple(
                (u.key,targets.get(u.key,u.source)) for u in original.units):
            raise FormatError('variant', 'OXENFREE edits changed the admitted localization identity')
        return changed
