"""Owned synthetic ASAR fixtures only. SPDX-License-Identifier: GPL-3.0-only"""
from dataclasses import replace
from io import BytesIO
import json
import struct
from threading import Barrier, Event, Thread, current_thread
import unittest
from unittest.mock import patch

from plugins.vn_tyrano_electron.archive import AsarArchiveCodec, VARIANT
from scriptneko.sdk import Cancellation, GameAssetError, PluginError

CONFIG = {"variant": VARIANT}


def fixture(files, *, suffix=b""):
    metadata, payload = {"files": {}}, bytearray()
    for name, raw in files:
        node = metadata
        parts = name.split("/")
        for part in parts[:-1]:
            node = node["files"].setdefault(part, {"files": {}})
        node["files"][parts[-1]] = {"size": len(raw), "offset": str(len(payload))}
        payload.extend(raw)
    return framed(json.dumps(metadata, ensure_ascii=False).encode()) + payload + suffix


def framed(raw):
    padded = (len(raw) + 3) // 4 * 4
    size = padded + 8
    return struct.pack("<IIII", 4, size, size - 4, len(raw)) + raw + b"\0" * (padded - len(raw))


def independent(raw):
    """Small separate format oracle used only on generated fixtures."""
    h = struct.unpack("<I", raw[4:8])[0]
    j = struct.unpack("<I", raw[12:16])[0]
    document = json.loads(raw[16:16 + j])
    result = {}
    def walk(files, prefix=""):
        for name, entry in files.items():
            name = prefix + name
            if "files" in entry:
                walk(entry["files"], name + "/")
            else:
                start = h + 8 + int(entry["offset"])
                result[name] = raw[start:start + entry["size"]]
    walk(document["files"])
    return result, h + 8


class Bounded(BytesIO):
    def read(self, size=-1):
        if not 0 <= size <= 65536:
            raise AssertionError("Unbounded source read")
        return super().read(size)


class AsarTests(unittest.TestCase):
    def setUp(self):
        self.codec = AsarArchiveCodec()
        self.raw = bytes(fixture([("data/scenario/own.ks", b"Original[p]\r\n"),
                                  ("data/image/owned.png", b"opaque-own-image"),
                                  ("empty", b"")], suffix=b"OWN-TRAILER"))
        self.source = Bounded(self.raw)
        self.index = self.codec.inspect(self.source, CONFIG)

    def test_index_names_sizes_and_bounded_reads(self):
        self.assertEqual([m.name for m in self.index.members],
                         ["data/scenario/own.ks", "data/image/owned.png", "empty"])
        self.assertEqual([m.size for m in self.index.members], [13, 16, 0])
        self.assertEqual(self.index.state.raw_header, self.raw[:self.index.state.payload_start])

    def test_noop_and_equal_edit_are_byte_exact(self):
        for changes in ({}, {self.index.members[0].key: BytesIO(b"Original[p]\r\n")}):
            output = BytesIO()
            self.codec.rebuild(self.source, self.index, changes, output, CONFIG)
            self.assertEqual(output.getvalue(), self.raw)

    def test_shorter_longer_unicode_and_empty_edit_preserve_all_original_payload(self):
        for value in (b"", b"x", "Owned żółw 日本語[p]\n".encode(), b"own" * 50000):
            with self.subTest(size=len(value)):
                output = BytesIO()
                self.codec.rebuild(self.source, self.index,
                                   {self.index.members[0].key: Bounded(value)}, output, CONFIG)
                built = output.getvalue()
                files, start = independent(built)
                self.assertEqual(files["data/scenario/own.ks"], value)
                self.assertEqual(files["data/image/owned.png"], b"opaque-own-image")
                self.assertEqual(files["empty"], b"")
                old_payload = self.raw[self.index.state.payload_start:]
                self.assertEqual(built[start:start + len(old_payload)], old_payload)
                self.assertTrue(built.endswith(value) if value else True)
                reparsed = self.codec.inspect(Bounded(built), CONFIG)
                self.assertEqual(tuple(m.name for m in reparsed.members), tuple(m.name for m in self.index.members))

    def test_two_edits_and_zero_length_append(self):
        changes = {self.index.members[0].key: BytesIO(b""), self.index.members[2].key: BytesIO(b"owned")}
        out = BytesIO()
        self.codec.rebuild(self.source, self.index, changes, out, CONFIG)
        files, _ = independent(out.getvalue())
        self.assertEqual(files["data/scenario/own.ks"], b"")
        self.assertEqual(files["empty"], b"owned")

    def test_member_read_uses_original_pinned_index(self):
        out = BytesIO()
        self.codec.read_member(self.source, self.index, self.index.members[1].key, out, CONFIG)
        self.assertEqual(out.getvalue(), b"opaque-own-image")

    def test_unicode_names_and_empty_directories(self):
        value = {"files": {"żółw": {"files": {}}, "owned 日本語": {"size": 1, "offset": "0", "executable": False}}}
        index = self.codec.inspect(BytesIO(framed(json.dumps(value, ensure_ascii=False).encode()) + b"x"), CONFIG)
        self.assertEqual(index.members[0].name, "owned 日本語")
        self.assertFalse(index.members[0].state.executable)

    def test_unknown_integrity_links_unpacked_are_not_bypassed(self):
        for extra in ({"integrity": {}}, {"link": "other"}, {"unpacked": True}, {"transform": "unknown"}):
            entry = {"size": 1, "offset": "0", **extra}
            with self.subTest(extra=extra), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(framed(json.dumps({"files": {"own": entry}}).encode()) + b"x"), CONFIG)

    def test_duplicate_nonfinite_and_invalid_utf8_json_rejected(self):
        values = (b'{"files":{},"files":{}}', b'{"files":{"own":{"size":NaN,"offset":"0"}}}', b'{"files":{"\xff":{}}}')
        for value in values:
            with self.subTest(value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(framed(value)), CONFIG)

    def test_bool_or_noncanonical_offsets_lengths_and_properties_rejected(self):
        for entry in ({"size": True, "offset": "0"}, {"size": 1, "offset": "00"},
                      {"size": 1, "offset": "1.0"}, {"size": 1, "offset": "١"},
                      {"size": 1, "offset": str(1 << 64)}, {"size": 1, "offset": "1"},
                      {"size": 1, "offset": "0", "executable": 1},
                      {"size": 1, "offset": "0", "unpacked": 0}):
            with self.subTest(entry=entry), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(framed(json.dumps({"files": {"own": entry}}).encode()) + b"x"), CONFIG)

    def test_paths_and_normalization_case_collisions_rejected(self):
        for names in ([".."], ["a/b"], ["a\\b"], ["NUL"], ["a."], ["A", "a"], ["é", "e\u0301"], ["\ud800"]):
            value = {"files": {name: {"files": {}} for name in names}}
            with self.subTest(names=names), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(framed(json.dumps(value).encode())), CONFIG)

    def test_aliasing_and_partial_overlap_rejected(self):
        for offset in ("0", "1"):
            value = {"files": {"a": {"size": 2, "offset": "0"}, "b": {"size": 1, "offset": offset}}}
            with self.subTest(offset=offset), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(framed(json.dumps(value).encode()) + b"ab"), CONFIG)

    def test_header_framing_padding_and_truncation_rejected(self):
        cases = [b"", self.raw[:15], self.raw[:self.index.state.payload_start - 1]]
        for offset, value in ((0, 3), (4, 0xffffffff), (8, 1), (12, 0xffffffff)):
            changed = bytearray(self.raw)
            struct.pack_into("<I", changed, offset, value)
            cases.append(bytes(changed))
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)

    def test_all_public_and_opaque_snapshot_fields_are_bound(self):
        member = self.index.members[0]
        self.codec.read_member(self.source, replace(self.index), member.key, BytesIO(), CONFIG)
        for forged in (
            replace(self.index, members=(replace(member, size=member.size - 1), *self.index.members[1:])),
            replace(self.index, members=(replace(member, state=replace(member.state, offset=1)), *self.index.members[1:])),
            replace(self.index, state=replace(self.index.state, size=self.index.state.size - 1)),
            replace(self.index, state=replace(self.index.state, signature=b"x" * 32)),
        ):
            output = BytesIO()
            with self.assertRaises(GameAssetError):
                self.codec.read_member(self.source, forged, member.key, output, CONFIG)
            self.assertEqual(output.getvalue(), b"")
        forged = replace(self.index)
        object.__setattr__(forged, "_members_by_key", {})
        with self.assertRaises(GameAssetError):
            self.codec.read_member(self.source, forged, member.key, BytesIO(), CONFIG)

    def test_same_length_header_mutation_rejected(self):
        raw = self.raw.replace(b"own.ks", b"new.ks")
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(BytesIO(raw), self.index, {}, BytesIO(), CONFIG)

    def test_cached_facts_do_not_alias_returned_frozen_records(self):
        object.__setattr__(self.index.members[0].state, "offset", 1)
        fresh = self.codec.inspect(self.source, CONFIG)
        self.assertEqual(fresh.members[0].state.offset, 0)
        with self.assertRaises(GameAssetError):
            self.codec.read_member(self.source, self.index, self.index.members[0].key, BytesIO(), CONFIG)
        output = BytesIO()
        self.codec.read_member(self.source, fresh, fresh.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b"Original[p]\r\n")

    def test_alternating_original_output_reads_keep_bounded_parse_work_and_fresh_headers(self):
        from plugins.vn_tyrano_electron import archive as module
        other_raw = self.raw.replace(b"own.ks", b"new.ks")
        codec = AsarArchiveCodec()
        with patch.object(module, "decode_header", wraps=module.decode_header) as decoder:
            original = codec.inspect(BytesIO(self.raw), CONFIG)
            other = codec.inspect(BytesIO(other_raw), CONFIG)
            for _ in range(8):
                for raw, index in ((self.raw, original), (other_raw, other)):
                    output = BytesIO()
                    codec.read_member(BytesIO(raw), index, index.members[0].key, output, CONFIG)
                    self.assertEqual(output.getvalue(), b"Original[p]\r\n")
            self.assertEqual(decoder.call_count, 2)
            # Cached stream/header identity cannot excuse a same-size mutation.
            changed = BytesIO(other_raw.replace(b"new.ks", b"bad.ks"))
            with self.assertRaises(GameAssetError):
                codec.read_member(changed, other, other.members[0].key, BytesIO(), CONFIG)

    def test_aggregate_metadata_cache_budget_evicts_without_weakening_admission(self):
        from plugins.vn_tyrano_electron import archive as module
        other = self.raw.replace(b"own.ks", b"new.ks")
        one = self.codec._metadata_cache_bytes
        with patch.object(module, "MAX_CACHE_BYTES", one + 64):
            index = self.codec.inspect(BytesIO(other), CONFIG)
            self.assertLessEqual(self.codec._metadata_cache_bytes + self.codec._prior_metadata_cache_bytes, one + 64)
            self.assertIsNone(self.codec._prior_metadata_cache)
            output = BytesIO()
            self.codec.read_member(BytesIO(other), index, index.members[0].key, output, CONFIG)
            self.assertEqual(output.getvalue(), b"Original[p]\r\n")

    def test_concurrent_cache_commits_obey_the_aggregate_budget(self):
        from plugins.vn_tyrano_electron import archive as module
        small = bytes(fixture([("small", b"s")]))
        large = [bytes(fixture([(prefix + f"-{n:03d}.bin", b"x") for n in range(20)])) for prefix in ("a", "b")]
        probe = AsarArchiveCodec()
        probe.inspect(BytesIO(small), CONFIG)
        small_bytes = probe._metadata_cache_bytes
        probe.inspect(BytesIO(large[0]), CONFIG)
        limit = small_bytes + probe._metadata_cache_bytes + 64
        barrier = Barrier(2)
        class Concurrent(AsarArchiveCodec):
            def store_facts(self, candidate, count):
                if len(candidate[2]) == 20:
                    barrier.wait(timeout=5)
                return super().store_facts(candidate, count)
        codec, failures, results = Concurrent(), [], []
        codec.inspect(BytesIO(small), CONFIG)
        def inspect(raw):
            try:
                results.append(codec.inspect(BytesIO(raw), CONFIG))
            except BaseException as error:
                failures.append(error)
        with patch.object(module, "MAX_CACHE_BYTES", limit):
            threads = [Thread(target=inspect, args=(raw,)) for raw in large]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
                self.assertFalse(thread.is_alive())
            self.assertEqual(failures, [])
            self.assertEqual({index.members[0].name[0] for index in results}, {"a", "b"})
            self.assertLessEqual(codec._metadata_cache_bytes + codec._prior_metadata_cache_bytes, limit)

    def test_cache_lookup_pins_matching_facts_across_concurrent_eviction(self):
        selected, release = Event(), Event()
        class Handoff(AsarArchiveCodec):
            def reuse_facts(self, header, size):
                result = super().reuse_facts(header, size)
                if current_thread().name == "owned-first" and result is not None and not selected.is_set():
                    selected.set()
                    if not release.wait(timeout=5):
                        raise AssertionError("Test handoff timed out")
                return result
        codec, results, failures = Handoff(), [], []
        raw_a = bytes(fixture([("a.bin", b"AAAA")]))
        codec.inspect(BytesIO(raw_a), CONFIG)
        def inspect():
            try:
                results.append(codec.inspect(BytesIO(raw_a), CONFIG))
            except BaseException as error:
                failures.append(error)
        worker = Thread(target=inspect, name="owned-first")
        worker.start()
        try:
            self.assertTrue(selected.wait(timeout=5))
            for name in ("b.bin", "c.bin"):
                codec.inspect(BytesIO(bytes(fixture([(name, b"BBBB")]))), CONFIG)
        finally:
            release.set()
            worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, [])
        self.assertEqual(results[0].members[0].name, "a.bin")
        output = BytesIO()
        codec.read_member(BytesIO(raw_a), results[0], results[0].members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b"AAAA")

    def test_output_callback_cannot_redirect_a_validated_member_read(self):
        owner = self
        class Mutating(BytesIO):
            def write(self, raw):
                if not raw:
                    object.__setattr__(owner.index.members[0].state, "offset", owner.index.members[1].state.offset)
                return super().write(raw)
        output = Mutating()
        with self.assertRaises(GameAssetError):
            self.codec.read_member(self.source, self.index, self.index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b"Original[p]\r\n")

    def test_output_seek_callback_cannot_redirect_a_rebuild_payload(self):
        owner = self
        class Mutating(BytesIO):
            def seek(self, offset, whence=0):
                object.__setattr__(owner.index.state, "payload_start", owner.index.state.payload_start + 1)
                return super().seek(offset, whence)
        output = Mutating()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.source, self.index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), b"")

    def test_unknown_key_aliases_nonempty_output_and_bad_config_rejected(self):
        for replacement, output, config in (({"unknown": BytesIO(b"x")}, BytesIO(), CONFIG),
                ({self.index.members[0].key: self.source}, BytesIO(), CONFIG),
                ({}, self.source, CONFIG), ({}, BytesIO(b"occupied"), CONFIG),
                ({}, BytesIO(), {"variant": "guess"})):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.rebuild(self.source, self.index, replacement, output, config)

    def test_mutating_replacement_is_refused_before_output(self):
        class Changing(BytesIO):
            def __init__(self):
                super().__init__(b"owned")
                self.reads = 0
            def read(self, size=-1):
                self.reads += 1
                return b"owned" if self.reads == 1 else b"other"
        out = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.source, self.index, {self.index.members[0].key: Changing()}, out, CONFIG)
        self.assertEqual(out.getvalue(), b"")

    def test_cancellation_and_short_writes_are_errors(self):
        cancelled = AsarArchiveCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            cancelled.inspect(self.source, CONFIG)
        class Short:
            def write(self, raw):
                return max(0, len(raw) - 1)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.source, self.index, {}, Short(), CONFIG)


if __name__ == "__main__":
    unittest.main()
