# SPDX-License-Identifier: GPL-3.0-only
"""Prepared BC6H replacements for stock-pinned nirvanA lighting bundle slots."""
from hashlib import sha256
from io import BytesIO

from .bundle_textures import NodeStream, RangeReader
from .circus_storage import BLOCK, CONFIG, Patch
from .mermaid_large import MermaidLargeBundle
from .nosleep_hdr import accept_samples, samples
from .nosleep_hdr_dds import BC6H_UF16, NativeLayout, encode, read
from .serialized import SerializedArchiveCodec, VARIANT
from .somnium2_lighting_hdr import stock_ranges
from .texture import describe
from scriptneko.sdk import GameAssetError

UNITY = "2020.3.30f1"
CAP = 512 * 1024**2
SERIALIZED = {"variant": VARIANT, "unity_version": UNITY}


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


class LightingBundle(MermaidLargeBundle):
    def inspect(self, source, config=CONFIG):
        result = self._inspect(source, config, private_node_limit=CAP)
        state = result.state
        player, end = self._string(source, 12)
        version, _ = self._string(source, end)
        require((state.format, player, version) == (7, b"5.x.x", b"2020.3.30f1")
                and not any(state.metadata[:16] + state.header_padding + state.data_padding)
                and 0 < state.size < CAP and 0 < state.expanded < CAP
                and all(block.flags in (0, 3) and 0 < block.expanded <= BLOCK for block in state.blocks),
                "Unsupported nirvanA lighting bundle storage", "lineage")
        return result


def locate(codec, source, exact, checkpoint):
    index = codec.inspect(source)
    reader = RangeReader(source, codec, index)
    parser = SerializedArchiveCodec()
    matches = {}
    for node in index.state.nodes:
        checkpoint()
        if node.flags != 4:
            continue
        stream = NodeStream(reader, node)
        textures = parser.inspect(stream, SERIALIZED)
        for obj in textures.members:
            key = str(obj.state.path_id)
            if key not in exact:
                continue
            row = exact[key]
            require(key not in matches and obj.state.class_id == 28, "Native lighting identity is ambiguous", "lineage")
            relative = textures.state.data_offset + obj.state.relative_offset
            prefix = parser.read(stream, relative, min(obj.size, 8192))
            fact = describe(prefix, UNITY, obj.size, allow_hdr=True, allow_streaming_mipmaps=True)
            layout = NativeLayout(row["width"], row["height"], row["mips"], BC6H_UF16)
            size = sum(layout.spans)
            require((fact.native_format, fact.width, fact.height, fact.mip_count, fact.byte_count) ==
                    (24, layout.width, layout.height, layout.mip_count, size),
                    "Native lighting mip geometry changed", "lineage")
            if fact.stream_path:
                cab = node.name.decode("ascii")
                name = fact.stream_path.rsplit("/", 1)[-1]
                require(fact.stream_path in (f"archive:/{cab}/{name}", f"archive:/{name}")
                        and row["storage"] == "streamed", "Lighting sidecar address is outside scope", "lineage")
                resources = [part for part in index.state.nodes if part.name == name.encode("ascii") and part.flags == 0]
                require(len(resources) == 1 and 0 <= fact.stream_offset <= resources[0].size - size,
                        "Lighting sidecar extent differs", "lineage")
                location = resources[0].offset + fact.stream_offset
                descriptor = prefix
            else:
                require(row["storage"] == "inline" and 0 < fact.pixel_offset <= len(prefix)
                        and fact.pixel_offset + size <= obj.size, "Inline lighting extent differs", "lineage")
                location = node.offset + relative + fact.pixel_offset
                descriptor = prefix[:fact.pixel_offset]
            require(sha256(descriptor).hexdigest() == row["descriptor_sha256"], "Lighting descriptor changed", "lineage")
            matches[key] = (layout, location, size)
    require(matches.keys() == exact.keys(), "Qualified lighting records do not match installed sources", "lineage")
    spans = sorted((start, start + size) for _, start, size in matches.values())
    require(all(before[1] <= after[0] for before, after in zip(spans, spans[1:])),
            "Qualified lighting records overlap", "lineage")
    return index, reader, matches


def prepare_dds(stock, all_slots, key, checkpoint):
    _, reader, locations = locate(LightingBundle(), stock, all_slots, checkpoint)
    layout, start, size = locations[key]
    return layout, samples(reader, start, size, checkpoint)


def merge(stock, all_slots, uploads, output, checkpoint):
    require(stock is not output and uploads and uploads.keys() <= all_slots.keys(),
            "Choose prepared DDS for known native lighting slots")
    storage = LightingBundle()
    index, reader, sites = locate(storage, stock, all_slots, checkpoint)
    patches, expected = [], {}
    for key, dds in uploads.items():
        layout, start, size = sites[key]
        try:
            prepared = bytes(read(layout, dds))
        except ValueError as error:
            raise GameAssetError("invalid", str(error)) from error
        original = samples(reader, start, size, checkpoint)
        require(sha256(original).hexdigest() == all_slots[key]["stock_pixel_sha256"],
                "Lighting original mip data changed", "lineage")
        require(prepared != original, "Prepared lighting DDS has no edits")
        accept_samples(original, prepared, BC6H_UF16, checkpoint)
        expected[key] = sha256(prepared).hexdigest()
        patches.append(Patch(start, start + size, BytesIO(prepared), 0))
    storage.rebuild_blocks(stock, index.state, tuple(sorted(patches, key=lambda row: row.start)), output)
    new, fresh, reread = locate(storage, output, all_slots, checkpoint)
    require(index.state.nodes == new.state.nodes and sites == reread, "Native lighting storage changed", "readback")
    for key, (_, start, size) in reread.items():
        checkpoint()
        original_hash = all_slots[key]["stock_pixel_sha256"]
        require(sha256(samples(fresh, start, size, checkpoint)).hexdigest() == expected.get(key, original_hash),
                "Prepared or adjacent lighting mip data failed independent readback", "readback")
    return stock_ranges(storage, stock, index, output, new, checkpoint)



from .somnium2_complete import Somnium2AllBundle


class LightingCohort(Somnium2AllBundle):
    codec_id = 'vn_unity_container:somnium2-lighting-cohort'

    def merge_cohort_dds(self, stock, slots, uploads, output, checkpoint):
        return merge(stock, slots, uploads, output, checkpoint)
