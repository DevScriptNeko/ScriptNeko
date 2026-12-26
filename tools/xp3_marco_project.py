# SPDX-License-Identifier: GPL-3.0-only
"""Review missing slots after exporting Marco's French track from a local project.

Run on the unmodified installation and an ordinary extracted export. Only
patch.xp3 is considered. Neither input is a destination. No game is launched.
"""
import argparse
import sys
import unicodedata
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

import xp3_marco_fr as stock
from plugins.vn_kirikiri import marco, marco_fr, seven_days_jpeg
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_assets.raster import RasterImageCodec
from scriptneko.game_library import paths
from scriptneko.languages import locale
from scriptneko.sdk import FormatError, GameAssetError, Invocation
from scriptneko.sdk._scope import invocation_scope

_LIMIT = 96 * 1024**2
_FR = marco.config('fr')
_AMBIGUOUS = 'member-000002'


def _check(ok):
    if not ok:
        raise ValueError('Expected a separate standard Marco French-track export from the same original')


def _digest(obj):
    return sha256(obj).hexdigest()


def _project(folder):
    names = [name.casefold() for name, _ in paths.directory_entries(folder)]
    _check(names.count('patch.xp3') == 1 and not any(n.endswith('.sig') for n in names))
    with paths.open_readonly(folder, 'patch.xp3', prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _check(stock._SLOT.size <= ident['size'] <= _LIMIT)
        data = f.read(ident['size'] + 1)
        _check(ident == paths.file_identity(f) and ident['size'] == len(data))
    return data, ident


def _read(data):
    codec = XP3ArchiveCodec()
    stream = BytesIO(data)
    index = codec.inspect(stream, stock._CFG)
    _check(sum(m.size for m in index.members) <= _LIMIT)
    items = {}

    @contextmanager
    def output(key):
        with BytesIO() as buf:
            yield buf
            items[key] = buf.getvalue()

    codec.read_members(stream, index, tuple(m.key for m in index.members), output, stock._CFG)
    _check(len(items) == len(index.members))
    return index, items


def _build(data, index, edits):
    buffers = {key: BytesIO(raw) for key, raw in edits.items()}
    out = BytesIO()
    XP3ArchiveCodec().rebuild(BytesIO(data), index, buffers, out, stock._CFG)
    _check(out.tell() <= _LIMIT and len(out.getbuffer()) <= _LIMIT)
    return out.getvalue()


def _ordinary(before, after):
    """Prove that the only text changes are ordinary existing FR edits."""
    old, new = marco.parse(before, _FR), marco.parse(after, _FR)
    changes = {}
    for u, v in zip(old.units, new.units, strict=True):
        _check((u.key, u.order, u.speaker) == (v.key, v.order, v.speaker))
        if u.source != v.source:
            changes[u.key] = v.source
    _check(changes and marco.render(old, changes, _FR) == after)
    return changes


def _jpeg(before, after):
    # This pinned thumbnail uses one baseline scan. Reproduce the writer's
    # header with a neutral image, including marker order and quantization.
    geometry, _ = seven_days_jpeg.layout(before, marco=True)
    _check((geometry.width, geometry.height, geometry.progressive) == (288, 162, False))
    blank = b'\x00\x00\x00\xff' * (geometry.width * geometry.height)
    reference = seven_days_jpeg.build(before, blank, marco=True)
    start = reference.rfind(b'\xff\xda')
    _check(start >= 0)
    header_end = start + 2 + int.from_bytes(reference[start + 2:start + 4], 'big')
    _check(after.startswith(reference[:header_end]) and after.endswith(b'\xff\xd9'))
    entropy = after[header_end:-2]
    _check(entropy and b'\xff' not in entropy.replace(b'\xff\x00', b''))
    _check(seven_days_jpeg.layout(before, marco=True) == seven_days_jpeg.layout(after, marco=True))


def _image(name, before, after):
    # The archive codec already checks all native deltas. For PNG additionally
    # reproduce from pixels, and for lossy JPEG retain the exact metadata.
    if name.endswith('.png'):
        codec = RasterImageCodec('vn_kirikiri:png')
        cfg = {'format': 'png'}
        a, b = codec.decode(before, cfg), codec.decode(after, cfg)
        _check(codec.encode(a, {f.frame_id: f.png for f in b.frames}, cfg) == after)
    elif name.endswith('.jpg'):
        _jpeg(before, after)
    else:
        _check(name.endswith('.pimg'))  # uses pimg_layers.verify_edit on archive replay


def _inputs(data, exported, source):
    index, original = _read(data)
    _check(_build(data, index, {}) == data)
    actual, items = _read(exported)
    _check([(m.key, m.name) for m in index.members] == [(m.key, m.name) for m in actual.members])
    current, changes, reviews = {}, {}, {}
    found = set()
    for m in index.members:
        key = m.key
        a, b = original[key], items[key]
        if a != b:
            _check(key != _AMBIGUOUS)
            if m.name.endswith('.scn'):
                changes[key] = _ordinary(a, b)
            else:
                _image(m.name, a, b)
            current[key] = b
        if m.name.endswith('.scn') and _digest(a) in marco_fr._STOCK:
            _check(_digest(a) not in found)
            found.add(_digest(a))
            reviews[key] = marco_fr.review(a, source)
    _check(found == set(marco_fr._STOCK))
    # Reject extra members, changes to bytes outside projected members and
    # noncanonical edits, including a previous manual supplementation.
    _check(_build(data, index, current) == exported)
    return index, items, current, changes, reviews


def _collect(doc, target, ask, show):
    approved = {}
    for unit, (name, count) in zip(doc.units, doc.state.witnesses, strict=True):
        show(f'[{doc.state.source}] {unit.speaker!r}  {unit.source!r}')
        show(f'[FR slot] {name!r}  ({count} matching rows)')
        while True:
            text = ask(f'[{target}] Translation (Enter leaves the slot absent): ')
            if text == '':
                break
            if (not marco._safe(text) or any(unicodedata.category(c) in ('Cf', 'Cs') for c in text)):
                show('Use plain text without markup or hidden controls.')
                continue
            show(f'[{target}] {name!r}  {text!r}')
            decision = ask('Type YES to approve, EDIT to retry, or Enter to skip: ')
            if decision == 'YES':
                approved[unit.key] = text
            if decision != 'EDIT':
                break
    return approved


def _rows(data):
    return {u.key: (u.source, u.speaker) for u in marco.parse(data, _FR).units}


def _combine(doc, approvals, existing, project):
    expected = _rows(project)
    for unit, (i, j), (speaker, _) in zip(doc.units, doc.state.positions, doc.state.witnesses, strict=True):
        key = f'fr-scene-{i}-texts-{j}'
        _check(key not in expected)
        if unit.key in approvals:
            expected[key] = approvals[unit.key], speaker
    result = marco_fr.combine(doc, approvals, existing)
    _check(_rows(result) == expected)
    return result


def _verify(payload, before, expected, edits):
    index, members = _read(payload)
    _check(members == expected)
    _check([(m.key, m.name) for m in before.members] == [(m.key, m.name) for m in index.members])
    _check(sum(a.raw != b.raw for a, b in zip(before.state.records, index.state.records, strict=True))
           == len(edits))


def _prompt(message):
    print(message, end='', flush=True)
    value = sys.stdin.readline(16385)
    if not value:
        raise EOFError
    _check(value.endswith('\n'))
    return value.rstrip('\r\n')


def run(game, exported, destination, source, target, *, ask=_prompt, show=print):
    """Return a path (or None if cancelled) and a content-free summary."""
    _check(source in ('ja', 'en') and type(target) is str and len(target) <= 48)
    target = locale(target)
    game = paths.validated_local_root(game)
    exported = stock._separate(game, exported)
    stock._separate(exported, game)
    base = stock._separate(exported, stock._separate(game, destination))
    data, identity, signed = stock._source(game)
    project, project_identity = _project(exported)
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        index, items, edits, changes, reviews = _inputs(data, project, source)
    total = sum(len(doc.units) for doc in reviews.values())
    count = sum(map(len, changes.values()))
    report = {
        'approved': 0, 'missing': total, 'project_text_edits': count, 'project_images': len(edits) - len(changes),
        'project_sha256': _digest(project), 'stock_sha256': _digest(data), 'source': source,
        'declared_target': target, 'signed_original': signed,
    }
    show(f'Existing FR-track export has {count} edited lines and {report["project_images"]} edited images.')
    show(f'You declared the output language as {target}. The archive cannot verify this.')
    show('The output contains only patch.xp3, for local inspection. Keep the complete project export.')
    if signed:
        show('The original has a signature. Do not install the unsigned copy or replace the original.')
    if ask(f'Type PREVIEW to display {total} source lines here: ') != 'PREVIEW':
        return None, report
    for key, doc in reviews.items():
        approvals = _collect(doc, target, ask, show)
        if approvals:
            edits[key] = _combine(doc, approvals, changes.get(key, {}), items[key])
            report['approved'] += len(approvals)
    token = 'SAVE UNSIGNED' if signed else 'SAVE'
    n = report['approved']
    if not n or ask(f'Save {n} of {total} additions under {str(base)!r}? Type {token}: ') != token:
        return None, report
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        payload = _build(data, index, edits)
        _verify(payload, index, items | edits, edits)
        _check(stock._source(game) == (data, identity, signed))
        _check(_project(exported) == (project, project_identity))
        folder = stock._write(stock._separate(exported, stock._separate(game, base)), payload)
        reopened, _ = _project(folder)
        _check(reopened == payload)
        _verify(reopened, index, items | edits, edits)
    report.update(output_sha256=_digest(payload), output_bytes=len(payload), remaining=total - n)
    show(f'Verified {n} additions. SHA-256 {report["output_sha256"]}')
    return folder / 'patch.xp3', report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Original installation folder')
    parser.add_argument('exported', type=Path, help='Folder containing the exported patch.xp3')
    parser.add_argument('destination', type=Path, help='Existing folder separate from both inputs')
    parser.add_argument('--source', choices=['ja', 'en'], required=True, help='Language for reviewing absent slots')
    parser.add_argument('--target', required=True, help='Declared target language of the FR-track project')
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('Review requires an interactive private local terminal.')
    try:
        path, _ = run(**vars(args))
    except (KeyboardInterrupt, EOFError):
        print('Review interrupted.', file=sys.stderr)
        return 1
    except (GameAssetError, FormatError, OSError, ValueError):
        print('Review failed. Check both inputs and paths. Discard any unverified output.', file=sys.stderr)
        return 1
    print(path or 'No file written.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
