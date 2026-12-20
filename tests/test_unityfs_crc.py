"""CRC of independently built UnityFS data; no game files or executables."""
from io import BytesIO
import unittest
import zlib

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.unityfs_crc import uncompressed_crc32
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from tests.test_rewrite_unity_native_bundle import bundle


class UnityFSCrcTests(unittest.TestCase):
    def test_crc_covers_entire_expanded_stream_including_gaps(self):
        files = [('one', b'FIRST' * 1000), ('two', bytes(range(256)) * 400)]
        expanded = b'OWNED-GAP' + b''.join(data + b'OWNED-INTER-NODE-GAP' for _, data in files)
        expected = zlib.crc32(expanded) & 0xffffffff
        for method, version in ((0, 6), (2, 6), (1, 8), (2, 8)):
            with self.subTest(method=method, version=version):
                source = BytesIO(bundle(files, method=method, version=version))
                self.assertEqual(uncompressed_crc32(source), expected)

    def test_invalid_stream_and_cancellation_fail_closed(self):
        with self.assertRaises(GameAssetError):
            uncompressed_crc32(BytesIO(b'not a unity bundle'))

        class Stop:
            def check(self):
                raise RuntimeError('cancelled by test')

        with self.assertRaisesRegex(RuntimeError, 'cancelled by test'):
            uncompressed_crc32(BytesIO(bundle([('one', b'owned')])), cancellation=Stop())

    def test_crc_after_rebuild_includes_preserved_old_and_new_virtual_bytes(self):
        raw = bundle([('one', b'ORIGINAL'), ('two', b'KEEP')], method=2, version=8)
        source, output = BytesIO(raw), BytesIO()
        archive = PlainUnityFSArchiveCodec()
        config = {'variant': VARIANT}
        index = archive.inspect(source, config)
        archive.rebuild(source, index, {index.members[0].key: BytesIO(b'REPLACEMENT')}, output, config)
        expanded = (b'OWNED-GAP' + b'ORIGINAL' + b'OWNED-INTER-NODE-GAP'
                    + b'KEEP' + b'OWNED-INTER-NODE-GAP' + b'REPLACEMENT')
        self.assertEqual(uncompressed_crc32(output), zlib.crc32(expanded) & 0xffffffff)
        self.assertNotEqual(uncompressed_crc32(source), uncompressed_crc32(output))

    def test_mutation_after_initial_fingerprint_is_rejected(self):
        original = bundle([('one', bytes(range(256)) * 20)], method=0, version=6)

        class ChangedSource(BytesIO):
            changed = False

            def read(self, size=-1):
                result = super().read(size)
                # The first full-size read is the original-byte fingerprint;
                # change a payload byte after supplying that fingerprint.
                if size == len(original) and not self.changed:
                    self.changed = True
                    saved = self.tell()
                    self.seek(len(original) - 1)
                    super().write(bytes((original[-1] ^ 1,)))
                    self.seek(saved)
                return result

        source = ChangedSource(original)
        with self.assertRaises(GameAssetError) as raised:
            uncompressed_crc32(source)
        self.assertTrue(source.changed)
        self.assertEqual(raised.exception.code, 'conflict')


if __name__ == '__main__':
    unittest.main()
