"""Independent malformed-container checks, using only synthetic local files."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scriptneko.game_patches import RUNTIME_VERSION
from scriptneko.game_patches.branding import normalize_branding
from scriptneko.game_patches.delta import ALGORITHM, encode
from scriptneko.game_patches.embedded import (
    BoundedStream, COOKIE, COOKIE_MAGIC, FOOTER, MAGIC, MAX_INDEX,
    inspect_executable, open_member, write_executable,
)
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.install import install_release
from scriptneko.game_patches.reader import load_release


def evidence(raw):
    return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def synthetic_runtime():
    prefix = b'MZ' + b'\0' * 126
    pkg = b'PKG body and TOC'
    return prefix + pkg + COOKIE.pack(COOKIE_MAGIC, len(pkg) + COOKIE.size,
                                     0, len(pkg), 314, b'python314.dll\0')


def json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':')).encode('utf-8')


def manifest_members():
    before, after = b'old synthetic dialogue\0' * 100, b'new synthetic dialogue\0' * 100
    plan = {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
            'files': [{'name': 'scene.arc', 'path': 'scene.arc', **evidence(before)}]}
    plan['fingerprint'] = sha256(json_bytes(plan)).hexdigest()
    delta = BytesIO()
    encode(BytesIO(before), BytesIO(after), delta,
           original_size=len(before), output_size=len(after))
    payload = delta.getvalue()
    value = {'schema_version': 1, 'runtime_version': RUNTIME_VERSION,
             'release_id': 'c' * 32, 'locale': 'pl',
             'branding': normalize_branding({'title': 'Synthetic test', 'version': '1'}),
             'profile': {'profile_id': 'synthetic', 'profile_version': '1',
                         'engine': 'Synthetic', 'title': 'Synthetic game', 'codecs': []},
             'plan': plan,
             'files': [{'name': 'scene.arc', 'path': 'scene.arc',
                        'original': evidence(before), 'output': evidence(after),
                        'payload': {'path': 'payload/0000.snd', 'algorithm': ALGORITHM,
                                    **evidence(payload)}}]}
    return {'patch.json': json_bytes(value), 'payload/0000.snd': payload}, before, after


def envelope(members, *, mutate_index=None, raw_index=None, footer_override=None):
    """Construct bytes independently of the production container writer."""
    runtime = synthetic_runtime()
    _, pkg_length, *_ = COOKIE.unpack(runtime[-COOKIE.size:])
    split = len(runtime) - pkg_length
    data, rows = bytearray(), []
    for name, raw in sorted(members.items()):
        rows.append({'path': name, 'offset': len(data), **evidence(raw)})
        data.extend(raw)
    index = {'schema_version': 1, 'entries': rows}
    if mutate_index:
        mutate_index(index)
    raw = json_bytes(index) if raw_index is None else raw_index
    footer = [MAGIC, len(raw), len(data) + len(raw) + FOOTER.size, sha256(raw).digest()]
    if footer_override:
        footer_override(footer)
    return runtime[:split] + bytes(data) + raw + FOOTER.pack(*footer) + runtime[split:]


class EmbeddedReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='sn-embedded-review-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def executable(self, raw, name='patch.exe'):
        path = self.root / name
        path.write_bytes(raw)
        return path

    def test_writer_keeps_original_carchive_and_runtime_bytes_intact(self):
        runtime = self.executable(synthetic_runtime(), 'runtime.exe')
        source = self.root / 'manifest'
        source.write_bytes(b'{}' + COOKIE_MAGIC + b' arbitrary archive marker')
        result = self.root / 'result.exe'
        actual = write_executable(runtime, {'patch.json': source}, result,
                                  expected_runtime=evidence(runtime.read_bytes()))
        raw = result.read_bytes()
        base = runtime.read_bytes()
        _, pkg_size, *_ = COOKIE.unpack(base[-COOKIE.size:])
        start = len(base) - pkg_size
        self.assertEqual(raw[:start], base[:start])
        self.assertEqual(raw[-pkg_size:], base[start:])
        self.assertEqual(actual, evidence(raw))
        self.assertEqual(inspect_executable(result), {'patch.json': evidence(source.read_bytes())})
        with open_member(result, 'patch.json') as stream:
            self.assertEqual(stream.read(), source.read_bytes())

    def test_footer_sizes_cookie_trailing_bytes_and_index_hash_fail_closed(self):
        members, _, _ = manifest_members()
        bad = [envelope(members) + b'unsigned trailer', envelope(members)[:-1],
               envelope(members, footer_override=lambda footer: footer.__setitem__(1, 2**64 - 1)),
               envelope(members, footer_override=lambda footer: footer.__setitem__(2, 2**64 - 1)),
               envelope(members, footer_override=lambda footer: footer.__setitem__(3, b'\0' * 32)),
               envelope(members, footer_override=lambda footer: footer.__setitem__(0, b'other format'))]
        for index, raw in enumerate(bad):
            with self.subTest(index=index), self.assertRaises(PatchError):
                inspect_executable(self.executable(raw))

    def test_member_gaps_overlaps_aliases_unknown_members_and_duplicate_keys_rejected(self):
        members, _, _ = manifest_members()
        changes = [lambda value: value['entries'][1].__setitem__('offset', 0),
                   lambda value: value['entries'][1].__setitem__('offset', 2**63),
                   lambda value: value['entries'][0].__setitem__('offset', False),
                   lambda value: value['entries'][0].__setitem__('size', True),
                   lambda value: value['entries'][1].__setitem__('path', 'patch.json'),
                   lambda value: value['entries'][1].__setitem__('path', '../outside'),
                   lambda value: value['entries'][1].__setitem__('path', 'payload/8192.snd'),
                   lambda value: value['entries'][1].__setitem__('path', 'payload/0000.snd:stream'),
                   lambda value: value['entries'][1].__setitem__('path', 'README.txt'),
                   lambda value: value['entries'].reverse(),
                   lambda value: value.__setitem__('schema_version', True)]
        for index, change in enumerate(changes):
            with self.subTest(index=index), self.assertRaises(PatchError):
                inspect_executable(self.executable(envelope(members, mutate_index=change)))
        for raw in (b'{"schema_version":1,"schema_version":1,"entries":[]}',
                    b'{"schema_version":NaN,"entries":[]}', b'[' * 20000):
            with self.subTest(raw=raw[:40]), self.assertRaises(PatchError):
                inspect_executable(self.executable(envelope(members, raw_index=raw)))

    def test_self_consistent_index_cannot_add_unreferenced_members_or_change_payload_digest(self):
        members, _, _ = manifest_members()
        extra = dict(members, **{'payload/0001.snd': b'unreferenced'})
        wrong = dict(members)
        wrong['payload/0000.snd'] = b'wrong payload with a new index digest'
        for value in (extra, wrong):
            with self.subTest(members=list(value)), self.assertRaises(PatchError):
                load_release(self.executable(envelope(value)))

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_payload_corruption_and_self_consistent_bad_delta_never_change_game(self):
        members, before, _ = manifest_members()
        package = self.executable(envelope(members))
        game = self.root / 'game'
        game.mkdir()
        target = game / 'scene.arc'
        target.write_bytes(before)
        raw = bytearray(package.read_bytes())
        raw[128 + len(members['patch.json'])] ^= 0x40
        package.write_bytes(raw)
        with self.assertRaises(PatchError):
            install_release(package, game, backup=True)
        self.assertEqual(target.read_bytes(), before)
        self.assertFalse((game / '.scriptneko').exists())
        value = json.loads(members['patch.json'])
        members['payload/0000.snd'] = b'invalid compressed delta'
        value['files'][0]['payload'].update(evidence(members['payload/0000.snd']))
        members['patch.json'] = json_bytes(value)
        package.write_bytes(envelope(members))
        with self.assertRaises(PatchError):
            install_release(package, game, backup=True)
        self.assertEqual(target.read_bytes(), before)

    def test_slice_cannot_reach_neighbours_or_allocate_unbounded_data(self):
        raw = BytesIO(b'prefixPAYLOADsuffix')
        stream = BoundedStream(raw, 6, 7)
        self.assertEqual(stream.read(100), b'PAYLOAD')
        self.assertEqual(stream.read(1), b'')
        for offset, whence in ((-1, 0), (1, 2), (2**63, 0)):
            with self.subTest(offset=offset), self.assertRaises(PatchError):
                stream.seek(offset, whence)
        stream.seek(0)
        buffer = bytearray(64)
        self.assertEqual(stream.readinto(buffer), 7)
        self.assertEqual(buffer[:7], b'PAYLOAD')
        large = BoundedStream(BytesIO(), 0, MAX_INDEX + 1)
        with self.assertRaises(PatchError):
            large.read()
        stream.close()
        with self.assertRaises(ValueError):
            stream.read(1)

    def test_cancel_and_mismatched_runtime_remove_only_new_destination(self):
        runtime = self.executable(synthetic_runtime(), 'runtime.exe')
        member = self.root / 'manifest'
        member.write_bytes(b'{}')
        destination = self.root / 'cancelled.exe'
        count = 0
        def cancel():
            nonlocal count
            count += 1
            if count >= 2:
                raise PatchError('aborted')
        with self.assertRaisesRegex(PatchError, 'aborted'):
            write_executable(runtime, {'patch.json': member}, destination, checkpoint=cancel)
        self.assertFalse(destination.exists())
        with self.assertRaisesRegex(PatchError, 'runtime_changed'):
            write_executable(runtime, {'patch.json': member}, destination,
                             expected_runtime={'size': 1, 'sha256': '0' * 64})
        self.assertFalse(destination.exists())
        destination.write_bytes(b'keep existing file')
        with self.assertRaises(FileExistsError):
            write_executable(runtime, {'patch.json': member}, destination)
        self.assertEqual(destination.read_bytes(), b'keep existing file')
        self.assertEqual(runtime.read_bytes(), synthetic_runtime())

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing guarantees')
    def test_member_lease_prevents_concurrent_executable_mutation_or_replacement(self):
        members, _, _ = manifest_members()
        package = self.executable(envelope(members))
        replacement = self.executable(envelope(members), 'replacement.exe')
        with open_member(package, 'patch.json') as stream:
            for action in (lambda: package.open('ab'), lambda: os.replace(replacement, package)):
                with self.subTest(action=action), self.assertRaises(OSError):
                    action()
            self.assertEqual(stream.read(), members['patch.json'])


if __name__ == '__main__':
    unittest.main()
