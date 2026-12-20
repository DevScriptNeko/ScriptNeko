# SPDX-License-Identifier: GPL-3.0-only
"""Exact local Polish TMP authoring via ScriptNeko's native Unity readers."""

from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from struct import Struct, pack

from PIL import Image, ImageDraw, ImageFont

from plugins.vn_unity_container.circus_storage import BLOCK, HEADER, NODE, STORAGE, pack as lz4hc
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT as BUNDLE_VARIANT
from plugins.vn_unity_container.mermaid_large import MermaidLargeBundle
from plugins.vn_unity_container.nosleep_catalog import Catalog
from plugins.vn_unity_container.catalog_hash import fingerprint
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as CAB_VARIANT
from plugins.vn_unity_container.texture import describe


UNITY = '6000.0.31f1'
BUNDLE_CONFIG = {'variant': BUNDLE_VARIANT}
CAB_CONFIG = {'variant': CAB_VARIANT, 'unity_version': UNITY}
BUNDLE_FILE = 'eff521c63cb5a19d3dd19d667babd456.bundle'
BUNDLE_SHA = '32f9bcec0cf35fad88c047b036dd6c656d7c18186784d63d2183e7d515995ed1'
CAB_SHA = '557ecaf0fcf0083978460c015d67af49d2f8d14bfe426f7fc09e16ec722516df'
CATALOG_SHA = '683a592f2d8c95b8c26191c9a402fa6de19cc7995937a5cc8bd8670b791c7075'
SETTINGS_SHA = '9a33fb9ced0d992ab5a23e5a4aaff8923a01235b2541da72e76a1d3fe4f4f10a'
FONT_SHA = 'bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d'
OFL_SHA = 'cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a'
POLISH = set(map(ord, 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻ'))
GLYPH, CHARACTER, RECT = Struct('<I5f4ifiI'), Struct('<IIIf'), Struct('<4i')
COUNT, PTR = Struct('<I'), Struct('<iq')
ATLAS, CELL, PAD = 256, 14, 3
SLOT = CELL + 2 * PAD
OUTER = PlainUnityFSArchiveCodec()
BLOCKS = MermaidLargeBundle()


@dataclass(frozen=True)
class Role:
    name: str
    font: int
    material: int
    atlas: int
    font_sha256: str
    material_sha256: str
    atlas_sha256: str
    arrays: tuple[int, int, int, int]
    old_counts: tuple[int, int, int, int]
    font_to_material: int
    font_to_atlas: int
    stream_offset: int


ROLES = (
    Role('name', 8169199664945609261, 8169199668448731203, 6380249111996224219,
         '62ebf1da011b4d107e7129ff5b29a3a038132ee70ffbe3f2a11dfe34f6f7c711',
         '4d92c923ff5948d1d4a110aa4934bb8f33b23d47575c78e9904a1b17a36b78d5',
         'd2fcdefba5ccff96c5e246aa8715dd5c5044db72126fc19073d1aaaab58de240',
         (364, 2864, 3716, 4472), (48, 50, 47, 39), 156, 3672, 131219456),
    Role('dialog', -3732770599704055100, -3732770598590677096, 7133211710445653048,
         '68bf5ea8eb4db789bbd4f2aaf348a6688d05585b762f45ab5c8a7e1a3dee3165',
         'b14871f680a071d06b4fccfd7c456c747ecb3262963377a613bd11541d90f18a',
         '3e6e7efaf2ea6b7f3cc8a766966d25012a382fcbe1cc349b37f424bf94f6183c',
         (368, 4584, 5964, 7248), (81, 83, 80, 59), 160, 5920, 133136384),
    Role('choice', 243972731129601051, 243972734219650615, -33374629056769807,
         'eb9c1963e3574fb423de5ac39fa03e29394e2af567e6d105027069aaf81a55f7',
         'd63fdfd123e8c82f5f01152d1dad5f44738a7bf74da767c8b220ba1dc0423c86',
         'b59738b9684c65c5b80a5716f695404913350d0c6c89497e5abc679d31616d87',
         (368, 3804, 4944, 5988), (66, 68, 65, 46), 160, 4900, 73908224),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def rasterize(font_bytes, ofl_bytes):
    require(type(font_bytes) is type(ofl_bytes) is bytes and 0 < len(font_bytes) <= 4 * 1024**2
            and 0 < len(ofl_bytes) <= 65536 and digest(font_bytes) == FONT_SHA and digest(ofl_bytes) == OFL_SHA,
            'Supply the exact Noto Sans font and its matching OFL notice')
    font = ImageFont.truetype(BytesIO(font_bytes), 48)
    positions = [(x, y) for y in range(CELL) for x in range(CELL)]
    scale = .24
    glyphs = {}
    for codepoint in sorted(POLISH):
        char = chr(codepoint)
        left, top, right, bottom = font.getbbox(char, anchor='ls')
        glyph = Image.new('L', (right - left, bottom - top))
        ImageDraw.Draw(glyph).text((-left, -top), char, font=font, fill=255, anchor='ls')
        width, height = max(1, round(glyph.width * scale)), max(1, round(glyph.height * scale))
        require(max(width, height) <= CELL - 2, 'Licensed glyph exceeds the fixed atlas cell')
        rendered = Image.new('L', (CELL, CELL))
        rendered.paste(glyph.resize((width, height), Image.Resampling.LANCZOS), (1, 1))
        inside = {(x, CELL - 1 - y) for x, y in positions if rendered.getpixel((x, y)) >= 128}
        outside = set(positions) - inside
        require(inside and outside, 'Licensed glyph raster is blank or filled')
        distances = []
        for x, y in positions:
            domain, sign = (outside, 1) if (x, y) in inside else (inside, -1)
            near = min((x - a) ** 2 + (y - b) ** 2 for a, b in domain) ** .5
            distances.append(max(0, min(255, round(128 + sign * 30 * (near - .5)))))
        metrics = float(CELL), float(CELL), float(round(left * scale) - 1), float(round(-top * scale) + 1), round(font.getlength(char) * scale, 2)
        glyphs[codepoint] = bytes(distances), metrics
    return glyphs


def read_vector(raw, position, row):
    count, = COUNT.unpack_from(raw, position)
    start, end = position + COUNT.size, position + COUNT.size + count * row.size
    require(0 < count <= 1024 and end <= len(raw), 'TMP table extent differs from its supported layout')
    return list(row.iter_unpack(raw[start:end])), end


def intersects(first, second):
    x, y, w, h = first
    a, b, c, d = second
    return x < a + c and a < x + w and y < b + d and b < y + h


def reserve(free, used, atlas):
    for x, y, w, h in sorted(free, key=lambda row: (row[1], row[0])):
        for top in range(max(0, y), min(ATLAS, y + h) - SLOT + 1):
            for left in range(max(0, x), min(ATLAS, x + w) - SLOT + 1):
                area = left, top, SLOT, SLOT
                if not any(intersects(area, rect) for rect in used) and not any(
                        any(atlas[at:at + SLOT]) for at in (y * ATLAS + left for y in range(top, top + SLOT))):
                    return area
    raise ValueError('The exact font atlas has no unused cell for the licensed glyph')


def subtract_slot(free, area):
    x, y, size, _ = area
    output = []
    for r in free:
        if not intersects(r, area):
            output.append(r)
            continue
        left, top, w, h = r
        right, bottom = left + w, top + h
        remaining = ((left, top, x - left, h), (x + size, top, right - x - size, h),
                     (left, top, w, y - top), (left, y + size, w, bottom - y - size))
        output.extend(rect for rect in remaining if rect[2] > 0 and rect[3] > 0)
    require(not any(intersects(area, rect) for rect in output), 'Unallocated atlas rectangles intersect the new glyph')
    return output


def extend(role, raw, atlas, additions):
    require(digest(raw) == role.font_sha256 and len(atlas) == ATLAS**2, 'Stock TMP bytes differ')
    pointers = ((role.font_to_material, role.material), (role.font_to_atlas, role.atlas))
    require(all(PTR.unpack_from(raw, at) == (0, path) for at, path in pointers), 'TMP local references differ')
    codecs = GLYPH, CHARACTER, RECT, RECT
    vectors = [read_vector(raw, offset, codec) for offset, codec in zip(role.arrays, codecs, strict=True)]
    require(tuple(len(rows) for rows, _ in vectors) == role.old_counts, 'Original TMP table counts differ')
    require(all(stop <= next_start for (_, stop), next_start in zip(vectors, role.arrays[1:])), 'TMP table extents overlap')
    glyph_rows, char_rows, used, free = (rows for rows, _ in vectors)
    require({row[1] for row in char_rows}.isdisjoint(POLISH) and additions.keys() == POLISH,
            'The exact Polish glyph set does not match stock absence')
    require(all(len(row) == 13 for row in glyph_rows), 'Native glyph stride differs')
    mask = bytearray(atlas)
    result = {}
    for codepoint, (sdf, metrics) in sorted(additions.items()):
        area = reserve(free, used, mask)
        x, y = area[:2]
        for line in range(CELL):
            offset = (y + PAD + line) * ATLAS + x + PAD
            mask[offset:offset + CELL] = sdf[line * CELL:(line + 1) * CELL]
        new_id = 1 + max(row[0] for row in glyph_rows)
        glyph_rows.append((new_id, *metrics, x + PAD, y + PAD, CELL, CELL, *glyph_rows[-1][10:]))
        char_rows.append((1, codepoint, new_id, 1.0))
        used.append(area)
        free = subtract_slot(free, area)
        result[f'U+{codepoint:04X}'] = {'reserved_xywh': area, 'glyph_id': new_id, 'authored_sdf_sha256': digest(sdf)}
    output, cursor = [], 0
    for (start, (_, end), rows, row) in zip(role.arrays, vectors, (glyph_rows, char_rows, used, free), codecs, strict=True):
        output.extend((raw[cursor:start], COUNT.pack(len(rows)), b''.join(row.pack(*item) for item in rows)))
        cursor = end
    output.append(raw[cursor:])
    return b''.join(output), bytes(mask), result


def layout(stream):
    state = OUTER._inspect(stream, BUNDLE_CONFIG, private_node_limit=192 * 1024**2).state
    require((state.format, state.flags) == (8, 0x243) and not any(state.metadata[:16])
            and not any(state.header_padding + state.data_padding) and len(state.nodes) == 2,
            'Only the local unprotected UnityFS8 CAB and resS layout is supported')
    cab, resource = state.nodes
    require((cab.offset, cab.flags, resource.offset, resource.flags) == (0, 4, cab.size, 0)
            and resource.name == cab.name + b'.resS' and cab.size + resource.size == state.expanded
            and all(block.flags in (0, 3) and 0 < block.expanded <= BLOCK for block in state.blocks),
            'CAB or resource geometry differs from the admitted UnityFS extent')
    return state


def raw_member(codec, source, index, path_id, class_id):
    member, = [member for member in index.members if (member.state.path_id, member.state.class_id) == (path_id, class_id)]
    return member, codec.read(source, index.state.data_offset + member.state.relative_offset, member.size)


def revise_nodes(stock_stream, structure, glyphs):
    cab, atlas_node = structure.nodes
    cab_bytes = b''.join(OUTER._plain_range(stock_stream, structure, cab))
    require(digest(cab_bytes) == CAB_SHA, 'Stock SerializedFile differs')
    resource = bytearray(b''.join(OUTER._plain_range(stock_stream, structure, atlas_node)))
    source, output = BytesIO(cab_bytes), BytesIO()
    codec = SerializedArchiveCodec()
    index = codec.inspect(source, CAB_CONFIG)
    replacements, proof = {}, {}
    for role in ROLES:
        member, raw_font = raw_member(codec, source, index, role.font, 114)
        _, material = raw_member(codec, source, index, role.material, 21)
        _, atlas = raw_member(codec, source, index, role.atlas, 28)
        require(digest(material) == role.material_sha256 and digest(atlas) == role.atlas_sha256
                and PTR.unpack_from(material, 204) == (0, role.atlas), 'Exact stock font material or local atlas reference differs')
        described = describe(atlas, UNITY, len(atlas), allow_streaming_mipmaps=True)
        require((described.name, described.width, described.height, described.native_format, described.mip_count,
                 described.byte_count, described.stream_offset) == (role.name + '#en-font-texture', ATLAS, ATLAS, 1, 1, ATLAS**2, role.stream_offset),
                'Expected the exact streamed Alpha8 font atlas')
        require(described.stream_path.rsplit('/', 1)[-1].encode('ascii') == atlas_node.name, 'Atlas points outside the checked resource node')
        start, stop = role.stream_offset, role.stream_offset + ATLAS**2
        edited, replacement, glyph_proof = extend(role, raw_font, resource[start:stop], glyphs)
        resource[start:stop] = replacement
        replacements[member.key] = BytesIO(edited)
        proof[role.name] = {'font_object_sha256': digest(edited), 'atlas_alpha_sha256': digest(replacement), 'glyphs': glyph_proof}
    codec.rebuild(source, index, replacements, output, CAB_CONFIG)
    edited_cab = output.getvalue()
    reopened = codec.inspect(output, CAB_CONFIG)
    require(len(index.members) == len(reopened.members) == 719, 'Serialized object identities changed')
    for left, right in zip(index.members, reopened.members, strict=True):
        if left.key in replacements:
            edited = replacements[left.key].getvalue()
            actual = codec.read(output, reopened.state.data_offset + right.state.relative_offset, right.size)
            require(actual == edited and left.name == right.name, 'Appended font failed fresh native readback')
        else:
            require(left.state == right.state, 'Unselected serialized object moved or changed')
    old_start = index.state.data_offset
    require(edited_cab[old_start:len(cab_bytes)] == cab_bytes[old_start:], 'Original serialized object body was rewritten')
    return edited_cab, bytes(resource), proof


def repack(stock, stream, before, cab, resource):
    shift = len(cab) - before.nodes[0].size
    require(0 < shift <= 65536 and len(resource) == before.nodes[1].size, 'Native font payload growth exceeds its bound')
    plain = cab + resource
    parts, table, copies = [], [], []
    cursor = written = blocks_reused = 0

    def fill(end):
        nonlocal cursor, written
        while cursor < end:
            stop = min(end, cursor + BLOCK)
            expanded = plain[cursor:stop]
            compressed = lz4hc(expanded)
            data, flags = (compressed, 3) if len(compressed) < len(expanded) else (expanded, 0)
            require(OUTER._decode(data, len(expanded), flags, BLOCK) == expanded, 'New UnityFS block did not roundtrip')
            table.append((len(expanded), len(data), flags))
            parts.append(data)
            cursor = stop
            written += len(data)

    for block in before.blocks:
        old = block.virtual
        if old < before.nodes[1].offset < old + block.expanded:
            continue
        target = old + shift if old >= before.nodes[1].offset else old
        if plain[target:target + block.expanded] != BLOCKS.block(stream, block):
            continue
        fill(target)
        stored = stock[block.physical:block.physical + block.stored]
        table.append((block.expanded, block.stored, block.flags))
        parts.append(stored)
        if copies and copies[-1][0] + copies[-1][2] == block.physical and copies[-1][1] + copies[-1][2] == written:
            left, right, length = copies.pop()
            copies.append((left, right, length + block.stored))
        else:
            copies.append((block.physical, written, block.stored))
        blocks_reused += 1
        cursor += block.expanded
        written += block.stored
    fill(len(plain))
    updated = replace(before.nodes[0], size=len(cab)), replace(before.nodes[1], offset=len(cab))
    meta = (bytes(16) + pack('>I', len(table)) + b''.join(STORAGE.pack(*entry) for entry in table)
            + pack('>I', len(updated)) + b''.join(NODE.pack(node.offset, node.size, node.flags) + node.name + b'\x00' for node in updated))
    compressed = lz4hc(meta)
    prefix = bytearray(before.prefix)
    header_size = len(prefix) + len(before.header_padding) + len(compressed)
    padding = bytes(-header_size % 16)
    body_at = header_size + len(padding)
    HEADER.pack_into(prefix, before.size_field, body_at + written, len(compressed), len(meta), before.flags)
    packed = b''.join((prefix, before.header_padding, compressed, padding, *parts))
    readable = BytesIO(packed)
    fresh = layout(readable)
    require(fresh.nodes == updated and fresh.data_start == body_at, 'Rebuilt UnityFS directory changed native resource bindings')
    at = 0
    for node in fresh.nodes:
        for raw in OUTER._plain_range(readable, fresh, node):
            require(raw == plain[at:at + len(raw)], 'Rebuilt UnityFS storage differs from its exact edited node data')
            at += len(raw)
    require(at == len(plain) and blocks_reused > 1300, 'Unexpected UnityFS preservation boundary')
    return packed, [(left, body_at + right, count) for left, right, count in copies], blocks_reused


def build(stock, catalog, catalog_hash, settings, font, ofl):
    require(digest(stock) == BUNDLE_SHA and digest(catalog) == CATALOG_SHA and digest(settings) == SETTINGS_SHA,
            'Use the exact local English font bundle and paired Addressables metadata')
    require(fingerprint(catalog) == catalog_hash, 'The stock Addressables catalogue hash differs')
    glyphs = rasterize(font, ofl)
    original = BytesIO(stock)
    structure = layout(original)
    cab, resource, proof = revise_nodes(original, structure, glyphs)
    packed, spans, count = repack(stock, original, structure, cab, resource)
    slot = Catalog(catalog).target(BUNDLE_FILE)
    require(slot.crc == 0 and slot.size == len(stock) and slot.size_offset == 464054,
            'Local Addressables route no longer matches the exact stock carrier')
    size_location = slot.size_offset
    updated = catalog[:size_location] + COUNT.pack(len(packed)) + catalog[size_location + COUNT.size:]
    fresh = Catalog(updated).target(BUNDLE_FILE)
    require((fresh.size, fresh.crc, fresh.size_offset) == (len(packed), 0, size_location), 'Native catalogue size did not reopen')
    return packed, updated, fingerprint(updated), proof, spans, count
