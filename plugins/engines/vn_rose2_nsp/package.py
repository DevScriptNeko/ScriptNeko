"""Source-local name-table projection for a loose NSCRIPT! script package.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
import os
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .dialogue import MAX_METADATA, NspDialogue, VARIANT as FORMAT, display_names, envelope, split
from .native import LANGUAGES, MAX_BYTES, parse_native

ID = 'vn_rose2_nsp:script-set'
VARIANT = 'rose2-script-set-v1'
NAMES = 'RGD/script/compiled/_names.nsp'
SCENE = re.compile(r'RGD/script/compiled/(?:session1_[67]|session2_[1-3]|tutorial|script)\.nsp')
CHUNK = 65536


def fail(code, message):
    raise GameAssetError(code, message)


def alias(first, second):
    if first is second:
        return True
    try:
        return os.path.samestat(os.fstat(first.fileno()), os.fstat(second.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def read(stream, maximum):
    size = stream.seek(0, 2)
    if not 0 < size <= maximum:
        fail('limit', 'NScript member exceeds its native byte bound')
    stream.seek(0)
    blocks = []
    for offset in range(0, size, CHUNK):
        amount = min(CHUNK, size - offset)
        chunk = stream.read(amount)
        if type(chunk) is not bytes or len(chunk) != amount:
            fail('stream', 'Unexpected end of native script stream')
        blocks.append(chunk)
    return b''.join(blocks)


def write(output, raw):
    if output.seek(0, 2):
        fail('stream', 'NScript output must be empty')
    for offset in range(0, len(raw), CHUNK):
        block = raw[offset:offset + CHUNK]
        if output.write(block) != len(block):
            fail('stream', 'Incomplete NScript output write')


class NspScriptSet:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'locale'}
                or config['variant'] != VARIANT or type(config['locale']) is not str
                or config['locale'] != 'en'):
            fail('config', 'Select an explicit NScript script set and source locale')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        locales = {'en': 'en', 'jp': 'ja', 'cns': 'zh-CN', 'cnt': 'zh-TW'}
        if type(context) is not NativePackageContext or context.source_locale != locales[config['locale']]:
            fail('context', 'Project source must match the selected native NScript slot')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if (not isinstance(sources, Mapping) or not 2 <= len(sources) <= 32 or NAMES not in sources
                or any(type(name) is not str or (name != NAMES and not SCENE.fullmatch(name)) for name in sources)):
            fail('sources', 'Supply the native name table and compiled scene files')
        raw = {name: read(sources[name], MAX_BYTES) for name in sorted(sources)}
        try:
            prefix = envelope(display_names(parse_native(raw[NAMES]), config['locale']))
        except FormatError as error:
            raise GameAssetError('variant', 'Native NScript name table is invalid') from error
        if prefix.endswith(b'{}'):
            fail('variant', 'No unique source names were derived from the native name table')
        members, projected = [], {}
        for index, (name, data) in enumerate(raw.items()):
            key = f'script-{index:02d}'
            projected[key] = (name, data if name == NAMES else prefix + data)
            members.append(ArchiveMember(key, name, len(projected[key][1])))
        state = tuple((name, sha256(data).digest()) for name, data in raw.items())
        return ArchiveIndex(ID, tuple(members), state), projected, prefix

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        fresh, projected, prefix = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'The NScript files changed after inspection')
        return projected, prefix

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def open_output(_key):
            yield output
        self.read_members(sources, index, (key,), open_output, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        projected, _ = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(projected) or len(set(keys)) != len(keys)
                or any(type(key) is not str or key not in projected for key in keys)):
            fail('members', 'Expected unique known NScript member keys')
        for key in keys:
            with open_output(key) as target:
                if any(alias(target, source) for source in sources.values()):
                    fail('stream', 'NScript output aliases a native source')
                write(target, projected[key][1])

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        projected, prefix = self.checked(sources, index, config, context)
        if (not isinstance(outputs, Mapping) or set(outputs) != set(sources)
                or not isinstance(replacements, Mapping) or set(replacements) - set(projected)):
            fail('sources', 'NScript rebuild requires every original output name')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(alias(left, right) for i, left in enumerate(streams) for right in streams[i + 1:]):
            fail('stream', 'NScript source, replacement and output streams must be distinct')
        results = {}
        codec = NspDialogue()
        fmt = {'variant': FORMAT, 'locale': config['locale']}
        for key, (name, old) in projected.items():
            if name == NAMES:
                if key in replacements:
                    fail('read_only', 'The NScript name table is a read-only dependency')
                results[name] = old
                continue
            fmt['member'] = name.rsplit('/',1)[1][:-4]
            try:
                candidate = old if key not in replacements else read(replacements[key], MAX_BYTES + MAX_METADATA + 16)
                metadata, raw, _ = split(candidate)
                if metadata != prefix:
                    fail('conflict', 'Replacement altered the native speaker metadata')
                if candidate != old:
                    before, after = codec.parse(old, fmt), codec.parse(candidate, fmt)
                    earlier = {unit.key: unit.source for unit in before.units}
                    later = {unit.key: unit.source for unit in after.units}
                    if earlier.keys() != later.keys():
                        fail('integrity', 'Replacement changed native NScript unit identities')
                    changes = {key: target for key, target in later.items() if earlier[key] != target}
                    if codec.render(before, changes, fmt) != candidate:
                        fail('integrity', 'Replacement altered data outside qualified NScript text')
            except FormatError as error:
                raise GameAssetError('variant', 'Invalid NScript replacement structure') from error
            results[name] = raw
        for name, raw in results.items():
            write(outputs[name], raw)
