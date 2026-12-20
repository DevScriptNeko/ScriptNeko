"""Exact Mermaid UnityFS storage for the optional English stock-relative profile."""

# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO
from struct import pack

from scriptneko.sdk import GameAssetError

from .archive import _aliases, _size, _write
from .circus_storage import BLOCK, HEADER, NODE, STORAGE, pack as lz4hc
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as FS_VARIANT
from .mermaid_conditional_en import MermaidConditionalEnglishPackage
from .mermaid_package import LOCALE, SCENE
from .mermaid_small_complete import MermaidSmallCompleteArchive
from .offset_archive import BoundedSlice


IMAGE = SCENE[:-4] + 'a035'
IMAGE_MEMBER = 'class-28/path-n4964995076320756520.raw.texture2d'
TEXT_SHA = '0053a668c0bd44762a19135ae1b7684683a2facd45d4ee0b90fb8b953d221c06'
IMAGE_SHA = 'e04ef347215cc0cad3cbbe434fa93e28b7959401cf716f2589135716c4643733'
SOURCES = {LOCALE: (2087948, TEXT_SHA), IMAGE: (4952572, IMAGE_SHA)}
MAX_OUTPUT = 16 * 1024**2
FS_CONFIG = {'variant': FS_VARIANT}


def require(condition, message):
    if not condition:
        raise GameAssetError('mermaid_compact', message)


def native(source, index):
    wrapped = index.state
    physical = BoundedSlice(source, len(wrapped.prefix), wrapped.native_size)
    bundle = PlainUnityFSArchiveCodec()
    state = bundle._inspect(physical, FS_CONFIG, private_node_limit=256 * 1024**2).state
    require(state.format == 8 and state.flags == 0x243 and not any(state.metadata[:16])
            and not any(state.header_padding + state.data_padding), 'Unsupported Mermaid UnityFS storage variant')
    return bundle, physical, state


def same_nodes(before, after):
    return [(node.flags, node.name) for node in before.nodes] == [(node.flags, node.name) for node in after.nodes]


def native_bytes(bundle, stream, state, node):
    return b''.join(bundle._plain_range(stream, state, node))


def compress_locale(source, revised, archive, config):
    before_index = archive.inspect(source, config)
    after_index = archive.inspect(revised, config)
    bundle, stock_stream, stock = native(source, before_index)
    _, target_stream, changed = native(revised, after_index)
    require(before_index.state.digest.hex() == TEXT_SHA
            and before_index.state.prefix == after_index.state.prefix, 'Wrong native Hazy source')
    if before_index.state.digest == after_index.state.digest:
        return revised.getvalue()
    require(len(stock.nodes) == len(changed.nodes) == 1 and same_nodes(stock, changed)
            and stock.nodes[0].offset == 0 and changed.nodes[0].offset == stock.expanded
            and len(stock.blocks) == 42 and all(block.flags == 3 for block in stock.blocks)
            and changed.nodes[0].size < MAX_OUTPUT and changed.expanded < MAX_OUTPUT,
            'Unsupported Hazy CAB lineage')
    after = changed.nodes[0]
    cab = native_bytes(bundle, target_stream, changed, after)
    require(len(cab) == after.size, 'Hazy CAB changed during compression')
    table = [STORAGE.pack(block.expanded, block.stored, block.flags) for block in stock.blocks]
    stock_stream.seek(stock.data_start)
    original = stock_stream.read(stock.data_end - stock.data_start)
    require(len(original) == sum(block.stored for block in stock.blocks), 'Hazy stock blocks were truncated')
    encoded_blocks = [original]
    for at in range(0, len(cab), BLOCK):
        archive.check()
        raw = cab[at:at+BLOCK]
        encoded = lz4hc(raw)
        if len(encoded) < len(raw):
            table.append(STORAGE.pack(len(raw), len(encoded), 3))
            encoded_blocks.append(encoded)
        else:
            table.append(STORAGE.pack(len(raw), len(raw), 0))
            encoded_blocks.append(raw)
    metadata = (bytes(16) + pack('>I', len(table)) + b''.join(table) + pack('>I', 1)
                + NODE.pack(stock.expanded, len(cab), after.flags) + after.name + b'\0')
    encoded = lz4hc(metadata)
    prefix = bytearray(stock.prefix)
    header = len(prefix) + len(stock.header_padding) + len(encoded)
    padding = bytes(-header % 16)
    total = header + len(padding) + sum(map(len, encoded_blocks))
    require(total <= MAX_OUTPUT, 'Hazy compact output exceeds its byte limit')
    HEADER.pack_into(prefix, stock.size_field, total, len(encoded), len(metadata), stock.flags)
    body = before_index.state.prefix + prefix + stock.header_padding + encoded + padding + b''.join(encoded_blocks)
    result = bytes(body) + bytes(-len(body) % 4)
    reopened = BytesIO(result)
    recovered = archive.inspect(reopened, config)
    _, readable, state = native(reopened, recovered)
    require(same_nodes(state, changed) and state.nodes[0].offset == stock.expanded
            and native_bytes(bundle, readable, state, state.nodes[0]) == cab,
            'Hazy compression changed the active native CAB')
    return result


class MermaidCompactEnglishPackage(MermaidConditionalEnglishPackage):
    codec_id = 'vn_unity_container:mermaid-hazy-linked-text-en-stock-compact'

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        require(set(outputs) == {SCENE, LOCALE}
                and not _aliases(outputs[SCENE], outputs[LOCALE])
                and not any(_size(out) or any(_aliases(out, source) for source in sources.values())
                            for out in outputs.values()), 'Mermaid compact outputs must be fresh independent streams')
        written = {SCENE: BytesIO(), LOCALE: BytesIO()}
        super().rebuild(sources, index, replacements, written, config, context=context)
        locale = compress_locale(sources[LOCALE], written[LOCALE], self.archive, self.configuration(LOCALE))
        _write(outputs[SCENE], written[SCENE].getvalue())
        _write(outputs[LOCALE], locale)


def copy_spans(name, original, revised, *, language='en'):
    if name == LOCALE:
        package = MermaidCompactEnglishPackage()
        archive = package.archive
        config = package.configuration(LOCALE)
    else:
        archive = MermaidSmallCompleteArchive()
        config = {'variant': archive.variant, 'offset': 188}
    old_index, new_index = (archive.inspect(stream, config) for stream in (original, revised))
    before, after = (native(stream, index)[2] for stream, index in ((original, old_index), (revised, new_index)))
    require(old_index.state.digest.hex() == SOURCES[name][1] and same_nodes(before, after)
            and old_index.state.prefix == new_index.state.prefix
            and [(m.key,m.name) for m in old_index.members] == [(m.key,m.name) for m in new_index.members],
            'Mermaid native member ownership differs')
    if name == LOCALE:
        first = package.objects(original, old_index, config)
        last = package.objects(revised, new_index, config)
        from .mermaid_package import LANGUAGES
        require(language in LANGUAGES, 'Unknown Mermaid locale')
        suffix = LANGUAGES[language]
        names = {'Hazy_Localization_' + suffix, 'Hazy_Script_' + suffix}
        require(first.keys() == last.keys() and {key for key in first if first[key] != last[key]} <= names
                and before.expanded == after.nodes[0].offset, 'Mermaid locale changes extend outside the selected language')
    else:
        for first, last in zip(old_index.members, new_index.members, strict=True):
            if first.name == IMAGE_MEMBER:
                continue
            stock_member, revised_member = BytesIO(), BytesIO()
            archive.read_member(original, old_index, first.key, stock_member, config)
            archive.read_member(revised, new_index, last.key, revised_member, config)
            require(stock_member.getbuffer() == revised_member.getbuffer(),
                    'A Mermaid graphic outside the qualified member changed')
    candidates = {}
    offset = config['offset']
    for block in before.blocks:
        previous = offset + block.physical
        original.seek(previous)
        data = original.read(block.stored)
        key = (block.expanded, block.flags, sha256(data).digest())
        candidates.setdefault(key, []).append((previous, data))
    spans, matched = [], 0
    for block in after.blocks:
        position = offset + block.physical
        revised.seek(position)
        data = revised.read(block.stored)
        options = candidates.get((block.expanded, block.flags, sha256(data).digest()), ())
        if not options:
            continue
        source, byte_exact = min(options, key=lambda value: abs(value[0]-position))
        require(data == byte_exact, 'Mermaid same-block digest differs in bytes')
        matched += 1
        if spans and (spans[-1][0] + spans[-1][2], spans[-1][1] + spans[-1][2]) == (source, position):
            old_source, old_target, old_size = spans[-1]
            spans[-1] = (old_source, old_target, old_size + block.stored)
        else:
            spans.append((source, position, block.stored))
    require(bool(spans) and (name != LOCALE or matched >= len(before.blocks)),
            'The Mermaid edited output does not retain its independently pinned stock blocks')
    return spans


INTRODUCTIONS = frozenset(('first_0002', 'first_0003'))
NATIVE_NAME_KEY = 'common_talker_000'
NATIVE_NAME = '[c10]Storyteller'


class MermaidAuthoredIntroEnglishPackage(MermaidCompactEnglishPackage):
    codec_id = 'vn_unity_container:mermaid-hazy-linked-text-en-stock-introductions'

    def speaker_bindings(self, scripts, names, editable, scene):
        previous = super().speaker_bindings(scripts, names, editable, scene)
        speaker = names.get(NATIVE_NAME_KEY)
        if speaker != NATIVE_NAME or not INTRODUCTIONS <= editable or previous.keys() & INTRODUCTIONS:
            raise GameAssetError('lineage', 'The stock Hazy Storyteller introductions differ from the qualified scope')
        return previous | dict.fromkeys(INTRODUCTIONS, speaker)
