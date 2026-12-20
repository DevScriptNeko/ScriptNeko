"""Generated Sakura native layouts and independent bounded PFS readers."""
from hashlib import sha1, sha256
from io import BytesIO
import struct

from PIL import Image
from plugins.artemis import package
from test_artemis_archive import pfs_fixture
from test_artemis_scenario import ast_fixture, ui_fixture

STUB = b'astver = 2.0\r\nastname = "ast"\r\nast = {\r\nlabel = {\r\n},\r\n}\r\n'


def wire_entries(raw):
    size = struct.unpack_from('<I', raw, 3)[0]
    key = sha1(raw[7:7 + size]).digest() if raw[:3] == b'pf8' else bytes(20)
    at, result = 11, {}
    for _ in range(struct.unpack_from('<I', raw, 7)[0]):
        count = struct.unpack_from('<I', raw, at)[0]; at += 4
        name = raw[at:at + count].decode('utf-8').replace('\\', '/'); at += count
        unknown, offset, length = struct.unpack_from('<III', raw, at); at += 12
        payload = raw[offset:offset + length]
        value = bytes(v ^ key[i % 20] for i, v in enumerate(payload))
        result[name] = (value, unknown, offset, length)
    return result


def fixture_pfs(entries, magic=b'pf8'):
    raw = pfs_fixture(entries)[0]
    if magic == b'pf8':
        return raw
    changed = bytearray(raw)
    changed[:3] = magic
    for value, _, offset, size in wire_entries(raw).values():
        changed[offset:offset + size] = value
    return bytes(changed)


def gray_png(mode='L'):
    out = BytesIO()
    Image.new(mode, (4, 3), 70 if mode == 'L' else (70, 100)).save(out, format='PNG')
    return out.getvalue()


def native_fixture():
    shadowed = ['pc/cn/conf/btn.png', 'pc/tw/conf/btn.png', 'script/00_op_04_2.ast', 'script/02_abend_rn02_1.ast']
    base = {shadowed[0]: gray_png(), shadowed[1]: gray_png('LA'),
            shadowed[2]: ast_fixture(), shadowed[3]: STUB,
            'script/base.ast': ast_fixture(), 'script/empty.ast': STUB,
            'system/table/list_windows_en.tbl': ui_fixture(),
            'system/table/list_switch_en.tbl': ui_fixture(),
            'system/opaque.lua': b'NEVER execute this technical Lua payload'}
    patch = {shadowed[0]: gray_png(), shadowed[1]: gray_png('LA'),
             shadowed[2]: ast_fixture().replace(b'Chapter', b'Patched chapter'),
             shadowed[3]: STUB}
    payloads = (base, {'voice/keep.ogg': b'OggS stable'}, {'image/another.png': gray_png()}, patch)
    inputs = {name: fixture_pfs(values, b'pf6' if slot == 3 else b'pf8')
              for slot, (name, values) in enumerate(zip(package.NAMES, payloads))}
    effective = {name: value for values in payloads for name, value in values.items()}
    files = [{'name': n, 'sha256': sha256(inputs[n]).hexdigest(), 'members': len(values),
              'inventory_sha256': package.inventory_digest(values), 'magic': 'pf6' if i == 3 else 'pf8'}
             for i, (n, values) in enumerate(zip(package.NAMES, payloads))]
    edition = {'schema_version': 1, **package.CONFIG, 'files': files,
               'text_members': sorted(n for n in effective if n.endswith(('.ast', '_en.tbl'))),
               'image_members': sorted(n for n in effective if n.endswith('.png')), 'shadowed_members': shadowed}
    return inputs, edition, effective


class FixtureSakuraPackage(package.SakuraPackageCodec):
    def _load_edition(self):
        return native_fixture()[1]
