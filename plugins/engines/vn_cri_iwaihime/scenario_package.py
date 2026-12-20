# SPDX-License-Identifier: GPL-3.0-only
"""One locale projection with the original script and other locales kept intact."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from . import dialogue
from .cpk import read, size, write


PACKAGE = 'vn_cri_iwaihime:scenario-package'
VARIANT = 'iwaihime-steam-multilingual-scenario-v1'
SCRIPT = 'data/sn.bin'
LANGUAGES = tuple(f'data/l/{slot}.m' for slot in range(4))
SOURCES = (SCRIPT, *LANGUAGES)
KEY = 'messages'
NAME = 'scenario/messages.iwaihime'
LIMIT = 4 * 1024**2
DOC_CONFIG = {'variant': dialogue.VARIANT}


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    locale: str
    selected: str
    witnesses: tuple[bytes, ...]
    links: tuple[tuple[int, int | None], ...]


def bounded(stream):
    count = size(stream)
    if not 0 < count <= LIMIT:
        fail('limit', 'Iwaihime scenario exceeds the bounded native stream size')
    return read(stream, 0, count)


class IwaihimeScenario:
    api_version, version, can_write = 2, '1.0.0', True
    codec_id = PACKAGE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the pinned Iwaihime Steam scenario layout')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in dialogue.LOCALES:
            fail('locale', 'Iwaihime requires one of its supported native language slots')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if set(sources) != set(SOURCES):
            fail('sources', 'Select the Iwaihime script and its complete four-language group')
        original = {name: bounded(sources[name]) for name in SOURCES}
        locale = context.source_locale
        selected = LANGUAGES[dialogue.LOCALES[locale][0]]
        try:
            links = dialogue.script_links(original[SCRIPT])
            for name in LANGUAGES:
                dialogue.language(original[name])
            view = dialogue.projection(original[selected], links, locale)
        except FormatError as error:
            raise GameAssetError(error.code, 'Iwaihime native scenario does not match the selected format') from error
        if not links:
            fail('variant', 'No qualified Iwaihime message instructions were found')
        state = Snapshot(locale, selected, tuple(sha256(original[name]).digest() for name in SOURCES), links)
        return ArchiveIndex(self.codec_id, (ArchiveMember(KEY, NAME, len(view)),), state)

    def checked(self, sources, index, config, context):
        self.validate_context(config, context=context)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.locale != context.source_locale or set(sources) != set(SOURCES)):
            fail('snapshot', 'Expected the original Iwaihime language projection')
        raw = {name: bounded(sources[name]) for name in SOURCES}
        if tuple(sha256(raw[name]).digest() for name in SOURCES) != index.state.witnesses:
            fail('conflict', 'Iwaihime scenario changed after native indexing')
        state = index.state
        view = dialogue.projection(raw[state.selected], state.links, state.locale)
        if index.members != (ArchiveMember(KEY, NAME, len(view)),):
            fail('snapshot', 'Iwaihime native message projection has changed')
        return raw, view

    def read_member(self, sources, index, member_key, output, config, *, context):
        index.member(member_key)
        _, view = self.checked(sources, index, config, context)
        write(output, view)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        raw, original = self.checked(sources, index, config, context)
        if set(outputs) != set(SOURCES) or set(replacements) - {KEY}:
            fail('sources', 'Iwaihime rebuild requires the complete native output group')
        if KEY in replacements:
            view = bounded(replacements[KEY])
            try:
                codec = dialogue.IwaihimeMessageTable()
                before, after = (codec.parse(item, DOC_CONFIG) for item in (original, view))
                if tuple((unit.key, unit.speaker) for unit in before.units) != tuple((unit.key, unit.speaker) for unit in after.units):
                    fail('metadata', 'Iwaihime message identities or speaker operands changed')
                changes = {old.key: new.source for old, new in zip(before.units, after.units, strict=True)
                           if old.source != new.source}
                expected = codec.render(before, changes, DOC_CONFIG)
                if expected != view:
                    fail('metadata', 'Iwaihime export changed data outside the selected source text')
                raw[index.state.selected] = dialogue.unwrap(view)[-1]
            except FormatError as error:
                raise GameAssetError(error.code, 'Invalid replacement for the selected Iwaihime text') from error
        for name in SOURCES:
            write(outputs[name], raw[name])
