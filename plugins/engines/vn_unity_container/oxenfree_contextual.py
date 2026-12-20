"""One-file contextual localization and dialogue packages for OXENFREE.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass, replace
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .oxenfree_assets import OxenfreeDialogueArchive, UNITY
from .oxenfree_dialogue import MAX_BYTES
from .oxenfree_dialogue_locale import OxenfreeDialogueLocale
from .oxenfree_localization import OxenfreeLocalizationReference, VARIANT as UI_VARIANT
from .serialized import SerializedArchiveCodec, VARIANT as NATIVE_VARIANT
from .snapshot import same

PACKAGE = 'vn_unity_container:oxenfree-contextual-text'
FORMAT = 'vn_unity_container:oxenfree-contextual-text'
VARIANT = 'oxenfree-unity6-contextual-desktop-v1'
MAGIC = b'SN-OXF-LOCALE\0\1'
DESKTOP = ('en','fr','it','de','es','zh-Hans','ru')
CONFIG = {'variant': VARIANT}
ROOT = 'OXENFREE_Data/'
UI_FILE = ROOT + 'resources.assets'
DIALOG_PATH = re.compile(ROOT + r'StreamingAssets/AssetBundles/[a-z0-9_.-]+\Z')
NATIVE_CONFIG = {'variant': NATIVE_VARIANT, 'unity_version': UNITY}
UI_PATHS = frozenset(range(577,589))


def codec_for(kind):
    if kind == b'd':
        return OxenfreeDialogueLocale(), OxenfreeDialogueLocale.variant
    if kind == b'u':
        return OxenfreeLocalizationReference(), UI_VARIANT
    raise FormatError('variant', 'Unknown OXENFREE projected text kind')


def header(kind, locale):
    if locale not in DESKTOP:
        raise FormatError('locale', 'Choose an OXENFREE desktop source language')
    return MAGIC + kind + bytes((DESKTOP.index(locale),))


def projection(raw):
    n = len(MAGIC)
    if type(raw) is not bytes or len(raw) <= n + 2 or raw[:n] != MAGIC or raw[n+1] >= len(DESKTOP):
        raise FormatError('variant', 'Expected a versioned OXENFREE language view')
    kind, locale = raw[n:n+1], DESKTOP[raw[n+1]]
    codec, variant = codec_for(kind)
    return codec, {'variant': variant, 'source_locale': locale}, raw[:n+2], raw[n+2:]


class OxenfreeContextText:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if dict(configuration(config)) != CONFIG:
            raise FormatError('config', 'Choose the exact OXENFREE contextual text format')

    def parse(self, raw, config):
        self.validate_config(config)
        codec, cfg, _, native = projection(raw)
        return replace(codec.parse(native, cfg), raw=raw, format_id=self.format_id)

    def render(self, document, translations, config):
        self.validate_config(config)
        codec, cfg, prefix, native = projection(document.raw)
        source = replace(document,raw=native,format_id=codec.format_id)
        return prefix + codec.render(source, translations, cfg)



@dataclass(frozen=True, slots=True)
class State:
    path: str
    index: ArchiveIndex
    kind: bytes
    locales: tuple[str, str]


def fail(code, message):
    raise GameAssetError(code, message)


def single(streams):
    try:
        captured = mapping(streams, 1)
    except ValueError as error:
        raise GameAssetError('sources', 'Expected one exact OXENFREE native source') from error
    if len(captured) != 1:
        fail('sources', 'Expected one exact OXENFREE native source')
    return captured


class OxenfreeContextPackage:
    api_version, version, codec_id, can_write = 2, '1.0.0', PACKAGE, True

    def __init__(self, cancellation=None):
        self.dialogue = OxenfreeDialogueArchive(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        try:
            if dict(configuration(config)) == CONFIG:
                return
        except (TypeError, ValueError):
            pass
        fail('config', 'Choose the exact OXENFREE contextual package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in DESKTOP:
            fail('context', 'Select an OXENFREE desktop source language')

    def child(self, path):
        if path == UI_FILE:
            return self.serialized, NATIVE_CONFIG, b'u'
        if DIALOG_PATH.fullmatch(path):
            return self.dialogue, {'variant': self.dialogue.variant}, b'd'
        fail('sources', 'Unknown OXENFREE contextual source filename')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        return self.inspect_source(single(sources), context)

    def inspect_source(self, sources, context):
        (path, stream), = sources.items()
        codec, cfg, kind = self.child(path)
        native = codec.inspect(stream, cfg)
        if kind == b'u':
            admitted = tuple(m for m in native.members if m.state.class_id == 114 and m.state.path_id in UI_PATHS)
            if len(admitted) != len(UI_PATHS):
                fail('variant', 'Pinned OXENFREE UI source must contain all 12 localization categories')
        else:
            admitted = native.members
            if len(admitted) != 1:
                fail('variant', 'Pinned OXENFREE dialogue bundle must contain exactly one script')
        width = len(header(kind, context.source_locale))
        members = tuple(ArchiveMember(m.key, m.name, m.size + width) for m in admitted)
        state = State(path, native, kind, (context.source_locale, context.target_locale))
        return ArchiveIndex(self.codec_id, members, state)

    def checked(self, sources, index, config, context):
        self.validate_context(config, context=context)
        if type(index) is not ArchiveIndex or type(index.state) is not State:
            fail('index', 'Unexpected OXENFREE contextual index')
        if index.state.locales != (context.source_locale, context.target_locale):
            fail('context', 'OXENFREE inspection context changed')
        fresh = self.inspect_source(sources, context)
        if not same(index, fresh):
            fail('index', 'OXENFREE source or context changed')
        return fresh

    def read_native(self, sources, index, member):
        codec, cfg, _ = self.child(index.state.path)
        dest = BytesIO()
        codec.read_member(sources[index.state.path], index.state.index, member.key, dest, cfg)
        return dest.getvalue()

    def read_member(self, sources, index, key, output, config, *, context):
        streams = single(sources)
        fresh = self.checked(streams, index, config, context)
        member = fresh.member(key)
        if _size(output) or _aliases(output, streams[fresh.state.path]):
            fail('streams', 'Use independent empty OXENFREE member output')
        raw = self.read_native(streams, fresh, member)
        text = header(fresh.state.kind, context.source_locale) + raw
        if len(text) != member.size:
            fail('conflict', 'OXENFREE native text size changed while reading')
        self.checked(streams, index, config, context)
        _write(output, text)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        src, dst = single(sources), single(outputs)
        try:
            incoming = mapping(replacements, 12)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid OXENFREE replacement map') from error
        fresh = self.checked(src, index, config, context)
        streams = [*src.values(), *dst.values(), *incoming.values()]
        path = fresh.state.path
        if set(src) != set(dst) or _size(dst[path]) or any(
                _aliases(a, b) for i, a in enumerate(streams) for b in streams[i+1:]):
            fail('streams', 'Use independent and empty native OXENFREE output streams')
        changes = {}
        expected = header(fresh.state.kind, context.source_locale)
        for key, source in incoming.items():
            member = fresh.member(key)
            size = _size(source)
            if not len(expected) < size <= MAX_BYTES + len(expected):
                fail('limit', 'Edited OXENFREE text exceeds its projected byte budget')
            raw = self.serialized.read(source, 0, size)
            if _size(source) != size or self.serialized.read(source, 0, size) != raw:
                fail('conflict', 'OXENFREE replacement changed during capture')
            if not raw.startswith(expected):
                fail('context', 'OXENFREE replacement must retain its original locale')
            try:
                codec, child_cfg, _, edited = projection(raw)
                old = codec.parse(self.read_native(src, fresh, member), child_cfg)
                after = codec.parse(edited, child_cfg)
                if [(u.key, u.speaker) for u in old.units] != [(u.key, u.speaker) for u in after.units]:
                    fail('variant', 'OXENFREE text identity or speaker changed')
                updates = {b.key:b.source for a, b in zip(old.units, after.units, strict=True) if a.source != b.source}
                if codec.render(old, updates, child_cfg) != edited:
                    fail('metadata', 'OXENFREE replacement changed protected native fields')
            except FormatError as error:
                raise GameAssetError('variant', 'Invalid OXENFREE localized replacement') from error
            changes[key] = BytesIO(edited)
        self.checked(src, index, config, context)
        codec, cfg, _ = self.child(path)
        codec.rebuild(src[path], fresh.state.index, changes, dst[path], cfg)
        self.checked(src, index, config, context)
