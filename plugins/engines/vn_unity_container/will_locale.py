# SPDX-License-Identifier: GPL-3.0-only
"""Pinned WILL localized PO projection with stable native names on letter units."""

from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
import json
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .snapshot import same
from .simple_textasset import decode, encode
from .will_archive import VARIANT as ARCHIVE
from .will_po import CONTROL, MAX_BODY, PROJECTION, VARIANT as ORIGINAL_FORMAT, WillPo, entries, quote, split
from .will_story_package import FILES, PREFIX, Snapshot, WillStoryPackage, fail


FORMAT = 'vn_unity_container:will-contextual-po-named'
PACKAGE = 'vn_unity_container:will-locale-native-letter-signs'
PO = {'variant': 'will-2017-contextual-po-named-v1'}
STORY = {'variant': 'will-locale-native-letter-signs-v1'}
SIGN = 'STRINGS.UI.LETTER.PERSON_SIGN_'
CONTEXT_PREFIX = 'STRINGS.DIALOG.CONTENT.'
LOCALES = {'en': 'eng-latn-us', 'fr': 'fra-fren-fr', 'es': 'esp-span-es', 'ru': 'rus-russ-ru',
           'pt-BR': 'por-latn-br', 'zh-Hant': 'cmn-hant-cn', 'zh-Hans':'cmn-hans-cn',
           'de':'deu-latn-de', 'ja':'jpn-jpan-jp', 'ko':'kor-hang-kr'}
DATA = PREFIX + 'data.bundle'
LEVELS = PREFIX + 'leveldata-retail.bundle'
ROLES = frozenset(('ci', 'st', 'yang', 'wzr', 'lw', 'jz', 'pi', 'psj', 'carlos', 'alicia', 'dh', 'zjm', 'jby', 'ying'))
CONFIG = {'variant': ARCHIVE, 'offset': 174}
ORIGINAL = {'variant': ORIGINAL_FORMAT}
PARTITIONS = {
    'zh-Hans': frozenset(('DIALOG.CONTENT.0045_R4',)),
    'de': frozenset(('DIALOG.CONTENT.0028_10', 'DIALOG.CONTENT.0035_05')),
    'ko': frozenset(('DIALOG.CONTENT.0045_R4',)),
    'ja': frozenset(('BASICDATA.CONFIG.LINE_WRAP_CJKV_BEGINNING_OF_LINE', 'DIALOG.CONTENT.0006_05',
        'DIALOG.CONTENT.0006_R3_1', 'DIALOG.CONTENT.0006_R3_2', 'DIALOG.CONTENT.0006_R3_3',
        'DIALOG.CONTENT.0012_R4', 'DIALOG.CONTENT.0016_05', 'DIALOG.CONTENT.0026_00',
        'DIALOG.CONTENT.0026_L4_1', 'DIALOG.CONTENT.0026_L4_2', 'DIALOG.CONTENT.0028_R4_7',
        'DIALOG.CONTENT.0040_00', 'DIALOG.CONTENT.0045_R4', 'DIALOG.CONTENT.0045_R4_4',
        'DIALOG.CONTENT.0052_00', 'DIALOG.CONTENT.0052_L5_2')),
}
NAME_MAGIC = b'SNWILL-NAMED\0'


def native_doc(raw, locale):
    if locale not in PARTITIONS:
        return WillPo().parse(raw, ORIGINAL)
    from scriptneko.sdk import Diagnostic, Document, Unit

    role_prefix, body, roles = split(raw)
    file = decode(body, max_script=MAX_BODY)
    starts = [hit.start() for hit in re.finditer(r'(?m)^msgctxt ', file.text)]
    if not starts or len(starts) > 20_000:
        raise FormatError('bounds', 'WILL localized native context count exceeds its exact budget')
    accepted, excluded = [], []
    for start, end in zip([0, *starts], [*starts, len(file.text)], strict=True):
        record = file.text[start:end]
        marker = re.match(r'^msgctxt "STRINGS\.([A-Za-z0-9_./?-]+)"', record)
        if marker and marker[1] in PARTITIONS[locale]:
            excluded.append(marker[1])
            continue
        suspect = []
        fields = entries(record, opaque_contexts=suspect)
        if suspect:
            raise FormatError('opaque_context', 'A new unstaged WILL native record has invalid syntax')
        accepted.extend(replace(entry, start=start + entry.start, end=start + entry.end) for entry in fields)
    keys = {entry.key for entry in accepted}
    if set(excluded) != PARTITIONS[locale] or len(excluded) != len(PARTITIONS[locale]) or len(keys) != len(accepted) or roles.keys() - keys:
        raise FormatError('metadata', 'WILL localized native damaged record inventory differs')
    units = tuple(Unit(entry.key, entry.source, speaker=roles.get(entry.key), order=i) for i, entry in enumerate(accepted))
    diagnostics = tuple(Diagnostic('opaque_context', 'Malformed original PO record remains byte-identical',
                                   'STRINGS.' + key, 'warning') for key in excluded)
    return Document(WillPo.format_id, raw, units, (role_prefix, file, tuple(accepted)), diagnostics)


def render_native(document, changes, locale):
    if locale not in PARTITIONS:
        return WillPo().render(document, changes, ORIGINAL)
    prefix, file, fields = document.state
    text = file.text
    for row in reversed(fields):
        target = changes.get(row.key, row.source)
        if target == row.source:
            continue
        encoded = quote(target)
        if CONTROL.findall(target) != CONTROL.findall(row.source):
            raise FormatError('controls', 'Keep the original WILL inline controls')
        original = text[row.start:row.end]
        newline = '\r\n' if original.endswith('\r\n') else '\n' if original.endswith('\n') else ''
        text = text[:row.start] + 'msgstr ' + encoded + newline + text[row.end:]
    output = prefix + encode(file, text, max_script=MAX_BODY)
    if [(u.key, u.source, u.speaker) for u in native_doc(output, locale).units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in document.units]:
        raise FormatError('roundtrip', 'WILL localized text and origin changed')
    return output


def sign_values(units):
    names = {u.key.removeprefix(SIGN).lower(): u.source for u in units if u.key.startswith(SIGN)}
    if (set(names) != ROLES or any(not value or not value.isprintable() or len(value) > 80 for value in names.values())):
        raise FormatError('metadata', 'WILL requires exactly its original bounded fourteen letter signatures')
    return names


class WillNamedPo:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def parse(self, raw, config):
        if not isinstance(config, Mapping) or dict(config) != PO:
            raise FormatError('config', 'Select the exact WILL named-context PO projection')
        if not raw.startswith(NAME_MAGIC):
            raise FormatError('metadata', 'WILL named PO requires its source ownership prefix')
        offset = len(NAME_MAGIC)
        length = int.from_bytes(raw[offset:offset+4], 'little')
        begin = offset + 4
        boundary = begin + length
        if not 2 <= length <= 150_000 or boundary >= len(raw):
            raise FormatError('bounds', 'WILL pinned letter owner projection has an invalid extent')
        try:
            metadata = json.loads(raw[begin:boundary])
        except (ValueError, RecursionError) as error:
            raise FormatError('metadata', 'Invalid original WILL letter owners') from error
        if type(metadata) is not dict or set(metadata) != {'locale', 'letters'}:
            raise FormatError('metadata', 'Invalid pinned WILL localized metadata')
        locale, letters = metadata['locale'], metadata['letters']
        if type(locale) is not str or locale not in LOCALES or type(letters) is not dict or any(
                type(k) is not str or type(v) is not str or v not in ROLES for k, v in letters.items()):
            raise FormatError('metadata', 'Invalid pinned WILL letter ownership binding')
        baseline = native_doc(raw[boundary:], locale)
        names = sign_values(baseline.units)
        if letters.keys() - {u.key for u in baseline.units}:
            raise FormatError('metadata', 'A WILL letter owner references an absent context')
        units = tuple(replace(u, speaker=names[letters[u.key]]) if u.key in letters else u
                      for u in baseline.units if not u.key.startswith(SIGN))
        return replace(baseline, format_id=FORMAT, raw=raw, units=units, state=(boundary, baseline, locale))

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if not same(checked, document) or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'WILL named PO snapshot is inconsistent')
        if translations.keys() - {unit.key for unit in checked.units}:
            raise FormatError('metadata', 'WILL authored letter signs must remain unchanged in this projection')
        boundary, native, locale = checked.state
        return checked.raw[:boundary] + render_native(native, translations, locale)


class WillNamedStory(WillStoryPackage):
    codec_id = PACKAGE

    def validate_config(self, config):
        if dict(configuration(config)) != STORY:
            fail('config', 'Select the exact WILL native letter-signature package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in LOCALES:
            fail('context', 'Select a qualified WILL native source language')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        sources = mapping(sources, 3)
        primary = PREFIX + 'localization.bundle.' + LOCALES[context.source_locale]
        if set(sources) != {primary, DATA, LEVELS}:
            fail('sources', 'Select the exact WILL localized PO, role and level bundles')
        values = tuple(sources.values())
        if any(_aliases(a, b) for index, a in enumerate(values) for b in values[index+1:]):
            fail('stream', 'WILL native story sources require independent streams')
        return primary, sources

    def inspect(self, sources, config, *, context):
        primary, sources = self.inputs(sources, config, context)
        facts = self.facts(sources)
        native = self.archive.inspect(sources[primary], CONFIG)
        if len(native.members) != 1 or not native.members[0].name.endswith('.textasset'):
            fail('variant', 'WILL expects one native PO TextAsset')
        member, = native.members
        output = BytesIO()
        self.archive.read_member(sources[primary], native, member.key, output, CONFIG)
        try:
            baseline = native_doc(output.getvalue(), context.source_locale)
            sign_values(baseline.units)
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'Invalid original WILL localized source') from error
        variants = {}
        for unit in baseline.units:
            variants.setdefault(unit.key.split('/', 1)[0], []).append(unit.key)
        data, levels = self.tables(sources[DATA], FILES[DATA]), self.tables(sources[LEVELS], FILES[LEVELS])
        actors = {row['NAMECODE'] for row in levels['BASICDATA']['PERSON']}
        if actors != ROLES | {'gap'}:
            fail('variant', 'WILL authored letter actor roster has changed')
        roles, letters = {}, {}

        def match(fields, identifier, code):
            if type(identifier) is not str or type(code) is not str:
                fail('metadata', 'WILL native actor references require text IDs')
            for key in variants.get(CONTEXT_PREFIX + identifier, ()):
                if fields.setdefault(key, code) != code:
                    fail('metadata', 'WILL native role keys have ambiguous authorship')

        for identifier, body in data['DIALOG']['CONTENT'].items():
            if body.get('PARAM1') == 'default':
                match(roles, identifier, body['PARAM2'])
        for key, level in levels.items():
            if not key.isdigit():
                continue
            for sentence in level['SENTENCE'].values():
                identifier, side = sentence['CONTENT_ID'], sentence['ID'][:1]
                if not identifier.startswith(key + '_'):
                    fail('metadata', 'WILL sentence and level identity differ')
                code = level.get(side + 'NAMECODE')
                if code is None:
                    continue
                if code not in ROLES:
                    fail('metadata', 'WILL native letter author has no original signature code')
                match(roles, identifier, code)
                # The original letter renderer conceals this author's sign.
                if (key, code) != ('0039', 'pi'):
                    match(letters, identifier, code)
        metadata = json.dumps(roles, sort_keys=True, separators=(',', ':')).encode('ascii')
        named = json.dumps({'locale': context.source_locale, 'letters': letters}, sort_keys=True,
                           separators=(',', ':')).encode('ascii')
        envelope = (NAME_MAGIC + len(named).to_bytes(4, 'little') + named + PROJECTION
                    + len(metadata).to_bytes(4, 'little') + metadata)
        if facts != self.facts(sources):
            fail('conflict', 'WILL original role sources changed during indexing')
        found = ArchiveMember(member.key, member.name, member.size + len(envelope))
        return ArchiveIndex(self.codec_id, (found,), Snapshot(native, envelope, facts))

    def read_member(self, sources, index, key, output, config, *, context):
        primary, values = self.inputs(sources, config, context)
        native = self.checked(sources, index, config, context)
        native.member(key)
        if any(_aliases(source, output) for source in values.values()):
            fail('stream', 'WILL projected output aliases its original bundle')
        _write(output, native.state.envelope)
        self.archive.read_member(values[primary], native.state.native, key, output, CONFIG)
        if self.facts(values) != native.state.facts:
            fail('conflict', 'WILL actor witness changed during projection')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        primary, sources = self.inputs(sources, config, context)
        native = self.checked(sources, index, config, context)
        replacements, outputs = mapping(replacements, 1), mapping(outputs, 3)
        if set(outputs) != set(sources):
            fail('sources', 'WILL native exports require the original three physical paths')
        sinks = tuple(outputs.values())
        if (any(_size(s) for s in sinks) or any(_aliases(a, b) for i, a in enumerate(sinks) for b in sinks[i+1:])
                or any(_aliases(a, b) for a in sources.values() for b in sinks)):
            fail('stream', 'WILL native exports require independent empty sinks')
        updated = {}
        codec = WillNamedPo()
        for key, stream in replacements.items():
            native.member(key)
            if any(_aliases(stream, other) for other in (*sinks, *sources.values())) or _size(stream) > 5 * 1024**2:
                fail('stream', 'WILL bundled localized body must be a bounded independent source')
            original = BytesIO()
            self.archive.read_member(sources[primary], native.state.native, key, original, CONFIG)
            stream.seek(0)
            after = stream.read()
            envelope = native.state.envelope
            if not after.startswith(envelope):
                fail('metadata', 'WILL native speaker ownership prefix changed')
            try:
                baseline, target = (codec.parse(raw, PO) for raw in (envelope + original.getvalue(), after))
                if [(u.key, u.speaker) for u in baseline.units] != [(u.key, u.speaker) for u in target.units]:
                    fail('metadata', 'WILL replacement changed source identities')
                changes = {x.key: y.source for x, y in zip(baseline.units, target.units, strict=True) if x.source != y.source}
                if codec.render(baseline, changes, PO) != after:
                    fail('metadata', 'WILL target changed a read-only native field')
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code, 'Invalid WILL named dialogue replacement') from error
            updated[key] = BytesIO(after[len(envelope):])
        self.archive.rebuild(sources[primary], native.state.native, updated, outputs[primary], CONFIG)
        for name in (DATA, LEVELS):
            source = sources[name]
            source.seek(0)
            while chunk := source.read(65536):
                if self.cancellation is not None:
                    self.cancellation.check()
                _write(outputs[name], chunk)
        if self.facts(sources) != native.state.facts:
            fail('conflict', 'WILL original source changed during rebuild')
