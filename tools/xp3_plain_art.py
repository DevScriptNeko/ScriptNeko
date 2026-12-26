# SPDX-License-Identifier: GPL-3.0-only
"""Edit reviewed ordinary images in a single otherwise unsupported XP3.

Run from the source checkout with src and the root on PYTHONPATH. A separate
folder is required for edited PNGs. Use only member IDs listed by export.
No game scripts, runtime, archives from other editions or external filters.
"""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri import locale_xp3, tlg5
from scriptneko.game_assets.raster import RasterImageCodec
from scriptneko.game_assets.registry import GameAssetRegistry
from scriptneko.game_library.paths import file_identity, open_readonly, validated_local_root
from scriptneko.sdk import GameAssetError, decode_png_rgba

_AR = XP3ArchiveCodec.codec_id
_PNG = 'vn_kirikiri:png'
_MAX = 32 * 1024**2


def _registry():
    assets = GameAssetRegistry()
    assets.register_archive_codec(XP3ArchiveCodec())
    assets.register_image_codec(tlg5.Tlg5Rgba())
    assets.register_image_codec(RasterImageCodec(_PNG))
    return assets


def _check(condition):
    if not condition:
        raise ValueError('Unrecognized archive, invalid edit, or verification failed')


def _digest(stream):
    stream.seek(0)
    h = sha256()
    while block := stream.read(1024 * 1024):
        h.update(block)
    return h.hexdigest()


def _member_name(member):
    # Archive-supplied filenames are never used as filesystem paths.
    return member.key + '.png'


def _picture(assets, slot, member, raw):
    if member.name.lower().endswith('.png'):
        kind, cfg = _PNG, {'format': 'png'}
    else:
        _check(member.name.lower().endswith('.tlg'))
        variant = tlg5.OPAQUE_VARIANT if slot.locale == 'evimage' else tlg5.VARIANT
        kind, cfg = tlg5.ID, {'variant': variant}
    image = assets.decode(kind, raw, cfg)
    frame, = image.frames
    return image, frame, cfg


def _images(assets, slot, index, stream, consume):
    cfg = {'variant': slot.variant}
    _check(index.members and len(index.members) == len(locale_xp3._ART_NAMES[slot.locale]))
    assets.read_members(_AR, stream, index, [m.key for m in index.members], consume, cfg)


def _edits(path, names):
    root = validated_local_root(path)
    pngs = {}
    total = 0
    for p in root.iterdir():
        _check(p.name in names and p.name not in pngs)
        with open_readonly(root, p.name) as f:
            size = file_identity(f)['size']
            total += size
            _check(0 < size <= _MAX and total <= 128 * 1024**2)
            payload = f.read(size)
            _check(len(payload) == size and not f.read(1))
            pngs[p.name] = payload
    return pngs


def _result_path(destination, source, edits):
    path = Path(destination).absolute()
    _check('..' not in path.parts and path.name and path.name.rstrip(' .') == path.name)
    parent = validated_local_root(path.parent)
    _check((parent / path.name) == path and not path.exists() and not path.is_symlink())
    _check(not path.is_relative_to(source.parent))
    if edits is not None:
        _check(not path.is_relative_to(Path(edits).absolute()))
    return path


def run(source, destination, edits=None):
    """Export all identified views or rebuild a fresh XP3 in a new directory."""
    source = Path(source).absolute()
    root = validated_local_root(source.parent)
    output = _result_path(destination, source, edits)
    assets = _registry()
    with open_readonly(root, source.name) as reader:
        before = dict(file_identity(reader))
        options = [s for s in locale_xp3._ART if Path(s.path).name == source.name and s.size == before['size']]
        _check(len(options) == 1)
        slot, = options
        _check(_digest(reader) == slot.digest)
        config = {'variant': slot.variant}
        idx = assets.inspect(_AR, reader, config)
        names = {_member_name(m) for m in idx.members}
        changes = _edits(edits, names) if edits is not None else {}
        replacements, views, expected = {}, {}, {}

        def receive(m, raw):
            image, frame, cfg = _picture(assets, slot, m, raw)
            _check(assets.encode(image, {}, cfg) == raw)
            name = _member_name(m)
            views[name] = frame.png
            target = changes.get(name, frame.png)
            w, h, rgba = decode_png_rgba(target)
            _check((w, h) == (frame.width, frame.height))
            expected[name] = (w, h, sha256(rgba).digest())
            if name in changes and decode_png_rgba(frame.png)[2] != rgba:
                data = assets.encode(image, {frame.frame_id: target}, cfg)
                _check(data != raw)
                replacements[m.key] = BytesIO(data)

        _images(assets, slot, idx, reader, receive)
        _check(len(names) == len(expected) == len(idx.members) and dict(file_identity(reader)) == before)
        if edits is None:
            output.mkdir()
            for name, png in views.items():
                with (output / name).open('xb') as f:
                    f.write(png)
            return {'views': len(views), 'source_sha256': slot.digest}
        original = idx.state.records
        # The largest explicitly supported file is below 300 MiB.
        delivery = BytesIO()
        assets.rebuild(_AR, reader, idx, replacements, delivery, config)
        _check(dict(file_identity(reader)) == before and _digest(reader) == slot.digest)
    actual = _digest(delivery)
    _check((actual == slot.digest) == (not replacements))
    fresh = _registry()
    rebuilt = fresh.inspect(_AR, delivery, config)
    _check([(m.key, m.name) for m in rebuilt.members] == [(m.key, m.name) for m in idx.members])
    retained = 0
    for n, (old, new) in enumerate(zip(original, rebuilt.state.records, strict=True)):
        _check(old.flags == new.flags and old.name == new.name)
        if f'member-{n:06d}' not in replacements:
            _check(old.raw == new.raw)
            retained += 1

    def verify(m, raw):
        _, frame, _ = _picture(fresh, slot, m, raw)
        w, h, rgba = decode_png_rgba(frame.png)
        _check(expected.pop(_member_name(m)) == (w, h, sha256(rgba).digest()))

    _images(fresh, slot, rebuilt, delivery, verify)
    _check(not expected)
    output.mkdir()
    target = output / source.name
    with target.open('xb') as f:
        f.write(delivery.getbuffer())
    with open_readonly(validated_local_root(output), source.name) as f:
        _check(_digest(f) == actual)
    return {'views': len(views), 'changed': len(replacements), 'retained': retained,
            'source_sha256': slot.digest, 'output_sha256': actual, 'verified': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--edits', type=Path, help='Rebuild from a local folder of PNG replacements')
    args = parser.parse_args()
    try:
        report = run(args.source, args.destination, args.edits)
    except (ValueError, OSError, GameAssetError) as error:
        parser.error(str(error))
    print(report)


if __name__ == '__main__':
    main()
