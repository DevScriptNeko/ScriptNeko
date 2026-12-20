# SPDX-License-Identifier: GPL-3.0-only
"""Context-aware table carrier with an exact read-only loader witness."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from .archive import _aliases, _size, _write
from .hatoful_assets import HatofulAssets
from .root_letter_assets import bytes_at
from .snapshot import same
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .hatoful_localisation_unicode import COLUMNS, FORMAT, MAX_FILE, VARIANT, REVIEWED_SCENES, HatofulLocalisation

TABLE = 'hatoful_Data/StreamingAssets/LocalisationUnicode.txt'
WITNESS = 'hatoful_Data/Managed/Assembly-CSharp.dll'
WITNESS_SHA256 = '02ef391fb4086b66ede1096e1f6ae6c39747a54404dff6b3646abf68d87319a4'
PACKAGE = 'vn_unity_container:hatoful-runtime-localisation-package'
GRAPHICS_PACKAGE = 'vn_unity_container:hatoful-runtime-graphics'
PACKAGE_CONFIG = {'variant': 'hatoful-runtime-localisation-abi-v1'}
REVIEWED_PACKAGE_CONFIG = {'variant': 'hatoful-runtime-localisation-reviewed-scene-abi-v1'}
FORMAT_CONFIG = {'variant': 'hatoful-runtime-selected-column-v1'}
NAMEPLATE_CONFIG = {'variant': 'hatoful-runtime-selected-column-with-alarm-v1'}
REVIEWED_SCENE_CONFIG = {'variant': 'hatoful-runtime-selected-column-with-reviewed-scene-controls-v1'}
ALARM_UIDS = frozenset(f'bbl:1-2:&c=FF0000&Alarm&c=&:{line}' for line in (3, 4, 5))
ENVELOPE = b'SNHATOL1'


def fail(code, message):
    raise GameAssetError(code, message)


def capture(stream, limit):
    size = _size(stream)
    if not 1 <= size <= limit:
        fail('limit', 'Native Hatoful inputs exceed their size bounds')
    return b''.join(bytes_at(stream, 0, size))


def project(locale, raw):
    return ENVELOPE + locale.encode('ascii') + raw


def unproject(raw):
    start = len(ENVELOPE)
    if type(raw) is not bytes or not raw.startswith(ENVELOPE):
        raise FormatError('variant', 'Expected selected Hatoful table projection')
    locale = raw[start:start + 2].decode('ascii', 'replace')
    if locale not in COLUMNS:
        raise FormatError('locale', 'Unknown native Hatoful locale selection')
    return locale, raw[start + 2:]


class HatofulLocaleProjection:
    api_version = 1
    format_id = FORMAT + '-projected'
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (FORMAT_CONFIG, NAMEPLATE_CONFIG, REVIEWED_SCENE_CONFIG):
            raise FormatError('config', 'Select the native Hatoful locale projection')

    def parse(self, raw, config):
        self.validate_config(config)
        locale, payload = unproject(raw)
        variant = REVIEWED_SCENES if dict(config) == REVIEWED_SCENE_CONFIG else VARIANT
        document = HatofulLocalisation().parse(payload, {'variant': variant, 'locale': locale})
        if dict(config) in (NAMEPLATE_CONFIG, REVIEWED_SCENE_CONFIG):
            units = tuple(replace(unit, speaker='Alarm') if unit.key in ALARM_UIDS and unit.speaker is None
                          else unit for unit in document.units)
            document = replace(document, units=units)
        return replace(document, raw=raw, format_id=self.format_id)

    def render(self, document, translations, config):
        self.validate_config(config)
        locale, payload = unproject(document.raw)
        table = HatofulLocalisation()
        variant = REVIEWED_SCENES if dict(config) == REVIEWED_SCENE_CONFIG else VARIANT
        locale_config = {'variant': variant, 'locale': locale}
        if dict(config) in (NAMEPLATE_CONFIG, REVIEWED_SCENE_CONFIG):
            if not same(self.parse(document.raw, config), document):
                raise FormatError('snapshot', 'Hatoful nameplate differs from its native projection')
            native = table.parse(payload, locale_config)
        else:
            native = replace(document, raw=payload, format_id=FORMAT)
        rendered = table.render(native, translations, locale_config)
        return project(locale, rendered)


@dataclass(frozen=True)
class Snapshot:
    table_sha256: bytes
    context: tuple[str, str]
    variant: str


class HatofulTablePackage:
    api_version = 2
    codec_id = PACKAGE
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (PACKAGE_CONFIG, REVIEWED_PACKAGE_CONFIG):
            fail('config', 'Select the exact reviewed Hatoful native loader/table package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in COLUMNS:
            fail('context', 'Select an installed Hatoful source locale')

    def material(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != {TABLE, WITNESS} or _aliases(sources[TABLE], sources[WITNESS]):
            fail('sources', 'Provide the Unicode table and its independent original loader witness')
        raw = capture(sources[TABLE], MAX_FILE)
        witness = capture(sources[WITNESS], 8 * 1024**2)
        if sha256(witness).hexdigest() != WITNESS_SHA256:
            fail('edition', 'Exact reviewed loader witness required')
        HatofulLocalisation.table(raw)
        envelope = project(context.source_locale, raw)
        state = Snapshot(sha256(raw).digest(), (context.source_locale, context.target_locale), config['variant'])
        index = ArchiveIndex(PACKAGE, (ArchiveMember('0', 'LocalisationUnicode.txt', len(envelope)),), state)
        return index, envelope, witness

    def inspect(self, sources, config, *, context):
        return self.material(sources, config, context)[0]

    def read_member(self, sources, index, key, output, config, *, context):
        checked, envelope, _ = self.material(sources, config, context)
        if index != checked or index.state != checked.state or key != '0':
            fail('index', 'Unknown or changed native Hatoful projected member')
        if any(_aliases(output, source) for source in sources.values()) or _size(output):
            fail('streams', 'Use a separate empty native output stream')
        _write(output, envelope)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        checked, envelope, witness = self.material(sources, config, context)
        if index != checked or index.state != checked.state or set(outputs) != {TABLE, WITNESS} or set(replacements) - {'0'}:
            fail('index', 'Require the reviewed member set and both original native files')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]) or any(_size(o) for o in outputs.values()):
            fail('streams', 'Require independent source, replacement and empty output streams')
        _, original = unproject(envelope)
        table = original
        if '0' in replacements:
            projected = capture(replacements['0'], MAX_FILE + len(ENVELOPE) + 2)
            locale, table = unproject(projected)
            if locale != context.source_locale:
                fail('context', 'Replacement changed its source locale envelope')
            variant = REVIEWED_SCENES if dict(config) == REVIEWED_PACKAGE_CONFIG else VARIANT
            cfg = {'variant': variant, 'locale': locale}
            parser = HatofulLocalisation()
            before, after = parser.parse(original, cfg), parser.parse(table, cfg)
            if [(u.key, u.speaker) for u in before.units] != [(u.key, u.speaker) for u in after.units]:
                fail('metadata', 'Replacement changed its dictionary identities')
            changed = {new.key: new.source for old, new in zip(before.units, after.units, strict=True) if old.source != new.source}
            if parser.render(before, changed, cfg) != table:
                fail('metadata', 'Only the selected table column can change')
        if index.state != self.material(sources, config, context)[0].state:
            fail('conflict', 'Original inputs changed before writing')
        _write(outputs[TABLE], table)
        _write(outputs[WITNESS], witness)


class HatofulLocaleGraphics(HatofulAssets):
    codec_id = GRAPHICS_PACKAGE

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in COLUMNS:
            fail('context', 'Select an installed Hatoful source locale')

    def dialogue_name(self, assets, start, size):
        return None
