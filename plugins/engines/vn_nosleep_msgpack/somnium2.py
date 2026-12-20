# SPDX-License-Identifier: GPL-3.0-only
"""Read native PsyncA v35 speakers and edit the linked Somnium 2 text maps."""

from collections import defaultdict
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .binary import LIMIT, Refused
from .linked_package import Binding, FILENAME, LOCALES, LinkedPackage
from .linked_text import BASE, projection
from .psync_code import MAX_WIRE, SCENE_KEY, VM, constant, unwrap

ID = 'vn_nosleep_msgpack:somnium2-native-actors'
VARIANT = 'somnium2-psynca-v35-linked-local-text-v1'
ASSETS = 'AI_TheSomniumFiles2_Data/StreamingAssets/'
CODE = ASSETS + 'AutoGen/Scripts/'
MAX_FILES = 1024
MAX_SOURCES_BYTES = 64 * 1024**2


class LegacyVM(VM):
    instruction_width = 4


def load_code(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_WIRE:
        raise Refused('native script byte budget')
    wrapper = VM(raw)
    wrapper.value()
    header = VM(unwrap(raw[:wrapper.pos]))
    metadata = header.value()
    if (header.pos != len(header.data) or type(metadata) is not dict
            or set(metadata) != {'timeStamp', 'version'} or metadata['version'] != 35):
        raise Refused('native v35 script header')
    stamp = metadata['timeStamp']
    if type(stamp) is not tuple or len(stamp) != 2 or stamp[0] != 255 or len(stamp[1]) != 8:
        raise Refused('native v35 timestamp')
    body = LegacyVM(unwrap(raw[wrapper.pos:]))
    data = body.value()
    if body.pos != len(body.data) or type(data) is not dict or set(data) != {'typeInfos'}:
        raise Refused('native v35 script body')
    types = data['typeInfos']
    if type(types) is not dict:
        raise Refused('native v35 type directory')
    return types


def speaker_links(raw, check):
    links = defaultdict(set)
    try:
        for record in load_code(raw).values():
            check()
            if type(record) is not dict or type(record.get('methods')) is not dict:
                raise Refused('native v35 method directory')
            for method in record['methods'].values():
                if (type(method) is not dict or type(method.get('codes')) is not list
                        or type(method.get('values')) is not list):
                    raise Refused('native v35 method operands')
                codes, values = method['codes'], method['values']
                for i, (op, callee, argc, mode) in enumerate(codes):
                    if (op, argc, mode) != (23, 2, 0) or i < 4 or constant(values, callee) != 'Talk':
                        continue
                    actor, separator, label, args = codes[i - 4:i]
                    if (actor[0] != 7 or actor[2:] != (-1, -1) or separator != (1, -1, -1, -1)
                            or label[0] != 7 or label[2:] != (-1, -1) or args != (18, -1, 2, -1)):
                        continue
                    name, key = constant(values, actor[1]), constant(values, label[1])
                    if (type(name) is not str or not 0 < len(name.strip()) <= 80
                            or not name.isprintable() or type(key) is not str):
                        continue
                    match = SCENE_KEY.fullmatch(key)
                    if match:
                        links[match.groups()].add(name.strip())
    except (Refused, UnicodeError) as error:
        raise GameAssetError('variant', 'Somnium 2 PsyncA v35 script could not be verified') from error
    return links


class Somnium2LinkedPackage(LinkedPackage):
    codec_id = ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
                or config['variant'] != VARIANT or type(config['language']) is not str
                or config['language'] not in LOCALES):
            raise GameAssetError('config', 'Select an exact Somnium 2 native dialogue language')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in LOCALES[config['language']]:
            raise GameAssetError('context', 'Somnium 2 source locale does not match its exact local files')

    def roster(self, code, signature):
        with self.lock:
            if self.cache is not None and self.cache[0] == signature:
                return self.cache[1]
            merged = defaultdict(set)
            for data in code:
                self.check()
                for key, names in speaker_links(data, self.check).items():
                    merged[key].update(names)
            chapters = defaultdict(dict)
            for (scene, key), names in merged.items():
                if len(names) == 1:
                    chapters[scene][key] = next(iter(names))
            self.cache = signature, chapters
            return chapters

    def snapshot(self, sources, config, context):
        from .projection_cache import PrimitiveProjectionCache, inputs
        sources, config, context = inputs(sources, config, context, MAX_FILES)
        self.validate_context(config, context=context)
        prefix = ASSETS + 'Text/' + config['language'] + '/'
        if not isinstance(sources, Mapping) or not 2 <= len(sources) <= MAX_FILES:
            raise GameAssetError('sources', 'Somnium 2 needs bounded native text and PsyncA files')
        data, text, code = {}, [], []
        total = 0
        for name in sorted(sources):
            if name.startswith(prefix) and FILENAME.fullmatch(name[len(prefix):]):
                raw = self.read(sources[name], LIMIT)
                text.append(name)
            elif (name.startswith(CODE) and name.endswith('.code')
                  and FILENAME.fullmatch(name[len(CODE):-5])):
                raw = self.read(sources[name], MAX_WIRE)
                code.append(name)
            else:
                raise GameAssetError('sources', 'Unexpected Somnium 2 physical source path')
            total += len(raw)
            if total > MAX_SOURCES_BYTES:
                raise GameAssetError('limit', 'Somnium 2 source set exceeds its combined byte budget')
            data[name] = raw
        if not text or not code:
            raise GameAssetError('sources', 'Somnium 2 requires both native text and compiled scripts')
        signatures = {name: sha256(raw).digest() for name, raw in data.items()}
        signed = tuple(sorted(signatures.items()))
        cache_key = (self.codec_id, self.format.format_id, self.format.version,
                     type(self.format.base).__module__, type(self.format.base).__qualname__,
                     tuple(sorted(self.text_config.items())), tuple(sorted(config.items())),
                     (context.source_locale, context.target_locale), signed)
        with self.lock:
            cache = getattr(self, '_projection_cache', None)
            if type(cache) is not PrimitiveProjectionCache:
                cache = PrimitiveProjectionCache()
                self._projection_cache = cache
        rows = cache.get(cache_key)
        if rows is not None:
            self.check()
            members = []
            for key, scene, name, payload in rows:
                self.check()
                members.append(ArchiveMember(key, scene, len(payload), state=Binding(name)))
            return ArchiveIndex(self.codec_id, tuple(members), signed), data, {key: payload for key, _, _, payload in rows}
        roster = self.roster((data[name] for name in code), tuple(signatures[name] for name in code))
        members, projected, rows = [], {}, []
        for i, name in enumerate(text):
            self.check()
            scene, raw = name[len(prefix):], data[name]
            try:
                original = self.format.base.parse(raw, BASE)
                available = roster.get(scene, {})
                labels = {key: available[key] for _, key in original.state.entries if key in available}
                payload = projection(raw, labels)
            except FormatError as error:
                raise GameAssetError('layout', 'Somnium 2 native text map could not be verified') from error
            key = f'scene-{i:03d}'
            members.append(ArchiveMember(key, scene, len(payload), state=Binding(name)))
            projected[key] = payload
            rows.append((key, scene, name, payload))
        cache.put(cache_key, tuple(rows))
        return ArchiveIndex(self.codec_id, tuple(members), signed), data, projected
