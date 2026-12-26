# SPDX-License-Identifier: GPL-3.0-only
"""Review the two distinct same-path Marco PNGs without deciding game load order.

Pass absolute local game and work directories. First export for review, then
provide both PNGs in a separate edit directory. A rebuild requires an explicit
selection of both copies. Changes must preserve the difference between versions.
To keep earlier edits, supply both XP3s from a separate ScriptNeko export
with --exported and its source track with --language. Apply this review last.
This does not install a patch, modify signatures or verify game acceptance.
"""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import secrets
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import locale_xp3
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri.kunado_revision import _Slice
from scriptneko.game_assets.raster import RasterImageCodec
from scriptneko.game_library.paths import file_identity, open_readonly, validated_local_root
from scriptneko.sdk import GameAssetError, Invocation, decode_png_rgba
from scriptneko.sdk._scope import invocation_scope


PAIR = {
    'evimage': ('member-000394', 'bc427f93334c84bd1fcaa36dff9c26c2973de1c3598ac8d1b58ed5a2b24e90a5'),
    'patch': ('member-000002', 'e66919658456e166ee1317d8f3b46bd84bd360b1834af3408fc18f448ea6abac'),
}
CFG = {'format': 'png'}
LANGUAGES = ('ja', 'en', 'fr', 'zh-CN', 'zh-TW')


def require(ok):
    if not ok:
        raise ValueError('Expected two distinct, correctly labelled Marco images and a separate local destination')


def _digest(f):
    f.seek(0)
    h = sha256()
    while block := f.read(1024 * 1024):
        h.update(block)
    f.seek(0)
    return h.hexdigest()


def _member(codec, stream, index, cfg, key):
    body = BytesIO()
    codec.read_member(stream, index, key, body, cfg)
    return body.getvalue()


def _pair(originals, edits):
    """Apply identical edits to shared pixels. Keep every differing pixel of the patch."""
    base, patch = (originals[name] for name in PAIR)
    a, b = (edits[name] for name in PAIR)
    require(len(base) == len(patch) == len(a) == len(b) and len(a) % 4 == 0)
    diff = 0
    for i in range(0, len(base), 4):
        if base[i:i+4] != patch[i:i+4]:
            diff += 1
            require(base[i:i+4] == a[i:i+4] and patch[i:i+4] == b[i:i+4])
        else:
            require(a[i:i+4] == b[i:i+4])
    require(diff > 0)
    return diff


def _png(raw):
    width, height, rgba = decode_png_rgba(raw)
    require((width, height) == (1920, 1080))
    return rgba


def _load(folder, name):
    with open_readonly(folder, name + '.png') as f:
        identity = file_identity(f)
        require(0 < identity['size'] <= 16 * 1024**2)
        raw = f.read(identity['size'] + 1)
        require(len(raw) == identity['size'] and file_identity(f) == identity)
        return raw


def _outside(folder, source):
    require(not any(p.samefile(source) for p in (folder, *folder.parents)))


def _previous(stream, slot, idx, key, language):
    """Admit only a complete export linked to the pinned original, before pair edits."""
    require(language in LANGUAGES)
    name = 'patch-local-' + language if slot.locale == 'patch' else 'evimage-local'
    local = locale_xp3.VARIANTS['plain-marco-' + name + '-v1']
    require(slot.digest == local.digest and slot.path == local.path)
    config = {'variant': local.variant}
    codec = XP3ArchiveCodec()
    current = codec.inspect(stream, config)
    pending = {}
    hashes = {}
    for old, new in zip(idx.members, current.members, strict=True):
        require((old.key, old.name) == (new.key, new.name))
        if old.state.raw == new.state.raw:
            continue
        require(new.key != key and len(new.state.segments) == 1)
        segment, = new.state.segments
        require(segment.method == 0 and segment.offset >= slot.size and new.state.stored == new.size)
        view = _Slice(stream, segment.offset, new.size, None)
        hashes[new.key] = _digest(view)
        pending[new.key] = view
    return pending, hashes


def _build(src, idx, slot, key, body, output, pixels, prior=None):
    cfg = {'variant': slot.variant}
    edits, hashes = prior if prior is not None else ({}, {})
    require(set(edits) == set(hashes) and key not in edits)
    if body is not None:
        edits = {**edits, key: BytesIO(body)}
        hashes = {**hashes, key: sha256(body).hexdigest()}
    with (output / slot.path).open('xb') as f:
        XP3ArchiveCodec().rebuild(src, idx, edits, f, cfg)
    with open_readonly(output, slot.path) as fp:
        h = _digest(fp)
        require((h == slot.digest) == (not edits))
        codec = XP3ArchiveCodec()
        new = codec.inspect(fp, cfg)
        require([(m.key, m.name) for m in idx.members] == [(m.key, m.name) for m in new.members])
        kept = sum(r.raw == s.raw for r, s in zip(idx.state.records, new.state.records, strict=True))
        require(kept == slot.count - len(edits))
        for member in new.members:
            if member.key in hashes:
                digest = sha256()
                for block in codec._decoded_blocks(fp, member.state):
                    digest.update(block)
                require(digest.hexdigest() == hashes[member.key])
            else:
                require(idx.member(member.key).state.raw == member.state.raw)
        raw = _member(codec, fp, new, cfg, key)
        require(_png(raw) == pixels and (body is None or raw == body))
    return dict(sha256=h, retained=kept, changed=body is not None, pixels_verified=len(pixels) // 4,
                previous_edits=len(edits) - int(body is not None))


def run(game, destination, edits=None, *, exported=None, language=None):
    game, destination = map(validated_local_root, (game, destination))
    _outside(destination, game)
    require((exported is None) == (language is None))
    if exported is not None:
        require(edits is not None and language in LANGUAGES)
        exported = validated_local_root(exported)
        _outside(exported, game)
        _outside(destination, exported)
    if edits is not None:
        edits = validated_local_root(edits)
        _outside(edits, game)
        _outside(destination, edits)
        require({f.name for f in edits.iterdir()} == {n + '.png' for n in PAIR})
    codec = XP3ArchiveCodec()
    png = RasterImageCodec('vn_kirikiri:png')
    result, sources, originals, targets, views, replacements = {}, {}, {}, {}, {}, {}
    names, previous = set(), {}
    with ExitStack() as stack:
        for name, (key, digest) in PAIR.items():
            slot, = (s for s in locale_xp3.SLOTS if s.title == 'marco' and s.locale == name)
            cfg = {'variant': slot.variant}
            fp = stack.enter_context(open_readonly(game, slot.path, prevent_changes=True, writable_parents=True))
            before = file_identity(fp)
            require(before['size'] == slot.size and _digest(fp) == slot.digest)
            index = codec.inspect(fp, cfg)
            sources[name] = fp, before, index, slot
            if exported is not None:
                saved = stack.enter_context(open_readonly(exported, slot.path, prevent_changes=True,
                                                         writable_parents=True))
                identity = file_identity(saved)
                prior = _previous(saved, slot, index, key, language)
                previous[name] = saved, identity, _digest(saved), prior
            member, = (m for m in index.members if m.key == key)
            names.add(member.name)
            raw = _member(codec, fp, index, cfg, key)
            require(sha256(raw).hexdigest() == digest)
            doc = png.decode(raw, CFG)
            frame, = doc.frames
            require(png.encode(doc, {}, CFG) == raw)
            views[name] = frame.png
            originals[name] = _png(frame.png)
            require(originals[name] == _png(raw))
            requested = frame.png if edits is None else _load(edits, name)
            targets[name] = _png(requested)
            replacements[name] = None
            if originals[name] != targets[name]:
                data = png.encode(doc, {frame.frame_id: requested}, CFG)
                require(_png(data) == targets[name])
                replacements[name] = data
        require(len(names) == 1 and _pair(originals, targets) == 4966)
        output = destination / ('Marco-review-' + secrets.token_hex(12))
        output.mkdir(mode=0o700)
        for name, (fp, before, idx, slot) in sources.items():
            if edits is None:
                with (output / (name + '.png')).open('xb') as f:
                    require(f.write(views[name]) == len(views[name]))
                require(_load(output, name) == views[name])
                result[name] = dict(source=slot.digest, png=sha256(views[name]).hexdigest())
            else:
                prior = previous[name][3] if previous else None
                result[name] = _build(fp, idx, slot, PAIR[name][0], replacements[name], output, targets[name], prior)
                if previous:
                    saved, identity, digest, _ = previous[name]
                    require(_digest(saved) == digest and file_identity(saved) == identity)
                    require(replacements[name] is not None or digest == result[name]['sha256'])
            require(file_identity(fp) == before and _digest(fp) == slot.digest)
    return output, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--edits', type=Path, help='Folder containing both evimage.png and patch.png')
    parser.add_argument('--exported', type=Path, help='Separate export folder with both evimage.xp3 and patch.xp3')
    parser.add_argument('--language', choices=LANGUAGES, help='Source language of the previous export')
    args = parser.parse_args()
    try:
        with invocation_scope(Invocation(surface='game_asset', readonly=True)):
            output, report = run(args.game, args.destination, args.edits, exported=args.exported, language=args.language)
    except (OSError, ValueError, GameAssetError):
        parser.error('Failed to validate the pair. Discard any partial output. Keep the two original variants.')
    print('Local review only. Load order and signature acceptance unknown.')
    print(output, report)


if __name__ == '__main__':
    main()
