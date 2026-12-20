# SPDX-License-Identifier: GPL-3.0-only
"""Compose qualified Unbound initial UI with native dialogue/raster sources.

No physical source is owned by two packages. UI edits are applied to the
child's rebuilt SerializedFile, retaining its I2 and texture modifications.
"""
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import unpack_from
from tempfile import TemporaryFile
import sys

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext
from scriptneko.sdk import native_context_to_dict
from .archive import _aliases, _size
from .freeze import mapping, configuration
from .snapshot import same
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .unbound_initial_ui import UnboundInitialUi, VARIANT as UI_VARIANT, TAILS
from .unbound_literal_package import UnboundLiteralPackage, VARIANT as LITERAL
from .unbound_complete_graphics import UnboundCompleteGraphics
from .texture_package import VARIANT as GRAPHICS
from .unbound_plus_i2_composition import ASSET, RESOURCE

LITERAL_VARIANT = 'unbound-english-literals-images-initial-ui-v1'
GRAPHICS_VARIANT = 'unbound-images-initial-ui-v1'
STANDALONE_VARIANT = 'unbound-standalone-initial-ui-v1'
NATIVE_CONFIG = {'variant': SERIALIZED, 'unity_version': '2020.3.31f1'}
UI_CONFIG = {'variant': UI_VARIANT}
PREFIX = 'initial-ui/'
FILE_LIMIT = 512 * 1024**2
GROUP_LIMIT = 1024**3


def fail(code, message):
    raise GameAssetError(code, message)


def witness(stream):
    size = _size(stream)
    if not 0 <= size <= FILE_LIMIT:
        fail('limit', 'Native UI input exceeds its separate 512 MiB bound')
    digest = sha256()
    stream.seek(0)
    remaining = size
    while remaining:
        block = stream.read(min(65536, remaining))
        if type(block) is not bytes or not block or len(block) > remaining:
            fail('stream', 'Native UI source is incomplete')
        digest.update(block)
        remaining -= len(block)
    if _size(stream) != size:
        fail('conflict', 'Native UI source changed during capture')
    return size, digest.digest()


def copy(source, output):
    source.seek(0)
    remaining = _size(source)
    source.seek(0)
    while remaining:
        block = source.read(min(65536, remaining))
        if not block or len(block) > remaining or output.write(block) != len(block):
            fail('stream', 'Incomplete native UI output')
        remaining -= len(block)


def read_body(stream, size):
    """SDK streams deliberately reject large single reads."""
    stream.seek(0)
    result = bytearray()
    while len(result) < size:
        count = min(65536, size - len(result))
        block = stream.read(count)
        if type(block) is not bytes or len(block) != count:
            fail('stream', 'Incomplete native UI replacement')
        result.extend(block)
    if _size(stream) != size:
        fail('conflict', 'Native UI replacement extent changed')
    return bytes(result)


@dataclass(frozen=True)
class State:
    sources: tuple
    language: tuple
    config: object
    child: object
    native: object
    ui: tuple


class _UiPackage:
    api_version = 2
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1
    mode = None

    def config(self, config):
        try:
            cfg = configuration(config)
            if self.mode == 'literal':
                if cfg != {'variant': self.variant}:
                    fail('config', 'Select the native literal/image/UI variant')
                return cfg, ASSET, (ASSET, RESOURCE), UnboundLiteralPackage(), {'variant': LITERAL}
            keys = {'variant', 'asset_file'}
            if self.mode == 'graphics':
                keys |= {'resource_files', 'unity_version'}
            if set(cfg) != keys or cfg['variant'] != self.variant:
                fail('config', 'Select the separate native UI composition variant')
            asset = cfg['asset_file']
            if type(asset) is not str or not asset or len(asset) > 4096:
                fail('config', 'Invalid native UI asset name')
            if self.mode == 'standalone':
                return cfg, asset, (asset,), None, None
            if cfg['unity_version'] != '2020.3.31f1':
                fail('config', 'Native UI composition requires the qualified Unity build')
            resources = cfg['resource_files']
            if type(resources) is not tuple or not 1 <= len(resources) <= 16:
                fail('config', 'Expected bounded native sidecar names')
            if any(type(r) is not str or not r or len(r) > 4096 for r in resources):
                fail('config', 'Invalid native sidecar name')
            names = (asset,) + resources
            if len(set(names)) != len(names):
                fail('config', 'Native source names must be distinct')
            child_cfg = dict(cfg)
            child_cfg['variant'] = GRAPHICS
            return cfg, asset, names, UnboundCompleteGraphics(), child_cfg
        except (ValueError, KeyError, TypeError) as error:
            raise GameAssetError('config', 'Unstable native UI configuration') from error

    def validate_config(self, config):
        self.config(config)

    def validate_context(self, config, *, context):
        self.config(config)
        if native_context_to_dict(context)['source_locale'] != 'en':
            fail('context', 'Qualified native UI source locale is English')

    def capture(self, sources, config, context):
        cfg, asset, names, child, child_cfg = self.config(config)
        self.validate_context(cfg, context=context)
        try:
            streams = mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable native UI source map') from error
        if set(streams) != set(names):
            fail('sources', 'Native UI sources do not match the selected package')
        for pos, stream in enumerate(streams.values()):
            if any(_aliases(stream, other) for other in tuple(streams.values())[pos+1:]):
                fail('stream', 'Native UI sources must be independent')
        pins = tuple((name, *witness(streams[name])) for name in names)
        if sum(size for _, size, _ in pins) > GROUP_LIMIT:
            fail('limit', 'Native UI source group exceeds 1 GiB')
        if (set(sources) != set(streams)
                or any(sources[name] is not stream for name, stream in streams.items())):
            fail('conflict', 'Native UI source mapping changed during capture')
        return cfg, asset, streams, child, child_cfg, pins

    def inspect(self, sources, config, *, context):
        cfg, asset, streams, child, child_cfg, pins = self.capture(sources, config, context)
        native = SerializedArchiveCodec()
        index = native.inspect(streams[asset], NATIVE_CONFIG)
        child_index = child.inspect(streams, child_cfg, context=context) if child else None
        members = list(child_index.members) if child_index else []
        ui = []
        for member in index.members:
            if member.state.class_id != 114 or member.size < 28:
                continue
            at = index.state.data_offset + member.state.relative_offset
            header = native.read(streams[asset], at, 28)
            if unpack_from('<iq', header, 16) not in tuple((1, script) for script in TAILS):
                continue
            raw = native.read(streams[asset], at, member.size)
            try:
                UnboundInitialUi().parse(raw, UI_CONFIG)
            except Exception as error:
                raise GameAssetError('variant', 'Qualified UI script has an unknown native body') from error
            key = PREFIX + member.key
            ui.append((key, member.key))
            members.append(ArchiveMember(key, key + '.ui', member.size))
        if not ui:
            fail('variant', 'Selected source contains no qualified native UI objects')
        if len({m.key for m in members}) != len(members):
            fail('variant', 'Native child and UI member identities collide')
        if self.capture(sources, cfg, context)[-1] != pins:
            fail('conflict', 'Native UI sources changed during inspection')
        state = State(pins, tuple(native_context_to_dict(context).items()), cfg, child_index, index, tuple(ui))
        return ArchiveIndex(self.codec_id, tuple(members), state)

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('conflict', 'Native UI package snapshot changed')
        return fresh

    def body(self, streams, index, key, asset, child, child_cfg, context):
        keys = dict(index.state.ui)
        if key in keys:
            native = index.state.native
            member = native.member(keys[key])
            return SerializedArchiveCodec().read(streams[asset], native.state.data_offset + member.state.relative_offset, member.size)
        if child and key in {m.key for m in index.state.child.members}:
            result = BytesIO()
            child.read_member(streams, index.state.child, key, result, child_cfg, context=context)
            return result.getvalue()
        fail('unknown_member', 'Unknown native UI package member')

    def read_member(self, sources, index, key, output, config, *, context):
        self.read_members(sources, index, (key,), lambda unused: _Borrowed(output), config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        cfg, asset, streams, child, child_cfg, _ = self.capture(sources, config, context)
        if type(keys) not in (tuple, list):
            fail('unknown_member', 'Expected exact native UI member keys')
        original, selected = keys, tuple(keys)
        if any(type(k) is not str or k not in {m.key for m in fresh.members} for k in selected) or len(set(selected)) != len(selected):
            fail('unknown_member', 'Unknown or duplicate native UI member')
        ui_keys = dict(fresh.state.ui)
        child_keys = tuple(k for k in selected if k not in ui_keys)
        def checked_output(key):
            return _CheckedOutput(open_output(key), streams)
        if child_keys:
            child.read_members(streams, fresh.state.child, child_keys, checked_output, child_cfg, context=context)
        for key in selected:
            if key not in ui_keys:
                continue
            raw = self.body(streams, fresh, key, asset, child, child_cfg, context)
            with open_output(key) as output:
                if any(_aliases(output, s) for s in streams.values()) or _size(output) != 0:
                    fail('stream', 'Native UI projection output aliases its source')
                copy(BytesIO(raw), output)
        if tuple(original) != selected:
            fail('conflict', 'Native UI key sequence changed during callbacks')
        if set(sources) != set(streams) or any(sources[n] is not s for n,s in streams.items()):
            fail('conflict', 'Native UI source mapping changed during callbacks')
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources, index, config, context)
        cfg, asset, streams, child, child_cfg, pins = self.capture(sources, config, context)
        try:
            changes, sinks = mapping(replacements, len(fresh.members)+1), mapping(outputs, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable native UI replacement/output map') from error
        if set(sinks) != set(streams) or any(k not in {m.key for m in fresh.members} for k in changes):
            fail('sources', 'Unknown native UI replacement or output')
        all_streams = list(streams.values()) + list(changes.values()) + list(sinks.values())
        for pos, stream in enumerate(all_streams):
            if any(_aliases(stream, other) for other in all_streams[pos+1:]):
                fail('stream', 'Native inputs, replacements and outputs must be independent')
        if any(_size(sink) != 0 for sink in sinks.values()):
            fail('stream', 'Native UI outputs must be empty')
        frozen = {}
        for key, stream in changes.items():
            size = _size(stream)
            if size > FILE_LIMIT or sum(map(len, frozen.values())) + size > GROUP_LIMIT:
                fail('limit', 'Native UI replacement payloads exceed their bound')
            raw = read_body(stream, size)
            frozen[key] = raw
        ui_keys = dict(fresh.state.ui)
        ui_changes, child_changes = {}, {}
        for key, raw in frozen.items():
            if key not in ui_keys:
                child_changes[key] = BytesIO(raw)
                continue
            before = self.body(streams, fresh, key, asset, child, child_cfg, context)
            codec = UnboundInitialUi()
            try:
                old, new = codec.parse(before, UI_CONFIG), codec.parse(raw, UI_CONFIG)
                if tuple(u.key for u in old.units) != tuple(u.key for u in new.units):
                    fail('variant', 'Native UI literal identities changed')
                targets = {a.key:b.source for a,b in zip(old.units,new.units,strict=True) if a.source != b.source}
                if codec.render(old, targets, UI_CONFIG) != raw:
                    fail('variant', 'Native UI opaque data or controls changed')
            except GameAssetError:
                raise
            except Exception as error:
                raise GameAssetError('variant', 'Invalid native UI replacement') from error
            if raw != before:
                ui_changes[ui_keys[key]] = BytesIO(raw)
        with ExitStack() as stack:
            staged = {name:stack.enter_context(TemporaryFile()) for name in streams}
            if child:
                child.rebuild(streams, fresh.state.child, child_changes, staged, child_cfg, context=context)
            else:
                copy(streams[asset], staged[asset])
            if ui_changes:
                native = SerializedArchiveCodec()
                result_index = native.inspect(staged[asset], NATIVE_CONFIG)
                if [(m.key,m.state.path_id,m.state.class_id) for m in result_index.members] != [(m.key,m.state.path_id,m.state.class_id) for m in fresh.state.native.members]:
                    fail('variant', 'Child export changed native UI object identities')
                final = stack.enter_context(TemporaryFile())
                native.rebuild(staged[asset], result_index, ui_changes, final, NATIVE_CONFIG)
                staged[asset] = final
            self.checked(sources, index, config, context)
            def stable():
                if mapping(replacements, len(fresh.members)+1) != changes or mapping(outputs,17) != sinks:
                    fail('conflict', 'Native UI output/replacement maps changed')
                if set(sources) != set(streams) or any(sources[n] is not s for n,s in streams.items()):
                    fail('conflict', 'Native UI source mapping changed during rebuild')
                for key, stream in changes.items():
                    stream.seek(0)
                    if _size(stream) != len(frozen[key]):
                        fail('conflict', 'Native UI replacement size changed')
                    if read_body(stream, len(frozen[key])) != frozen[key]:
                        fail('conflict', 'Native UI replacement bytes changed')
            stable()
            for name, stream in staged.items():
                if _size(stream) > FILE_LIMIT:
                    fail('limit', 'Native UI composed output exceeds its 512 MiB bound')
            for name, stream in staged.items():
                sinks[name].seek(0)
                copy(stream, sinks[name])
            stable()
            self.checked(sources, index, config, context)


class _Borrowed:
    def __init__(self, stream): self.stream = stream
    def __enter__(self): return self.stream
    def __exit__(self, *args): return False


class _CheckedOutput:
    def __init__(self, manager, sources):
        self.manager, self.sources = manager, sources
    def __enter__(self):
        output = self.manager.__enter__()
        try:
            if any(_aliases(output, s) for s in self.sources.values()) or _size(output) != 0:
                fail('stream', 'Native child output must be empty and independent')
        except BaseException:
            self.manager.__exit__(*sys.exc_info())
            raise
        return output
    def __exit__(self, *args):
        return self.manager.__exit__(*args)


class UnboundUiLiteralPackage(_UiPackage):
    codec_id = 'vn_unity_container:unbound-literals-images-initial-ui'
    mode = 'literal'
    variant = LITERAL_VARIANT


class UnboundUiGraphicsPackage(_UiPackage):
    codec_id = 'vn_unity_container:unbound-images-initial-ui'
    mode = 'graphics'
    variant = GRAPHICS_VARIANT


class UnboundUiStandalonePackage(_UiPackage):
    codec_id = 'vn_unity_container:unbound-initial-ui'
    mode = 'standalone'
    variant = STANDALONE_VARIANT


class UnboundUiStandaloneArchive:
    """Single physical level uses the SDK archive contract, not a multi-file package."""
    api_version = 1
    batch_read_api_version = 1
    codec_id = 'vn_unity_container:unbound-initial-ui-archive'
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self.package = UnboundUiStandalonePackage()

    def validate_config(self, config):
        self.package.validate_config(config)

    def inputs(self, source, config):
        cfg, name, _, _, _ = self.package.config(config)
        return {name: source}, cfg, NativePackageContext('en', 'en')

    def inspect(self, source, config):
        inputs, cfg, context = self.inputs(source, config)
        nested = self.package.inspect(inputs, cfg, context=context)
        return ArchiveIndex(self.codec_id, nested.members, nested)

    def checked(self, source, index, config):
        current = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or not same(index, current)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('snapshot', 'Single-file native UI archive snapshot changed')
        return current.state

    def read_member(self, source, index, key, output, config):
        nested = self.checked(source, index, config)
        inputs, cfg, context = self.inputs(source, config)
        self.package.read_member(inputs, nested, key, output, cfg, context=context)

    def read_members(self, source, index, keys, open_output, config):
        nested = self.checked(source, index, config)
        inputs, cfg, context = self.inputs(source, config)
        self.package.read_members(inputs, nested, keys, open_output, cfg, context=context)

    def rebuild(self, source, index, replacements, output, config):
        nested = self.checked(source, index, config)
        inputs, cfg, context = self.inputs(source, config)
        name = next(iter(inputs))
        self.package.rebuild(inputs, nested, replacements, {name: output}, cfg, context=context)
