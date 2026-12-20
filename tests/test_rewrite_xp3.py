"""Owned synthetic XP3 fixtures; no installed-game bytes or third-party code."""
from io import BytesIO
import random
import struct
import zlib

import itertools
import unittest


def parameterize(name, values):
    def decorate(function):
        function.cases = getattr(function, "cases", []) + [(name, values)]
        return function
    return decorate


def raises(kind, *, match=None):
    case = unittest.TestCase()
    return case.assertRaisesRegex(kind, match) if match else case.assertRaises(kind)

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, CHUNK, MAGIC, VARIANT, XP3ArchiveCodec
from scriptneko.sdk import ArchiveIndex, Cancellation, GameAssetError, PluginError

CONFIG = {"variant": VARIANT}
CHAIN_CONFIG = {"variant": CHAIN_VARIANT}


def chunk(tag, body):
    return tag + struct.pack("<Q", len(body)) + body


def fixture(files=None, *, zipped_index=False, unknown=False, flags=0, index_flag=None,
            bad_checksum=False, child_order=(b"info", b"segm", b"adlr")):
    """Emit the documented field layout from fixture-owned strings/bytes."""
    files = files if files is not None else [("scenario/intro.ks", [(0, b"Synthetic dialogue.\n")])]
    payload = bytearray(MAGIC + bytes(8))
    records = []
    for name, segments in files:
        segment_metadata, expanded = [], bytearray()
        stored_total = 0
        for method, data in segments:
            encoded = zlib.compress(data) if method else data
            segment_metadata.append(struct.pack("<IQQQ", method, len(payload), len(data), len(encoded)))
            payload += encoded
            expanded += data
            stored_total += len(encoded)
        encoded_name = name.encode("utf-16-le")
        info = struct.pack("<IQQH", flags, len(expanded), stored_total, len(encoded_name) // 2) + encoded_name
        checksum = zlib.adler32(expanded) ^ int(bad_checksum)
        metadata = {b"info": info, b"segm": b"".join(segment_metadata), b"adlr": struct.pack("<I", checksum)}
        body = b"".join(chunk(tag, metadata[tag]) for tag in child_order)
        if unknown:
            body += chunk(b"safe", b"fixture-owned opaque metadata")
        records.append(chunk(b"File", body))
    directory = b"".join(records)
    if unknown:
        directory = chunk(b"Test", b"fixture-owned unknown root chunk") + directory
    index_offset = len(payload)
    if zipped_index:
        encoded_directory = zlib.compress(directory)
        block = b"\x01" + struct.pack("<QQ", len(encoded_directory), len(directory)) + encoded_directory
    else:
        block = b"\x00" + struct.pack("<Q", len(directory)) + directory
    if index_flag is not None:
        block = bytes([index_flag]) + block[1:]
    payload[11:19] = struct.pack("<Q", index_offset)
    return bytes(payload) + block


def read(codec, source, index, key):
    result = BytesIO()
    codec.read_member(source, index, key, result, CONFIG)
    return result.getvalue()


def chain_fixture(groups, encodings=None):
    """Arrange owned fixture records across normal continuation blocks."""
    encodings = encodings or [False] * len(groups)
    flat = [file for group in groups for file in group]
    single = fixture(flat)
    directory = struct.unpack_from("<Q", single, 11)[0]
    record_bytes, cursor = [], directory + 9
    while cursor < len(single):
        length = struct.unpack_from("<Q", single, cursor + 4)[0] + 12
        record_bytes.append(single[cursor:cursor + length])
        cursor += length
    payload = bytearray(single[:directory])
    record_position = 0
    for number, (group, zipped) in enumerate(zip(groups, encodings)):
        data = b"".join(record_bytes[record_position:record_position + len(group)])
        record_position += len(group)
        flag = int(zipped) | (0x80 if number < len(groups) - 1 else 0)
        if zipped:
            compressed = zlib.compress(data)
            block = bytes([flag]) + struct.pack("<QQ", len(compressed), len(data)) + compressed
        else:
            block = bytes([flag]) + struct.pack("<Q", len(data)) + data
        payload += block
        if flag & 0x80:
            payload += struct.pack("<Q", len(payload) + 8)
    return bytes(payload)


def test_chain_variant_preserves_empty_blocks_encodings_and_record_order():
    raw = chain_fixture([[], [("first.ks", [(1, b"original")])], [("last.bin", [(0, b"last")])]],
                        [False, True, False])
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    with raises(GameAssetError):
        codec.inspect(source, CONFIG)
    index = codec.inspect(source, CHAIN_CONFIG)
    assert [b.flag for b in index.state.blocks] == [0x80, 0x81, 0]
    assert [len(b.chunks) for b in index.state.blocks] == [0, 1, 1]
    output = BytesIO()
    codec.rebuild(source, index, {}, output, CHAIN_CONFIG)
    assert output.getvalue() == raw
    output = BytesIO()
    codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed")}, output, CHAIN_CONFIG)
    rebuilt = output.getvalue()
    assert rebuilt[19:len(raw)] == raw[19:]
    again = codec.inspect(BytesIO(rebuilt), CHAIN_CONFIG)
    assert [b.flag for b in again.state.blocks] == [0x80, 0x81, 0]
    assert [len(b.chunks) for b in again.state.blocks] == [0, 1, 1]
    assert [m.name for m in again.members] == ["first.ks", "last.bin"]
    for member, expected in zip(again.members, [b"changed", b"last"]):
        result = BytesIO()
        codec.read_member(BytesIO(rebuilt), again, member.key, result, CHAIN_CONFIG)
        assert result.getvalue() == expected


def test_chain_cycles_overlap_block_budget_and_unknown_flags_rejected():
    raw = chain_fixture([[], [("last.bin", [(0, b"last")])]])
    directory = struct.unpack_from("<Q", raw, 11)[0]
    for next_pointer in (directory, directory + 1):
        mutated = bytearray(raw)
        struct.pack_into("<Q", mutated, directory + 9, next_pointer)
        with raises(GameAssetError):
            XP3ArchiveCodec().inspect(BytesIO(mutated), CHAIN_CONFIG)
    with raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(chain_fixture([[]] * 129)), CHAIN_CONFIG)
    for flag in (0x82, 0x88, 0x40, 0xff):
        mutated = bytearray(raw)
        mutated[directory] = flag
        with raises(GameAssetError):
            XP3ArchiveCodec().inspect(BytesIO(mutated), CHAIN_CONFIG)
    mutated = bytearray(raw)
    struct.pack_into("<Q", mutated, directory + 1, 32 * 1024**2 + 1)
    with raises(GameAssetError) as failure:
        XP3ArchiveCodec().inspect(BytesIO(mutated), CHAIN_CONFIG)
    assert failure.exception.code == "limit"


def test_chained_protected_metadata_summary_never_reads_member_payload():
    # Build the protected synthetic variant before arranging its chain, keeping
    # the owned fixture's payload byte range clearly separate from metadata.
    plain = bytearray(chain_fixture([[], [("protected.bin", [(0, b"DO NOT READ")])]]))
    directory = struct.unpack_from("<Q", plain, 11)[0]
    info = plain.index(b"info", directory)
    struct.pack_into("<I", plain, info + 12, 0x80000000)

    class NoPayload(BytesIO):
        def read(self, amount=-1):
            assert amount >= 0
            assert not (self.tell() < directory and self.tell() + amount > 19)
            return super().read(amount)

    codec = XP3ArchiveCodec()
    summary = codec.metadata_summary(NoPayload(plain))
    assert summary["index_block_count"] == 2
    assert summary["protected_members"] == 1
    assert summary["payload_read"] is False
    with raises(GameAssetError) as failure:
        codec.inspect(NoPayload(plain), CHAIN_CONFIG)
    assert failure.exception.code == "protected"


@parameterize("zipped_index", [False, True])
def test_raw_zlib_segmented_members_and_stable_order(zipped_index):
    raw = fixture([("z.ks", [(0, b"first"), (1, b" second")]), ("a.ks", [(1, b"last")]),
                   ("empty.bin", [(0, b"")])], zipped_index=zipped_index)
    source = BytesIO(raw)
    codec = XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    assert [m.name for m in index.members] == ["z.ks", "a.ks", "empty.bin"]
    assert [m.key for m in index.members] == ["member-000000", "member-000001", "member-000002"]
    assert [read(codec, source, index, m.key) for m in index.members] == [b"first second", b"last", b""]


@parameterize("zipped_index", [False, True])
@parameterize("unknown", [False, True])
def test_empty_rebuild_preserves_every_original_byte(zipped_index, unknown):
    raw = fixture(zipped_index=zipped_index, unknown=unknown)
    source, output = BytesIO(raw), BytesIO()
    codec = XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    codec.rebuild(source, index, {}, output, CONFIG)
    assert output.getvalue() == raw


def test_identical_replacement_is_byte_exact():
    raw = fixture(zipped_index=True)
    codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
    index = codec.inspect(source, CONFIG)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(b"Synthetic dialogue.\n")}, output, CONFIG)
    assert output.getvalue() == raw


@parameterize("zipped_index", [False, True])
def test_edit_appends_data_and_directory_preserving_untouched_offsets(zipped_index):
    raw = fixture([("first.ks", [(0, b"a"), (1, b"b")]), ("opaque.bin", [(1, b"unchanged")])],
                  zipped_index=zipped_index, child_order=(b"adlr", b"info", b"segm"))
    source, output, codec = BytesIO(raw), BytesIO(), XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    untouched_record = index.members[1].state
    codec.rebuild(source, index, {index.members[0].key: BytesIO(b"replacement text")}, output, CONFIG)
    rebuilt = output.getvalue()
    assert rebuilt[:11] == raw[:11]
    assert rebuilt[19:len(raw)] == raw[19:]
    assert struct.unpack_from("<Q", rebuilt, 11)[0] == len(raw) + len(b"replacement text")
    again = codec.inspect(BytesIO(rebuilt), CONFIG)
    assert again.members[1].state.raw == untouched_record.raw
    assert again.members[1].state.segments == untouched_record.segments
    assert [c[0] for c in again.members[0].state.chunks] == [b"adlr", b"info", b"segm"]
    assert read(codec, BytesIO(rebuilt), again, again.members[0].key) == b"replacement text"
    assert read(codec, BytesIO(rebuilt), again, again.members[1].key) == b"unchanged"


def test_unknown_chunks_reject_changed_rebuild_before_output():
    codec, source, output = XP3ArchiveCodec(), BytesIO(fixture(unknown=True)), BytesIO()
    index = codec.inspect(source, CONFIG)
    with raises(GameAssetError, match="unknown chunks"):
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b"new")}, output, CONFIG)
    assert output.getvalue() == b""


def test_identical_replacement_with_unknown_chunks_remains_byte_exact():
    raw = fixture(unknown=True)
    codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
    index = codec.inspect(source, CONFIG)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(b"Synthetic dialogue.\n")}, output, CONFIG)
    assert output.getvalue() == raw


@parameterize("flags", [0x80000000, 1, 0x80000001])
def test_protection_and_custom_flags_rejected_before_payload_read(flags):
    raw = fixture(flags=flags)
    offset = struct.unpack_from("<Q", raw, 11)[0]

    class NoPayload(BytesIO):
        def read(self, amount=-1):
            assert amount >= 0
            start = self.tell()
            assert not (start < offset and start + amount > 19)
            return super().read(amount)

    codec = XP3ArchiveCodec()
    summary = codec.metadata_summary(NoPayload(raw))
    assert summary["info_flags"] == {f"0x{flags:08x}": 1}
    assert summary["payload_read"] is False
    with raises(GameAssetError):
        codec.inspect(NoPayload(raw), CONFIG)


@parameterize("flag", [0x80, 0x81, 2, 8, 0x40])
def test_unsupported_index_flags_fail_closed(flag):
    with raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(fixture(index_flag=flag)), CONFIG)


@parameterize("name", ["../escape.ks", "/absolute.ks", "C:/drive.ks", "back\\slash.ks", "CON.txt"])
def test_unsafe_member_names_rejected(name):
    with raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(fixture([(name, [(0, b"owned")])])), CONFIG)


def test_case_collisions_rejected():
    with raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(fixture([("A.ks", [(0, b"a")]), ("a.ks", [(0, b"b")])])), CONFIG)


def test_bad_checksum_and_payload_mutation_rejected():
    codec = XP3ArchiveCodec()
    for bad in (fixture(bad_checksum=True), fixture()):
        source = BytesIO(bad)
        index = codec.inspect(source, CONFIG)
        if bad == fixture():
            source.seek(19)
            source.write(b"X")
        with raises(GameAssetError, match="checksum"):
            read(codec, source, index, index.members[0].key)


def test_index_mutation_and_foreign_index_rejected():
    source, codec = BytesIO(fixture()), XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    source.seek(len(source.getvalue()) - 1)
    source.write(b"X")
    with raises(GameAssetError) as failure:
        read(codec, source, index, index.members[0].key)
    assert failure.exception.code == "conflict"
    forged = ArchiveIndex(codec.codec_id, tuple(index.members), None)
    with raises(GameAssetError):
        read(codec, BytesIO(fixture()), forged, index.members[0].key)


@parameterize("mutation", ["pointer", "chunk_size", "segment_offset", "expanded_size", "segment_method"])
def test_bounds_and_unknown_segment_variants_rejected(mutation):
    raw = bytearray(fixture())
    directory = struct.unpack_from("<Q", raw, 11)[0]
    if mutation == "pointer":
        struct.pack_into("<Q", raw, 11, len(raw) + 1)
    elif mutation == "chunk_size":
        struct.pack_into("<Q", raw, directory + 9 + 4, len(raw) * 10)
    elif mutation == "segment_offset":
        at = raw.index(b"segm", directory)
        struct.pack_into("<Q", raw, at + 12 + 4, directory)
    elif mutation == "expanded_size":
        at = raw.index(b"info", directory)
        struct.pack_into("<Q", raw, at + 12 + 4, 256 * 1024**2 + 1)
    else:
        at = raw.index(b"segm", directory)
        struct.pack_into("<I", raw, at + 12, 0x08)
    with raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(raw), CONFIG)


def test_decompression_bomb_bound_and_trailing_stream_rejected():
    raw = bytearray(fixture([("bomb.bin", [(1, b"a" * 200000)])]))
    directory = struct.unpack_from("<Q", raw, 11)[0]
    info, segm = raw.index(b"info", directory), raw.index(b"segm", directory)
    struct.pack_into("<Q", raw, info + 12 + 4, 1)
    struct.pack_into("<Q", raw, segm + 12 + 12, 1)
    codec, source = XP3ArchiveCodec(), BytesIO(raw)
    index = codec.inspect(source, CONFIG)
    with raises(GameAssetError) as failure:
        read(codec, source, index, index.members[0].key)
    assert failure.exception.code == "limit"
    with raises(GameAssetError):
        list(codec._inflate([zlib.compress(b"a") + b"trailing"], 1))


def test_bounded_stream_reads_and_cancellation():
    class Bounded(BytesIO):
        def read(self, amount=-1):
            assert 0 <= amount <= CHUNK
            return super().read(min(amount, 997))

    raw = fixture([("large.bin", [(0, b"raw" * 50000), (1, b"zip" * 50000)])], zipped_index=True)
    codec, source = XP3ArchiveCodec(), Bounded(raw)
    index = codec.inspect(source, CONFIG)
    assert len(read(codec, source, index, index.members[0].key)) == 300000
    output = BytesIO()
    codec.rebuild(source, index, {}, output, CONFIG)
    assert output.getvalue() == raw
    cancelled = XP3ArchiveCodec(Cancellation(lambda: True))
    with raises(PluginError) as failure:
        cancelled.inspect(Bounded(raw), CONFIG)
    assert failure.exception.code == "cancelled"


def test_cancellation_interrupts_an_active_member_stream():
    raw = fixture([("large.bin", [(0, b"x" * 1024**2)])])
    codec, source = XP3ArchiveCodec(), BytesIO(raw)
    index = codec.inspect(source, CONFIG)
    output = BytesIO()
    codec.cancellation = Cancellation(lambda: bool(output.getvalue()))
    with raises(PluginError) as failure:
        codec.read_member(source, index, index.members[0].key, output, CONFIG)
    assert failure.exception.code == "cancelled"
    assert 0 < len(output.getvalue()) < 1024**2


def test_config_and_unknown_replacement_rejected():
    codec, source = XP3ArchiveCodec(), BytesIO(fixture())
    for bad in ({}, {"variant": "auto"}, {"variant": VARIANT, "filter": "custom"}):
        with raises(GameAssetError):
            codec.inspect(source, bad)
    index = codec.inspect(source, CONFIG)
    output = BytesIO()
    with raises(GameAssetError):
        codec.rebuild(source, index, {"absent": BytesIO(b"x")}, output, CONFIG)
    assert output.getvalue() == b""


def test_truncation_and_deterministic_mutation_corpus_is_bounded():
    seed = fixture(zipped_index=True)
    codec = XP3ArchiveCodec()
    corpus = [seed[:cut] for cut in range(len(seed))]
    generator = random.Random(77421)
    for _ in range(150):
        raw = bytearray(seed)
        for _ in range(generator.randint(1, 4)):
            raw[generator.randrange(len(raw))] ^= generator.randrange(1, 256)
        corpus.append(bytes(raw))
    for raw in corpus:
        try:
            source = BytesIO(raw)
            index = codec.inspect(source, CONFIG)
            for member in index.members:
                read(codec, source, index, member.key)
        except GameAssetError:
            pass


def pytest_generate_tests(metafunc):
    # Keep the exact same combinations for pytest and unittest discovery.
    for name, values in getattr(metafunc.function, "cases", ()):
        metafunc.parametrize(name, values)


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name, function in list(globals().items()):
        if not name.startswith("test_") or not callable(function):
            continue
        parameters = getattr(function, "cases", [])
        combinations = itertools.product(*(values for _, values in parameters)) if parameters else [()]
        for values in combinations:
            arguments = dict(zip((key for key, _ in parameters), values))
            def run(function=function, arguments=arguments):
                function(**arguments)
            description = name + (" " + repr(arguments) if arguments else "")
            suite.addTest(unittest.FunctionTestCase(run, description=description))
    return suite


if __name__ == "__main__":
    unittest.main()
