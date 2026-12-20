# SPDX-License-Identifier: GPL-3.0-only
"""Add one precisely scoped bilingual effect table to the game database owner."""
from io import BytesIO
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .archive import _aliases, _size, _write
from .death_mark_effect_text import LOCALES, MAGIC, MAX_SIZE, NATIVE_ID, projected, split, validate_native
from .death_mark_ii_assets import UNITY
from .death_mark_locale_projection import LocaleOwner, VARIANT as LOCALIZED
from .freeze import mapping
from .letter_xml_archive import CabSidecarArchive
from .snapshot import same


ID = 'vn_unity_container:death-mark-ii-database-effects'
VARIANT = 'death-mark-ii-unity2022-en-ja-effects-v1'
EFFECT = 'secret-horror-effects'


class EffectTable(CabSidecarArchive):
    unity_version = UNITY

    @staticmethod
    def accepts(member):
        return (member.state.class_id, member.state.path_id) == (114, NATIVE_ID)


class EffectOwner(LocaleOwner):
    codec_id = ID

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.locals = LocaleOwner(cancellation)
        self.effects = EffectTable(cancellation)
        self.effects_config = {'variant': self.effects.variant}

    def validate_config(self, config):
        if dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the exact Death Mark II effects database')

    def open_effect(self, source):
        index = self.effects.inspect(source, self.effects_config)
        member, = index.members
        raw = BytesIO()
        self.effects.read_member(source, index, member.key, raw, self.effects_config)
        return index, member.key, raw.getvalue()

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        streams = self.streams(sources)
        core = self.locals.inspect(streams, {'variant': LOCALIZED}, context=context)
        _, _, native = self.open_effect(streams[self.story])
        raw = projected(native, context.source_locale)
        member = ArchiveMember(EFFECT, 'secret-horror-effects.textdata', len(raw))
        return ArchiveIndex(ID, (*core.members, member), (core, raw))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if not same(index, fresh):
            raise GameAssetError('snapshot', 'Death Mark II database effects or locale changed')
        return fresh

    def read_members(self, sources, index, keys, open_output, config, *, context):
        streams = self.streams(sources)
        core, effects = self.checked(streams, index, config, context).state
        if (type(keys) is not tuple or len(keys) > 4 or any(type(key) is not str for key in keys)
                or len(keys) != len(set(keys)) or not callable(open_output)):
            raise GameAssetError('key', 'Expected at most four distinct database members')
        for key in keys:
            index.member(key)
        for key in keys:
            if key == EFFECT:
                with open_output(key) as out:
                    if _size(out) or any(_aliases(out, source) for source in streams.values()):
                        raise GameAssetError('stream', 'Effect output must be empty and independent')
                    _write(out, effects)
            else:
                self.locals.read_members(streams, core, (key,), open_output,
                                         {'variant': LOCALIZED}, context=context)
        self.checked(streams, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, sinks = self.streams(sources), self.streams(outputs)
        core, original_effects = self.checked(streams, index, config, context).state
        changes = dict(mapping(replacements, 4))
        for key in changes:
            index.member(key)
        if any(_size(out) or any(_aliases(out, source) for source in streams.values()) for out in sinks.values()):
            raise GameAssetError('stream', 'Death Mark II outputs must be empty and independent')
        if any(any(_aliases(value, stream) for stream in (*streams.values(), *sinks.values()))
               for value in changes.values()):
            raise GameAssetError('stream', 'Database replacements must be separate from source and output')
        effect = changes.pop(EFFECT, None)
        if effect is None:
            self.locals.rebuild(streams, core, changes, sinks, {'variant': LOCALIZED}, context=context)
            return
        size = _size(effect)
        if not len(MAGIC) < size <= len(MAGIC) + 1 + MAX_SIZE:
            raise GameAssetError('limit', 'Death Mark II secret effect edit exceeds its byte budget')
        raw = self.effects.bundle._read(effect, 0, size)
        active, before = split(original_effects)
        try:
            requested, new = split(raw)
            if requested != active or active != LOCALES[context.source_locale]:
                raise FormatError('locale', 'Selected Death Mark II effect language changed')
            validate_native(before, new, active)
        except FormatError as error:
            raise GameAssetError('metadata', 'Invalid Death Mark II secret effect edit') from error
        with (TemporaryFile(mode='w+b') as story, TemporaryFile(mode='w+b') as scenario,
              TemporaryFile(mode='w+b') as final_story):
            pending = {self.story: story, self.scenario: scenario}
            self.locals.rebuild(streams, core, changes, pending, {'variant': LOCALIZED}, context=context)
            archive, member, existing = self.open_effect(story)
            if existing != before:
                raise GameAssetError('metadata', 'Native text or texture edit changed the effect table')
            self.effects.rebuild(story, archive, {member: BytesIO(new)}, final_story, self.effects_config)
            final = {self.story: final_story, self.scenario: scenario}
            verified = self.inspect(final, config, context=context)
            if verified.state[1] != raw or tuple(m.key for m in verified.members) != tuple(m.key for m in index.members):
                raise GameAssetError('metadata', 'Rebuilt secret effect table failed readback')
            self.checked(streams, index, config, context)
            for name, finished in final.items():
                finished.seek(0)
                for block in iter(lambda:finished.read(65536), b''):
                    _write(sinks[name], block)
