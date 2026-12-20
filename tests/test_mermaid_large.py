# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic raw/LZ4 block and alignment regressions; no installed resources."""

from io import BytesIO
from struct import pack, pack_into
import pytest

from plugins.vn_unity_container.archive import MAX_MEMBER
from plugins.vn_unity_container.bundle_textures import RangeReader
from plugins.vn_unity_container.circus_storage import CONFIG, Patch, pack as compress
from plugins.vn_unity_container.mermaid_large import MermaidLargeBundle
from scriptneko.sdk import GameAssetError


def owned_bundle():
    name = b"CAB-" + b"1" * 32
    plain = (
        b"Owned compressed CAB content." * 2,
        b"Owned raw resource and opaque padding." * 2,
    )
    encoded = (compress(plain[0]), plain[1])
    table = [(len(plain[0]), len(encoded[0]), 3), (len(plain[1]), len(encoded[1]), 0)]
    metadata = (
        bytes(16)
        + pack(">I", 2)
        + b"".join(pack(">IIH", *r) for r in table)
        + pack(">I", 2)
    )
    metadata += pack(">qqI", 0, len(plain[0]), 4) + name + b"\0"
    metadata += pack(">qqI", len(plain[0]), len(plain[1]), 0) + name + b".resS\0"
    packed = compress(metadata)
    header = b"UnityFS\0" + pack(">I", 8) + b"5.x.x\0" + b"6000.0.46f1\0"
    field = len(header)
    header += pack(">QIII", 0, len(packed), len(metadata), 0x243)
    header += bytes(-len(header) % 16)
    data = bytearray(
        header + packed + bytes(-(len(header) + len(packed)) % 16) + b"".join(encoded)
    )
    pack_into(">Q", data, field, len(data))
    return bytes(data), b"".join(plain), len(plain[0])


def test_fixed_span_writer_preserves_unmodified_blocks_and_alignment(monkeypatch):
    raw, plain, start = owned_bundle()
    codec = MermaidLargeBundle()
    # Exercise the block writer with a small generated stream. The public
    # Mermaid layout gate remains strict and is tested independently below.
    monkeypatch.setattr(codec, "inspect", lambda source: codec._inspect(source, CONFIG))
    source = BytesIO(raw)
    index = codec.inspect(source)
    state = index.state
    out = BytesIO()
    codec.rebuild_blocks(
        source, state, (Patch(start + 2, start + 5, BytesIO(b"NEW"), 0),), out
    )
    after = codec.inspect(BytesIO(out.getvalue()))
    reader = RangeReader(BytesIO(out.getvalue()), codec, after)
    expected = plain[: start + 2] + b"NEW" + plain[start + 5 :]
    assert reader.read(0, len(expected)) == expected
    assert after.state.nodes == state.nodes and after.state.data_start % 16 == 0
    original = state.blocks[0]
    fresh = after.state.blocks[0]
    assert (
        raw[original.physical : original.physical + original.stored]
        == out.getvalue()[fresh.physical : fresh.physical + fresh.stored]
    )
    assert fresh.flags == 3 and after.state.blocks[1].flags == 3


def test_overlapping_patches_rejected_before_writing(monkeypatch):
    raw, _, _ = owned_bundle()
    codec = MermaidLargeBundle()
    monkeypatch.setattr(codec, "inspect", lambda source: codec._inspect(source, CONFIG))
    source = BytesIO(raw)
    state = codec.inspect(source).state
    out = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild_blocks(
            source,
            state,
            (Patch(0, 4, BytesIO(b"abcd"), 0), Patch(3, 5, BytesIO(b"ab"), 0)),
            out,
        )
    assert not out.getvalue()


def test_private_large_gate_does_not_raise_global_member_budget():
    assert MAX_MEMBER == 256 * 1024**2
    raw, _, _ = owned_bundle()
    with pytest.raises(GameAssetError):
        MermaidLargeBundle().inspect(BytesIO(raw))


def test_variable_cab_and_resource_offsets_preserve_native_pair(monkeypatch):
    from plugins.vn_unity_container.mermaid_complete import MermaidVariableBundle

    raw, plain, start = owned_bundle()
    codec = MermaidVariableBundle()
    monkeypatch.setattr(codec, "inspect", lambda source: codec._inspect(source, CONFIG))
    source = BytesIO(raw)
    index = codec.inspect(source)
    cab = b"Owned new CAB prefix" + plain[:start]
    resource = plain[start:] + b"Owned appended CRN"
    out = BytesIO()
    codec.rebuild_pair(source, index.state, BytesIO(cab), BytesIO(resource), out)
    fresh = codec.inspect(BytesIO(out.getvalue()))
    assert fresh.state.nodes[0].size == len(cab)
    assert fresh.state.nodes[1].offset == len(cab) and fresh.state.nodes[1].size == len(
        resource
    )
    reader = RangeReader(BytesIO(out.getvalue()), codec, fresh)
    assert reader.read(0, len(cab) + len(resource)) == cab + resource
    assert fresh.state.data_start % 16 == 0
    assert [n.name for n in fresh.state.nodes] == [n.name for n in index.state.nodes]
    assert source.getvalue() == raw


def test_variable_resource_cannot_drop_original_bytes(monkeypatch):
    from plugins.vn_unity_container.mermaid_complete import MermaidVariableBundle

    raw, plain, start = owned_bundle()
    codec = MermaidVariableBundle()
    monkeypatch.setattr(codec, "inspect", lambda source: codec._inspect(source, CONFIG))
    source = BytesIO(raw)
    index = codec.inspect(source)
    out = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild_pair(
            source, index.state, BytesIO(plain[:start]), BytesIO(b"short"), out
        )
    assert not out.getvalue()


def test_crunch_metadata_changes_only_three_size_or_offset_fields():
    from plugins.vn_unity_container.mermaid_crunch_meta import describe, replace_stream

    def text(value):
        raw = value.encode()
        return pack("<I", len(raw)) + raw + bytes(-len(raw) % 4)

    raw = text("Owned texture") + bytes(4) + pack("<iiiiii", 8, 8, 123, 0, 29, 1)
    raw += (
        bytes(4)
        + text("")
        + bytes(4)
        + pack("<iii", 0, 1, 2)
        + bytes(32)
        + pack("<iiQI", 0, 0, 16, 123)
        + text("owned.resS")
    )
    record = describe(raw)
    assert record.pixel_size == 123 and record.pixel_offset == 16
    changed = replace_stream(raw, record, 256, 170)
    fresh = describe(changed)
    assert (
        fresh.pixel_size == 170
        and fresh.pixel_offset == 256
        and fresh.resource == record.resource
    )
    restored = bytearray(changed)
    for at, count in (
        (record.complete_at, 4),
        (record.offset_at, 8),
        (record.size_at, 4),
    ):
        restored[at : at + count] = raw[at : at + count]
    assert bytes(restored) == raw


@pytest.mark.parametrize('keys',(('normal','crunch'),('crunch','normal')))
def test_mixed_native_batch_obeys_real_sdk_callback_order(monkeypatch,keys):
    from types import SimpleNamespace
    from scriptneko.sdk import ArchiveIndex,ArchiveMember
    from scriptneko.game_assets import GameAssetRegistry
    from plugins.vn_unity_container.mermaid_complete import MermaidCompleteLeaf,Entry,Snapshot
    codec=MermaidCompleteLeaf()
    normal=ArchiveMember('normal','normal.texture2d',1,None)
    entry=Entry('owned-crn',b'',SimpleNamespace(pixel_offset=0,pixel_size=1),None,b'')
    crunch=ArchiveMember('crunch','crunch.texture2d',1,entry)
    base=ArchiveIndex('owned:base',(normal,),SimpleNamespace(outer=None))
    index=ArchiveIndex(codec.codec_id,(normal,crunch),Snapshot(base,(('crunch',entry),)))
    monkeypatch.setattr(codec,'checked',lambda *args:index)
    monkeypatch.setattr(codec.base,'streams',lambda *args:{'cab':BytesIO(), 'res':BytesIO(b'C')})
    monkeypatch.setattr(codec.base.inner,'project',lambda streams,member,out:out.write(b'N'))
    registry=GameAssetRegistry();registry.register_archive_codec(codec)
    consumed=[]
    registry.read_members(codec.codec_id,BytesIO(b'owned'),index,keys,lambda member,data:consumed.append((member.key,data)),{'variant':codec.variant})
    assert consumed==[(key,b'N' if key=='normal' else b'C') for key in keys]
