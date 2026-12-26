"""Kunado's English XP3 dictionaries with a locally derived speaker projection.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, FormatError, GameAssetError

from .archive import MAX_MEMBERS, _aliases, _write
from .kunado_dictionary import MAX_BYTES as MAX_DICTIONARY
from .kunado_linked_dictionary import META_MAX, assignments, encode_links, envelope, identities, split
from .kunado_package import KunadoEnglishPackage, fail, kind, mapping, unchanged_mapping
from .kunado_package import Snapshot as NativeSnapshot

from .kunado_punctuation import PunctuationDictionary, VARIANT as PUNCTUATION_VARIANT
from .tlg5 import ADDITIVE_VARIANT, Tlg5OpaqueAdditive, Tlg5Rgba, VARIANT as TLG_VARIANT

CID = 'vn_kirikiri:kunado-linked-package'
MAX_SCENARIOS = 128
MAX_LINKS = 100000
MAX_PROJECTED_REPLACEMENTS = 64 * 1024 * 1024


@dataclass(frozen=True)
class Snapshot:
    base: ArchiveIndex
    metadata: tuple


class LinkedNativeKunado(KunadoEnglishPackage):
    def image_format(self, name):
        if name == 'system/Ham/assets/userconf/sectionbutton.tlg':
            return Tlg5Rgba(), {'variant': TLG_VARIANT}
        if name == 'system/Ham/assets/bookmark/img_nodata.tlg':
            return Tlg5OpaqueAdditive(), {'variant': ADDITIVE_VARIANT}
        return super().image_format(name)


class LinkedNativeKunadoPunctuation(LinkedNativeKunado):
    dictionary_type = PunctuationDictionary
    text_config = {'variant': PUNCTUATION_VARIANT}


class LinkedKunadoPackage:
    api_version = 2
    batch_read_api_version = 1
    version = '1.0.0'
    codec_id = CID
    can_write = True
    native_class = LinkedNativeKunado
    source_assignments = staticmethod(assignments)

    def __init__(self, cancellation=None):
        self.base = self.native_class(cancellation)

    validate_config = KunadoEnglishPackage.validate_config
    validate_context = KunadoEnglishPackage.validate_context

    def inspect(self, sources, config, *, context):
        original = self.base.inspect(sources, config, context=context)
        scripts = tuple(m.key for m in original.members
                        if m.name.startswith('scenario/main/') and m.name.endswith('.ks'))
        dictionaries = tuple(m.key for m in original.members if kind(m.name) == 'text')
        if not scripts or len(scripts) > MAX_SCENARIOS or len(dictionaries) > MAX_SCENARIOS:
            fail('variant', 'Expected bounded Kunado story and English dictionary members')
        if any(original.member(key).size > MAX_DICTIONARY for key in scripts + dictionaries):
            fail('limit', 'Kunado scenario or dictionary exceeds the native read budget')
        links, conflicts = {}, set()
        metadata = {}

        @contextmanager
        def collect(key):
            sink = BytesIO()
            yield sink
            data = sink.getvalue()
            try:
                if kind(original.member(key).name) == 'text':
                    scenario, keys = identities(data)
                    values = {name: links[(scenario, name)] for name in keys if (scenario, name) in links}
                    metadata[key] = encode_links(values)
                    if len(metadata[key]) > META_MAX:
                        fail('limit', 'Dictionary speaker metadata exceeds its byte bound')
                else:
                    for scenario, message, speaker in self.source_assignments(data):
                        ident = scenario, message
                        if len(links) + len(conflicts) >= MAX_LINKS:
                            fail('limit', 'Kunado speaker links exceed their aggregate bound')
                        if ident in conflicts:
                            continue
                        if ident in links and links[ident] != speaker:
                            del links[ident]
                            conflicts.add(ident)
                        else:
                            links[ident] = speaker
            except (FormatError, UnicodeError) as error:
                raise GameAssetError('variant', 'Kunado speaker metadata could not be derived safely') from error

        self.base.read_members(sources, original, scripts + dictionaries, collect, config, context=context)
        if not any(value != b'{}' for value in metadata.values()):
            fail('variant', 'No unambiguous Kunado speaker metadata matches the English dictionaries')
        members = tuple(replace(m, size=m.size + len(envelope(b'', metadata[m.key])))
                        if m.key in metadata else m for m in original.members)
        return ArchiveIndex(self.codec_id, members, Snapshot(original, tuple(metadata.items())))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot
                or type(index.state.base) is not ArchiveIndex or type(index.state.base.state) is not NativeSnapshot
                or index.state.base.state.variant != fresh.state.base.state.variant
                or fresh != index or fresh.state.metadata != index.state.metadata):
            fail('conflict', 'Kunado speaker projection changed')
        return fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        metadata = dict(fresh.state.metadata).get(member_key)
        if metadata is None:
            self.base.read_member(sources, fresh.state.base, member_key, output, config, context=context)
            return
        if any(_aliases(output, stream) for stream in sources.values()):
            fail('stream', 'Projected dictionary output aliases a source')
        sink = BytesIO()
        self.base.read_member(sources, fresh.state.base, member_key, sink, config, context=context)
        _write(output, envelope(sink.getvalue(), metadata), 0)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        metadata = dict(fresh.state.metadata)

        @contextmanager
        def output(key):
            with open_output(key) as projected:
                if key not in metadata:
                    yield projected
                else:
                    if any(_aliases(projected, stream) for stream in sources.values()):
                        fail('stream', 'Projected dictionary output aliases a source')
                    sink = BytesIO()
                    yield sink
                    _write(projected, envelope(sink.getvalue(), metadata[key]), 0)

        self.base.read_members(sources, fresh.state.base, member_keys, output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources, index, config, context)
        metadata = dict(fresh.state.metadata)
        original = mapping(replacements, MAX_MEMBERS)
        transformed, proofs = {}, []
        total = 0
        for key, stream in original.items():
            if key not in metadata:
                transformed[key] = stream
                continue
            if any(_aliases(stream, other) for other in [*sources.values(), *outputs.values()]):
                fail('stream', 'Replacement aliases a source or output')
            raw = self.base.stable_bytes(stream, MAX_DICTIONARY + META_MAX + 32)
            total += len(raw)
            if total > MAX_PROJECTED_REPLACEMENTS:
                fail('limit', 'Projected dictionary replacements exceed the aggregate budget')
            try:
                native, projected = split(raw)
            except FormatError as error:
                raise GameAssetError('variant', 'Kunado speaker metadata could not be derived safely') from error
            if metadata[key] != projected:
                fail('integrity', 'Replacement changed derived speaker metadata')
            proofs.append((stream, len(raw), sha256(raw).digest()))
            transformed[key] = BytesIO(native)
        self.base.verify_inputs(proofs)
        self.base.rebuild(sources, fresh.state.base, transformed, outputs, config, context=context)
        self.base.verify_inputs(proofs)
        unchanged_mapping(replacements, original, MAX_MEMBERS)



class LinkedKunadoPunctuationPackage(LinkedKunadoPackage):
    codec_id = 'vn_kirikiri:kunado-linked-punctuation-package'
    native_class = LinkedNativeKunadoPunctuation
