"""A public single-file archive is a streamed native file, including empty ones."""
from dataclasses import replace
from io import BytesIO
from types import MappingProxyType
import unittest
from unittest.mock import patch

import scriptneko.sdk as sdk
from scriptneko.game_assets import single_file
from scriptneko.sdk import ArchiveIndex, GameAssetError, SingleFileArchiveCodec


CONFIG = {"member_name": "scenarios/日本語.bin"}


class Bounded(BytesIO):
    def read(self, size=-1):
        if not 0 <= size <= single_file.CHUNK:
            raise AssertionError("An unbounded native read was attempted")
        return super().read(min(size, 17003))

    def write(self, raw):
        if len(raw) > single_file.CHUNK:
            raise AssertionError("An unbounded native write was attempted")
        return super().write(raw)


class SingleFileArchiveTests(unittest.TestCase):
    def setUp(self):
        self.codec = SingleFileArchiveCodec("example:single")

    def test_public_identity_and_native_empty_binary_large_roundtrips(self):
        self.assertIs(sdk.SingleFileArchiveCodec, SingleFileArchiveCodec)
        for identity, version in (("invalid", "1.0.0"), (None, "1.0.0"), ("example:x", "bad")):
            with self.assertRaises(GameAssetError):
                SingleFileArchiveCodec(identity, version)
        for raw in (b"", b"\xff\0native\r\n", b"0123456789" * 230_000):
            with self.subTest(size=len(raw)):
                source = Bounded(raw)
                index = self.codec.inspect(source, MappingProxyType(CONFIG))
                self.assertEqual([(m.key, m.name, m.size) for m in index.members], [("0", CONFIG["member_name"], len(raw))])
                output = Bounded()
                self.codec.read_member(source, index, "0", output, CONFIG)
                self.assertEqual(output.getvalue(), raw)
                for mapping in ({}, {"0": Bounded(raw)}):
                    output = Bounded()
                    self.codec.rebuild(source, index, mapping, output, CONFIG)
                    self.assertEqual(output.getvalue(), raw)

    def test_modified_native_payload_has_no_wrapper_and_can_be_empty(self):
        index = self.codec.inspect(BytesIO(b"old"), CONFIG)
        for replacement in (b"", b"new\0\xff", b"new" * 500_000):
            output = Bounded()
            self.codec.rebuild(BytesIO(b"old"), index, {"0": Bounded(replacement)}, output, CONFIG)
            self.assertEqual(output.getvalue(), replacement)
            inspected = self.codec.inspect(Bounded(output.getvalue()), CONFIG)
            self.assertEqual(inspected.members[0].size, len(replacement))

    def test_source_hash_and_configuration_fail_before_output(self):
        index = self.codec.inspect(BytesIO(b"original"), CONFIG)
        for raw, config in ((b"changed!", CONFIG), (b"short", CONFIG),
                            (b"original", {"member_name": "other.bin"})):
            for operation in ("read", "rebuild"):
                output = BytesIO()
                with self.subTest(operation=operation), self.assertRaises(GameAssetError) as error:
                    if operation == "read":
                        self.codec.read_member(BytesIO(raw), index, "0", output, config)
                    else:
                        self.codec.rebuild(BytesIO(raw), index, {}, output, config)
                self.assertEqual(error.exception.code, "conflict")
                self.assertEqual(output.getvalue(), b"")

    def test_original_index_bound_to_codec_version_and_member_identity(self):
        raw = b"native"
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        fake = ArchiveIndex(index.codec_id, tuple(replace(member) for member in index.members), index.state)
        for codec, inspected in ((self.codec, fake), (self.codec, replace(index, state=None)),
                                 (SingleFileArchiveCodec("other:single"), index),
                                 (SingleFileArchiveCodec("example:single", "2.0.0"), index)):
            with self.assertRaises(GameAssetError):
                codec.rebuild(BytesIO(raw), inspected, {}, BytesIO(), CONFIG)

    def test_portable_member_path_policy_and_strict_config(self):
        for config in (None, {}, {**CONFIG, "extra": True}, {"member_name": None},
                       *({"member_name": name} for name in ("../escape", "/absolute", "C:/x", "a\\b", "CON.txt", "", "\ud800"))):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(), config)

    def test_source_and_replacement_budgets_checked_before_reads(self):
        raw = b"12345"
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        with patch.object(single_file, "MAX_MEMBER_BYTES", 4):
            with self.assertRaises(GameAssetError) as error:
                self.codec.inspect(BytesIO(raw), CONFIG)
            self.assertEqual(error.exception.code, "limit")
        with patch.object(single_file, "MAX_MEMBER_BYTES", 8):
            with self.assertRaises(GameAssetError) as error:
                self.codec.rebuild(BytesIO(raw), index, {"0": BytesIO(b"x" * 9)}, BytesIO(), CONFIG)
            self.assertEqual(error.exception.code, "limit")

    def test_distinct_streams_unknown_members_and_invalid_outputs(self):
        source = BytesIO(b"native")
        index = self.codec.inspect(source, CONFIG)
        for mapping in (None, [], {"missing": BytesIO()}, {0: BytesIO()},
                        {"0": source}, {"0": None}, {"0": b"raw"}):
            with self.subTest(mapping=mapping), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, mapping, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, index, "0", source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, index, "unknown", BytesIO(), CONFIG)
        empty = self.codec.inspect(BytesIO(), CONFIG)
        for output in (None, b"", BytesIO(b"closed")):
            if isinstance(output, BytesIO):
                output.close()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(BytesIO(), empty, {}, output, CONFIG)
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {"0": output}, output, CONFIG)

    def test_nonbinary_short_and_invalid_stream_operations_are_domain_errors(self):
        class BadRead(BytesIO):
            def read(self, size=-1):
                return "not bytes"
        class Truncated(BytesIO):
            def read(self, size=-1):
                return b""
        class ShortWrite(BytesIO):
            def write(self, raw):
                return len(raw) - 1
        for source in (None, b"native", BadRead(b"native"), Truncated(b"native")):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(source, CONFIG)
        source = BytesIO(b"native")
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, index, "0", ShortWrite(), CONFIG)

    def test_source_mutation_during_copy_cannot_report_a_successful_export(self):
        class Mutating(BytesIO):
            def __init__(self):
                super().__init__(b"native")
                self.reads = 0

            def read(self, size=-1):
                self.reads += 1
                return b"change" if self.reads == 3 else super().read(size)

        for operation in ("read", "rebuild"):
            source = Mutating()
            index = self.codec.inspect(source, CONFIG)
            with self.subTest(operation=operation), self.assertRaises(GameAssetError) as error:
                if operation == "read":
                    self.codec.read_member(source, index, "0", BytesIO(), CONFIG)
                else:
                    self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)
            self.assertEqual(error.exception.code, "conflict")


if __name__ == "__main__":
    unittest.main()
