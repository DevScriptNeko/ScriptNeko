# SPDX-License-Identifier: GPL-3.0-only
"""BGI ARC20 installations with native DSC1 scenario and CBG1 image members."""
import re

from .model import Binding, Container

ENGINE = 'BGI (ARC20)'
PLUGIN_IDS = ('vn_bgi',)
TRIAL_ENCODING = 'cp932'
_SYSTEM = frozenset({'sysprg.arc', 'system.arc'})
_DATA = re.compile(r'(?:archive/)?data0([12])[0-9]{3}\.arc')


def matches(paths):
    # Numbered data can be adjacent to the system archives or in Archive/.
    return _SYSTEM.issubset(paths) and any(
        p.rsplit('/', 1)[-1].startswith('data01') and interested(p) for p in paths)


def mixed_layout(paths):
    return len({p.rpartition('/')[0] for p in paths if interested(p)}) > 1


def interested(path):
    return _DATA.fullmatch(path.casefold()) is not None


def layout_marker(key):
    return key in _SYSTEM or interested(key)


def candidates(path, header, paths):
    match = _DATA.fullmatch(path.casefold())
    if (not match or not header.startswith(b'BURIKO ARC20') or len(header) < 144
            or not 1 <= int.from_bytes(header[12:16], 'little') <= 100000):
        return ()
    transport = 'dsc1' if match[1] == '1' else 'cbg1'
    return (Container(f'vn_bgi:arc20-{transport}', {
        'variant': f'arc20-{transport}-native-v1', 'name_encoding': 'cp932'}),)


def member_candidate(path, member):
    # These two families of numbered archives use bare resource names.
    return interested(path) and bool(member) and '.' not in member and '/' not in member


def dialogue(path, member):
    return path.rsplit('/', 1)[-1].casefold().startswith('data01') and member_candidate(path, member)


def binding(path, member, data, names):
    if not member_candidate(path, member):
        return None
    if dialogue(path, member):
        if data.startswith(b'DSC FORMAT 1.00\0'):
            return Binding('dialogue', 'vn_bgi:scenario1', {
                'variant': 'bgi1-literal0140-cp932-opaque-suffix-v1', 'envelope': 'dsc1'})
    elif data.startswith(b'CompressedBG___\0') and data[46:48] == b'\x01\0':
        return Binding('image', 'vn_bgi:cbg1', {'variant': 'cbg1-gray8-bgr24-bgra32-v1'})
    return None
