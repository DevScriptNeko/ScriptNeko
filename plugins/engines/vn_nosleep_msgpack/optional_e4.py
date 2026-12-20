# SPDX-License-Identifier: GPL-3.0-only
"""Optional native UI rows. No script linkage or runtime use is asserted."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from scriptneko.sdk import Document, ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from . import binary
from .additional_labels import layout
from .linked_package import ASSETS, Binding
from .linked_text import LinkedText, CONFIG, projection, split
from .mental_locks import MentalLockMap
from .nosleep_controlled import NativeMap
from .safe_roles import EnglishSafeText, LocalizedSafeText
from .timeline_roles import EnglishTimeline, LocalizedTimeline


TABLES = {
    'E4_escape_outa': ('1088d4f0d1fc753887c2fdb74d9d8f77d9612f100c41b964c0e74dd612af1e5c', 31),
    'E4_escape_moma': ('82a461e0d1b613bc2423f8d3f395b5083978195d348e6e8e8b9598234704ec80', 14),
    'E4_escape_common': ('ac1b5f420c525e2aaf7b606af5c0942f44b8abd636413d78f6b728646dbbade1', 4),
}
CHOICES = {digest: tuple(f'choice_{i:03d}' for i in range(1, count + 1))
           for digest, count in TABLES.values()}


class ChoiceText:
    """Delegate all other scenes to the exact 1.21 format."""

    def __init__(self):
        self.safe = self.parent()
        self.base = self.safe.base
        self.extra = LinkedText()
        self.extra.base = NativeMap()
        self.extra.base.map = MentalLockMap()
        self.extra.base.map.allowed = CHOICES.copy()

    @classmethod
    def validate_config(cls, config):
        if not isinstance(config, Mapping) or dict(config) != cls.text_config:
            raise FormatError('config', 'Select the optional unconfirmed E4 labels recipe')

    def select(self, raw):
        native, roles = split(raw)
        try:
            digest = layout(native)
        except (UnicodeError, binary.Refused) as exc:
            raise FormatError('format', 'Invalid No Sleep label map') from exc
        if digest not in CHOICES:
            return self.safe, self.safe.text_config
        if roles:
            raise FormatError('layout', 'Unexpected speaker in an unbound E4 table')
        return self.extra, CONFIG

    def parse(self, raw, config):
        self.validate_config(config)
        codec, options = self.select(raw)
        return replace(codec.parse(raw, options), format_id=self.format_id)

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('contract', 'Unexpected No Sleep document')
        codec, options = self.select(document.raw)
        return codec.render(replace(document, format_id=codec.format_id), replacements, options)


class EnglishChoices(ChoiceText, EnglishSafeText):
    parent = EnglishSafeText
    format_id = 'vn_nosleep_msgpack:optional-e4-english-text'
    text_config = {'variant': 'nosleep-v47-optional-e4-english-v1'}


class LocalizedChoices(ChoiceText, LocalizedSafeText):
    parent = LocalizedSafeText
    format_id = 'vn_nosleep_msgpack:optional-e4-localized-text'
    text_config = {'variant': 'nosleep-v47-optional-e4-localized-v1'}


class ChoicePackage:
    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        prefix = ASSETS + 'Text/' + config['language'] + '/'
        added = {prefix + k: k for k in ('E4_escape_common', 'E4_escape_moma')}
        if not isinstance(sources, Mapping) or len(sources) != 321 or not added.keys() <= sources.keys():
            raise GameAssetError('sources', 'Expected both optional E4 tables and the full timeline set')
        prior = {n: stream for n, stream in sources.items() if n not in added}
        index, data, projections = super().snapshot(prior, config, context)
        members = list(index.members)
        for path, scene in added.items():
            value = self.read(sources[path], binary.LIMIT)
            data[path] = value
            key = f'scene-{len(members):03d}'
            payload = projection(value, {})
            members.append(ArchiveMember(key, scene, len(payload), state=Binding(path)))
            projections[key] = payload
        actual = set()
        try:
            for m in members:
                digest = layout(data[m.state.source])
                if m.name not in TABLES and digest not in CHOICES:
                    continue
                if m.name not in TABLES or digest != TABLES[m.name][0]:
                    raise GameAssetError('layout', 'Optional E4 map does not match its source path')
                parsed = self.format.parse(projections[m.key], self.text_config)
                keys = tuple(k for _, k in parsed.state[0].state.entries if k.startswith('choice_'))
                if keys != CHOICES[digest] or any(u.speaker for u in parsed.units):
                    raise GameAssetError('layout', 'Unexpected optional E4 units or speaker')
                actual.add(m.name)
        except (FormatError, UnicodeError, binary.Refused) as exc:
            raise GameAssetError('layout', 'Invalid native E4 choice table') from exc
        if actual != TABLES.keys() or len(members) != 166:
            raise GameAssetError('sources', 'Required E4 tables are missing')
        signature = tuple(sorted((n, sha256(body).digest()) for n, body in data.items()))
        return ArchiveIndex(index.codec_id, tuple(members), signature), data, projections


class EnglishChoicePackage(ChoicePackage, EnglishTimeline):
    codec_id = 'vn_nosleep_msgpack:optional-e4-english-package'
    text_type = EnglishChoices
    text_config = EnglishChoices.text_config


class LocalizedChoicePackage(ChoicePackage, LocalizedTimeline):
    codec_id = 'vn_nosleep_msgpack:optional-e4-localized-package'
    text_type = LocalizedChoices
    text_config = LocalizedChoices.text_config
