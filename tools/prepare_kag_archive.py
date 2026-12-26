# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a reviewed KAG archive for the experimental local folder scanner.

Usage: python tools/prepare_kag_archive.py FILE NEW_FOLDER [--part data|patch | --pair [PATCH_FILE]]
Only reviewed XP3 files are written. No application or game code is executed.
NSIS input requires a local, trusted 7-Zip installation on Windows.
"""
import argparse
import ctypes
from dataclasses import dataclass
import errno
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from zipfile import ZipFile


@dataclass(frozen=True)
class Part:
    package: str
    kind: str
    member: str
    offset: int
    path: str
    size: int
    digest: str
    pair: str = ''


_COLLAGE = 'fd11c75361720337210cfd3360b73deb80186cb660919ddc08c7c80c21ab536c'
_PARTS = (
    Part('96b417bf1a2914ada02052bba3fd89468cf23e623e254997da0416193bc8e732',
         'nsis', 'NatsuSemi.exe', 3238912, 'data.xp3', 6417962,
         '48f3300a9ed1605c76b80ba7cc39305e4403fa67b6ca634aaa9b88f59aafc47c', 'cicadas'),
    Part('9220a53f55d6a657f041267efa80b816dc045b827c4d0de9107b25c2330e83ce',
         'nsis', 'patch.xp3', 0, 'patch.xp3', 798563,
         '3ad93b57e7a9c989a74a1f0acf2f53a50d7558cecdb09e3cbf80527d45e03cb1', 'soremata'),
    Part('0bba0a14192bc8196cfc1f54fe44bb5dcd930fc78118138082220b164c48e6d8',
         'zip', 'ioCE/data.xp3', 0, 'data.xp3', 7021604,
         '7311ba21c77f39b01b706ccedd58422af3f7da64c30b0440eb1b2c41a98ff271', 'io'),
    Part('338dcfc86314fee4c03aa7a69bf0b748a4c51713fb4461e26100d3c5207499de',
         'zip', 'patch.xp3', 0, 'patch.xp3', 215091,
         '42fdb6558db5342e2fc18ba3b4c14561bd13dbe497f4180a3523b4d2907d362f', 'io'),
    Part(_COLLAGE, 'nsis', 'patch.xp3', 0, 'patch.xp3', 697088,
         '07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0', 'collage'),
    Part(_COLLAGE, 'nsis', 'Collage.exe', 2476032, 'data.xp3', 6078862,
         '3b3a73ebeddc0aae8d3a90fb3f303af9a00aeede48aa79d2c0e0d21a42ec621e', 'collage'),
    Part('eb91bb5b937bb87417e65908dda663da776eaeb1cbcafbfff3ef16c91ada37bb',
         'nsis', 'patch.xp3', 0, 'patch.xp3', 274244,
         'fd7fe43ffa800bc345efa06a8a21b7411cea3226c41e215263d202ae87b6520f', 'haze'),
    Part('96b417bf1a2914ada02052bba3fd89468cf23e623e254997da0416193bc8e732',
         'nsis', 'patch.xp3', 0, 'patch.xp3', 173852,
         '92bf1bfb8e76cfbab9ee806e278f363179fede980ea6bb51ca3eb98a807548e0', 'cicadas'),
    Part('38d34ef6824a500cfa5812e642f80ea5bec9a828ba76f7a52dddccaade47bad0',
         'embedded', '', 2994688, 'data.xp3', 2094747,
         'fd713248830930ca027ce4bfe218c5f51c61c48708f45eee0342d937337d7bf3', 'haze'),
    Part('9220a53f55d6a657f041267efa80b816dc045b827c4d0de9107b25c2330e83ce',
         'nsis', 'Until We Meet Again.exe', 3227648, 'data.xp3', 17674135,
         'ee046d949b633f52e164ffc01cd1bd287763e42a7ae872ee963753ab3d5ebd78', 'soremata'),
    Part('5bb2c23bef6b8a16051189db21d63a389815bb373e1648d7bca343c74eb3ce94',
         'nsis', 'true.exe', 3244032, 'data.xp3', 71852381,
         '3bde8963f3cc39862ceccb6e9da0470a7636aa1e940523ec512bd616ea7b5707'),
)
_MAX = 80 * 1024**2
_SIG = b'XP3\r\n \n\x1a\x8bg\x01'


def _check_path(path):
    if '..' in path.parts or path.anchor.startswith(('\\\\', '//')):
        raise ValueError('Choose an ordinary local path')
    for parent in (path, *path.parents):
        st = parent.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Linked paths are not supported')


def _nsis(package, part):
    if os.name != 'nt':
        raise ValueError('NSIS preparation requires a local Windows 7-Zip installation')
    exe = Path('C:/Program Files/7-Zip/7z.exe')
    for path in (exe, exe.with_suffix('.dll')):
        _check_path(path)
        if not path.is_file():
            raise ValueError('Install 7-Zip from its official source')
    # Feed the exact bytes that passed validation, never reopen the original.
    with tempfile.TemporaryDirectory(prefix='sn-kag-') as work:
        src = Path(work) / 'input.bin'
        src.write_bytes(package)
        result = subprocess.run(
            [str(exe), 'x', '-tnsis', '-so', '-spd', '-bd', '-bb0', '--', str(src), part.member],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=90, cwd=exe.parent,
        )
        return result.stdout


def _read(source, choice):
    source = Path(source).absolute()
    _check_path(source)
    if not source.is_file() or source.stat().st_size > _MAX:
        raise ValueError('Expected a reviewed local package')
    with source.open('rb') as stream:
        package = stream.read(_MAX + 1)
    digest = sha256(package).hexdigest()
    options = [p for p in _PARTS if p.package == digest and (choice is None or p.path == choice + '.xp3')]
    if len(options) > 1:
        raise ValueError('Choose --part data or --part patch and use separate folders')
    if not options:
        raise ValueError('Unrecognized package or part')
    part, = options
    if part.kind == 'zip':
        with ZipFile(BytesIO(package)) as z:
            info, = [i for i in z.infolist() if i.filename == part.member]
            if info.flag_bits & 1 or info.file_size != part.size:
                raise ValueError('Unexpected ZIP metadata')
            data = z.read(info)
    elif part.kind == 'nsis':
        data = _nsis(package, part)
    else:
        data = package
    raw = data[part.offset:]
    if len(raw) != part.size or not raw.startswith(_SIG) or sha256(raw).hexdigest() != part.digest:
        raise ValueError('XP3 size or signature mismatch')
    return part, raw


def _publish_stage(stage, destination):
    """Keep this standalone tool on the same no-replace contract as package_game_plugins."""
    _check_path(stage)
    if os.name == 'nt':
        os.rename(stage, destination)  # Windows refuses any existing destination.
        return
    # POSIX rename can remove a competing empty directory. Require Linux
    # renameat2 with RENAME_NOREPLACE, including after a successful precheck.
    rename = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
    if rename is None:
        raise OSError(errno.ENOTSUP, 'Atomic directory publication without replacement is unavailable')
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1) != 0:  # AT_FDCWD, RENAME_NOREPLACE
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def _write(destination, prepared):
    destination = Path(destination).absolute()
    _check_path(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    paths = []
    with tempfile.TemporaryDirectory(prefix='.sn-kag-', dir=destination.parent) as work:
        stage = Path(work) / 'ready'
        stage.mkdir(mode=0o700)
        _check_path(stage)
        for part, raw in prepared:
            path = stage / part.path
            with path.open('xb') as f:
                f.write(raw)
            if path.read_bytes() != raw:
                raise OSError('XP3 readback failed')
            paths.append(destination / part.path)
        _publish_stage(stage, destination)
    return tuple(paths)


def prepare(source, destination, choice=None):
    return _write(destination, [_read(source, choice)])[0]


def prepare_pair(source, destination, patch=None):
    """Validate both complete inputs before creating a new output directory."""
    data = _read(source, 'data')
    local = _read(source if patch is None else patch, 'patch')
    if not data[0].pair or data[0].pair != local[0].pair:
        raise ValueError('The selected archives are not a reviewed pair')
    return _write(destination, (data, local))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--part', choices=['data', 'patch'])
    mode.add_argument('--pair', nargs='?', const=True, metavar='PATCH_FILE',
                      help='Prepare the English project with base artwork, optionally using a separate patch package')
    args = parser.parse_args()
    try:
        if args.pair:
            path, _ = prepare_pair(args.source, args.destination, None if args.pair is True else args.pair)
        else:
            path = prepare(args.source, args.destination, args.part)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print('Select this folder in the experimental importer:', path.parent)


if __name__ == '__main__':
    main()
