# SPDX-License-Identifier: GPL-3.0-only
"""Exact local nirvanA material BC6H fields on the qualified Unity 2020 carrier."""

from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import GameAssetError

from .bundle_textures import NodeStream, RangeReader
from .circus_storage import BLOCK, CONFIG, Patch
from .mermaid_large import MermaidLargeBundle
from .nosleep_hdr import accept_samples, samples
from .nosleep_hdr_dds import BC6H_UF16, NativeLayout, encode, read
from .serialized import SerializedArchiveCodec, VARIANT
from .somnium2_complete import Somnium2AllBundle
from .texture import describe


ID = 'vn_unity_container:somnium2-material-hdr'
STOCK = '8720e42dfd5fcd66327d09cfcfb15b58d606973e3b7f05722f1578e4442dd9fa'
SIZE = 18175750
CAP = 64 * 1024**2
CAB = b'CAB-3dc67840dad16b9a32ef76edd8631eb1'
UNITY = '2020.3.30f1'
LAYOUT = NativeLayout(1024, 1024, 11, BC6H_UF16)
BODY = sum(LAYOUT.spans)
SLOTS = {
    # Authored texture ID, native resource offset and unchanged descriptor SHA-256.
    -8010421773458470661: (0, 'd509554b874307c111a171e65da701e4d8f665be1c5a9483d9ce26ccf7f7ed8c'),
    -6097299075690042304: (3025344, 'd8504bc9f2ce6d0c0881453ab62e84c898ee5ae2d9972317070993d316b18c71'),
    -4716996676420413096: (4525968, '445f1c170460bc74f39d75c3f56f0836ea17c9885899e64bfe14c13e208a0c77'),
    -2005261226542742100: (9055360, '608c7d763df3da9c0765e4535f803f9643028d77e311b83f880ab957375dd798'),
    -1456436058340681136: (10453488, '077e7c42127f488e3d235bb325925acd7123c03f9207931e0d67dbabc4dc1fa6'),
    -419073211779401759: (11991968, '1ec4d2c45abb1ff8876901098df5830752e0fb3a4939aed4e59c11bedb107666'),
    108353889290139879: (13390096, 'a4e7a9df795797c344230ec7431641baeea7e89bc8e2eeee070f1da096d9ecce'),
    1093462779248954372: (14788224, 'a19b1d65313d7f017e362898b14ba0a1321bb7a6bea6f0d57108feda1450c33b'),
    1316516580004988683: (16186352, '44a30d4a122f99dd7789567fd3c140fc493ca3f00fa8804ff6ea0c896f206c8f'),
    2179803398402879608: (18982608, '2f7214f2de5107bb088ef0863708c403de902e6ec53f7dcbd005e6bf954c18eb'),
    8078084205622839392: (29512576, '65d8273f723cb4a90b72dd0e50f4537f089ae0c0516433d013eaf355fdb633f8'),
}


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


class MaterialStorage(MermaidLargeBundle):
    def inspect(self, source, config=CONFIG):
        bundle = self._inspect(source, config, private_node_limit=CAP)
        state = bundle.state
        player, at = self._string(source, 12)
        version, _ = self._string(source, at)
        require((state.format, state.flags, player, version) == (7, 0x43, b'5.x.x', UNITY.encode('ascii'))
                and not any(state.metadata[:16]) and not any(state.header_padding) and not state.data_padding
                and len(state.nodes) == 2 and 0 < state.expanded <= CAP and 0 < state.size <= CAP,
                'nirvanA material bundle differs from the qualified UnityFS carrier')
        serialized, resource = state.nodes
        require((serialized.name, serialized.flags, serialized.offset) == (CAB, 4, 0)
                and (resource.name, resource.flags, resource.offset) == (CAB + b'.resS', 0, serialized.size)
                and resource.offset + resource.size == state.expanded and state.blocks
                and all(block.flags == 3 and 0 < block.expanded <= BLOCK for block in state.blocks),
                'nirvanA material bundle node geometry differs')
        return bundle


def locate(carrier, source, check):
    index = carrier.inspect(source)
    reader = RangeReader(source, carrier, index)
    main, resource = index.state.nodes
    stream = NodeStream(reader, main)
    parser = SerializedArchiveCodec()
    native = parser.inspect(stream, {'variant':VARIANT, 'unity_version':UNITY})
    slots = {}
    for row in native.members:
        key = row.state.path_id
        if key not in SLOTS:
            continue
        check()
        ahead = native.state.data_offset + row.state.relative_offset
        require(row.state.class_id == 28 and row.size <= 8192, 'Expected a bounded nirvanA Texture2D descriptor')
        raw = parser.read(stream, ahead, row.size)
        offset, witness = SLOTS[key]
        require(sha256(raw).hexdigest() == witness, 'nirvanA material texture descriptor changed', 'lineage')
        view = describe(raw, UNITY, row.size, allow_hdr=True, allow_streaming_mipmaps=True)
        require((view.native_format, view.width, view.height, view.mip_count, view.byte_count, view.stream_offset) ==
                (24, LAYOUT.width, LAYOUT.height, LAYOUT.mip_count, BODY, offset)
                and view.stream_path == f'archive:/{CAB.decode()}/{CAB.decode()}.resS'
                and offset <= resource.size - BODY, 'nirvanA material texture native geometry changed')
        slots[key] = resource.offset + offset
    require(slots.keys() == SLOTS.keys(), 'The full qualified nirvanA material set is missing', 'lineage')
    starts = sorted(slots.values())
    require(all(first + BODY <= second for first, second in zip(starts, starts[1:])),
            'Qualified nirvanA material mip chains overlap')
    return index, reader, slots


def stock_ranges(carrier, source, old, target, new, check):
    output = []
    for before, after in zip(old.state.blocks, new.state.blocks, strict=True):
        check()
        require((before.virtual, before.expanded, before.flags) == (after.virtual, after.expanded, after.flags),
                'nirvanA material rebuild changed logical block geometry')
        if before.stored != after.stored or carrier._read(source, before.physical, before.stored) != carrier._read(
                target, after.physical, after.stored):
            continue
        if output and output[-1][0] + output[-1][2] == before.physical and output[-1][1] + output[-1][2] == after.physical:
            old_at, new_at, length = output.pop()
            output.append((old_at, new_at, length + before.stored))
        else:
            output.append((before.physical, after.physical, before.stored))
    require(output, 'nirvanA material rebuild lacks any byte-exact stock copy range')
    return tuple(output)


class Somnium2MaterialArchive(Somnium2AllBundle):
    codec_id = ID

    def material_dds(self, source, key, check):
        require(key in SLOTS, 'Unknown nirvanA material texture')
        _, reader, positions = locate(MaterialStorage(), source, check)
        return encode(LAYOUT, samples(reader, positions[key], BODY, check))

    def merge_material_dds(self, source, expected, output, uploads, check):
        require(source is not output and uploads and uploads.keys() <= SLOTS.keys(),
                'Select only the qualified nirvanA material DDS inputs')
        require(expected == {'size':SIZE, 'sha256':STOCK}, 'Expected the exact nirvanA material stock archive', 'lineage')
        carrier = MaterialStorage()
        index, reader, positions = locate(carrier, source, check)
        changes, desired = [], {}
        for key, data in uploads.items():
            try:
                payload = bytes(read(LAYOUT, data))
            except ValueError as problem:
                raise GameAssetError('invalid', str(problem)) from problem
            start = positions[key]
            prior = samples(reader, start, BODY, check)
            require(payload != prior, 'A prepared nirvanA material DDS contains no change')
            accept_samples(prior, payload, BC6H_UF16, check)
            desired[key] = sha256(payload).hexdigest()
            changes.append(Patch(start, start + BODY, BytesIO(payload), 0))
        carrier.rebuild_blocks(source, index.state, tuple(sorted(changes, key=lambda row:row.start)), output)
        rebuilt, fresh, located = locate(carrier, output, check)
        require(rebuilt.state.nodes == index.state.nodes and located == positions,
                'Prepared nirvanA material DDS changed native geometry', 'readback')
        for key, start in located.items():
            value = samples(fresh, start, BODY, check)
            if key in desired:
                require(sha256(value).hexdigest() == desired[key], 'Prepared nirvanA DDS failed readback', 'readback')
            else:
                require(value == samples(reader, start, BODY, check),
                        'A nonselected nirvanA material DDS changed', 'readback')
        return stock_ranges(carrier, source, index, output, rebuilt, check)

