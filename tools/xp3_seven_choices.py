# SPDX-License-Identifier: GPL-3.0-only
"""Separate, opt-in Japanese button labels for Seven Days Steam 931560.

Only the display argument in two verified renderers changes. The history
entry, selection flags, callbacks and original text stay in Japanese.
Read only trusted local files. Run this from a ScriptNeko source checkout.
"""
import argparse
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from unicodedata import category

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri import seven_days_display_choice as visual
from plugins.vn_kirikiri import seven_days_japanese_choice_cohort as cohort
from plugins.vn_kirikiri import seven_days_japanese_ruby_choice as special
from plugins.vn_kirikiri import seven_days_native_story as native
from plugins.vn_kirikiri import seven_days_ui_literals as ui
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from plugins.vn_kirikiri.seven_days_choices import CHOICE
from plugins.vn_kirikiri.seven_days_guarded_lines import available_guard_lines
from scriptneko.game_library.paths import open_readonly, pinned_directory, validated_local_root
from scriptneko.sdk import FormatError, Invocation
from scriptneko.sdk._scope import invocation_scope
from scriptneko.vn_auto import kiri_stock as stock

_CFG = {'variant': CHAIN_VARIANT}
_INPUT_SIZE, _SIGNATURE, _INPUT_SHA = stock._SEVEN['data.xp3']
_BUTTONS = 225
_LIMIT = 1024**2
_STORY_LIMIT = 8 * _LIMIT
_CUSTOM = 'gsys/custom.ks'
_CONFIG = {'variant': ui.VARIANT, 'dialect': 'ja-choice'}
_SPECIAL = {
    (special.SCENARIO, special.LINE): 'e4bbd6176d08b4b0d25669ef7dc8293bcc5f65fda411b8ca77174c5d4999aed8',
    (visual.CHOICE_PATH, visual.CHOICE_LINE + 3): '3cd6444b7458cca30336244627f08f7854f2236476ff243b0874844d11d7b9bb',
}
_ATTRIBUTE = re.compile(r' snchoicedisplay="([^"\\\[\]\r\n]{1,128})"(?=\](?:\[endif\])?[ \t]*\r?\n$)')


def require(ok):
    if not ok:
        raise FormatError('choice', 'Unexpected Seven Days choice, renderer, or archive state')


def valid(text):
    if (type(text) is not str or not 1 <= len(text) <= 128 or text.strip() != text
            or any(c in text for c in '"\\[]&%|<>;{}$\x60@') or len(text.encode('utf-16-le', 'replace')) > 256):
        return False
    return visual.valid_caption(text) or all(category(c)[0] == 'P' for c in text)


@dataclass(frozen=True)
class Field:
    line: int
    end: int
    source: str
    caption: str


def _fields(lines, member, path):
    guards = set(available_guard_lines(lines))
    fields = {}
    for g in sorted(guards):
        if g+4 >= len(lines) or lines[g+2].strip() != '[else]' or lines[g+4].strip() != '[endif]':
            continue
        row = g+3
        line = lines[row]
        if '[setsel ' not in line:
            continue
        annotation = _ATTRIBUTE.search(line)
        if annotation:
            require(valid(annotation[1]))
            line = lines[row] = line[:annotation.start()] + line[annotation.end():]
        left, right = CHOICE.fullmatch(lines[g+1].strip()), CHOICE.fullmatch(line.strip())
        special_pin = _SPECIAL.get((path, row+1))
        if special_pin:
            require(sha256(''.join(lines[g:g+5]).encode('utf-16-le')).hexdigest() == special_pin)
        else:
            require(left and right and (left['before'], left['after']) == (right['before'], right['after']))
            require(('[if' in right['before']) == right['after'].endswith('[endif]'))
        proof = cohort.WITNESSES.get(path, {}).get('lines', {}).get(str(row+1))
        if proof:
            require(sha256(line.encode('utf-16-le')).hexdigest() == proof)
        match = visual.STOCK_CAPTION.search(line)
        require(match and valid(match['caption']) and line.count('[setsel ') == 1)
        end = line.rstrip().removesuffix('[endif]').rfind(']')
        require(line[end:].strip() in (']', '][endif]'))
        original = match['caption']
        if annotation:
            require(annotation.start() == end and annotation[1] != original)
        key = f'{member}-ja-{row+1}'
        fields[key] = Field(row, end, original, annotation[1] if annotation else original)
    require(not any(visual.ATTRIBUTE_MARKER.search(line) for line in lines))
    return fields


def parse_story(data, member, path):
    require(type(data) is bytes and len(data) <= _STORY_LIMIT and data.startswith(b'\xff\xfe'))
    text = data[2:].decode('utf-16-le')
    require(text.count('\n')+text.count('\r') <= 100_000 and not any(
        c in text for c in '\v\f\x1c\x1d\x1e\x85\u2028\u2029'))
    lines = text.splitlines(keepends=True)
    fields = _fields(lines, member, path)
    plain = ui.encoding(lines)
    # This masks every ordinary JA span, but no choice or command. The
    # opposite language, every target and the physical layout stay pinned.
    native.parse(plain, 'ja', native.SevenDaysJapaneseRubyContextExactAnchors.format_id, marks=True)
    guards = set(available_guard_lines(lines))
    layout = native._LAYOUTS.get(native._layout(lines, guards))
    require(layout and layout[0] == native.boundary.signature(path))
    return lines, fields


def render_story(raw, member, path, edits):
    lines, fields = parse_story(raw, member, path)
    require(type(edits) is dict and edits.keys() <= fields.keys())
    wanted = {k: edits.get(k, f.caption) for k, f in fields.items()}
    for key, field in fields.items():
        value = wanted[key]
        require(valid(value))
        if value != field.source:
            line = lines[field.line]
            data = f' {visual.ATTRIBUTE}="{value}"'
            lines[field.line] = line[:field.end] + data + line[field.end:]
    result = ui.encoding(lines)
    _, fresh = parse_story(result, member, path)
    require({k: f.caption for k, f in fresh.items()} == wanted)
    return result


def renderer(path, raw, active):
    row, old, new = visual.RENDERERS[path]
    if path != _CUSTOM:
        require(sha256(raw).hexdigest() == (new if active else old))
        return visual.renderer_edit(raw, row, new if active else old, old if active else new, translate=not active)
    # The stock JA scanner also edits a single history prefix below the
    # drawing call. Validate that independent slot without changing it.
    require(raw.startswith(b'\xff\xfe') and len(raw) <= 512 * 1024)
    lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
    require(len(lines) > row)
    if active:
        require(lines[row].count(visual.RENDER_EXPRESSION) == 1)
        lines[row] = lines[row].replace(visual.RENDER_EXPRESSION, 'elm.text', 1)
    plain = ui.encoding(lines)
    ui.parse(plain, _CONFIG)
    lines[row], count = visual.RENDER_ARGUMENT.subn(visual.RENDER_EXPRESSION, lines[row], count=1)
    require(count == 1)
    marked = ui.encoding(lines)
    if sha256(plain).hexdigest() == old:
        require(sha256(marked).hexdigest() == new)
    require(raw == (marked if active else plain))
    return plain if active else marked


def _read(codec, src, index, m, limit=_STORY_LIMIT):
    return visual.read_native(codec, src, index, m, _CFG, limit)


def _sha(src):
    src.seek(0)
    digest = sha256()
    while chunk := src.read(_LIMIT):
        digest.update(chunk)
    return digest.hexdigest()


def _index(codec, src):
    index = codec.inspect(src, _CFG)
    require(not index.state.unknown and len(index.members) == 3408 and not any(
        m.flags or m.unknown for m in index.state.records))
    return index


class _Compare:
    """Compare a canonical rebuild without writing another full archive."""

    def __init__(self, src):
        self.src, self.offset = src, 0

    def seek(self, pos, whence=0):
        require(pos == self.offset == 0 and whence in (0, 2))
        return self.offset

    def tell(self):
        return self.offset

    def write(self, data):
        self.src.seek(self.offset)
        require(self.src.read(len(data)) == data)
        self.offset += len(data)
        return len(data)


def _project_change(path, before, after):
    """Only allow previously exported JA fields or native image slots."""
    if path in stock._STORIES:
        codec = native.SevenDaysJapaneseRubyContextExactAnchors()
        config = codec.marks_config
    elif path in stock._SEVEN_FIELDS:
        codec = ui
        config = {'variant': ui.VARIANT, 'dialect': stock.save_dialect('seven-ja', path)
                  or stock._SEVEN_FIELDS[path][1]['seven-ja']}
    else:
        _check_image(path, before, after)
        return
    original = codec.parse(before, config)
    edited = codec.parse(after, config)
    require(tuple(u.key for u in original.units) == tuple(u.key for u in edited.units))
    require(codec.render(original, {u.key: u.source for u in edited.units}, config) == after)


def _check_image(path, before, after):
    from plugins.vn_kirikiri.seven_days_jpeg import SevenDaysJpeg
    from plugins.vn_kirikiri.seven_days_layer_codec import SevenDaysLayers
    from plugins.vn_kirikiri.tlg5 import Tlg5OpaqueAdditive, Tlg5Rgba
    from scriptneko.sdk import RasterImageCodec
    from scriptneko.vn_auto import kirikiri

    require(path.endswith(('.png', '.tlg', '.jpg', '.jpeg')) or path in stock._LAYER_FILES)
    png = RasterImageCodec('vn_kirikiri:png', version='1.0.0')
    jpeg = SevenDaysJpeg()
    codecs = (png, jpeg, SevenDaysLayers(), Tlg5OpaqueAdditive(), Tlg5Rgba())
    binding = kirikiri.binding('data.xp3', path, before, frozenset(), stock='seven-ja', jpeg=jpeg)
    require(binding and binding.kind == 'image')
    codec = next((c for c in codecs if c.codec_id == binding.codec_id), None)
    require(codec)
    docs = [codec.decode(raw, binding.config) for raw in (before, after)]
    require([(f.frame_id, f.width, f.height) for f in docs[0].frames] ==
            [(f.frame_id, f.width, f.height) for f in docs[1].frames])
    changes = {a.frame_id: b.png for a, b in zip(docs[0].frames, docs[1].frames, strict=True) if a.png != b.png}
    # Re-encoding a JPEG is not idempotent. Validate its pinned layout
    # and frame geometry above, then retain it verbatim.
    if codec is not jpeg:
        require(codec.encode(docs[0], changes, binding.config) == after)


def _verify_project(codec, original, index, project):
    current = _index(codec, project)
    changes = {}
    budget = 96 * _LIMIT
    for a, b in zip(index.members, current.members, strict=True):
        require(a.key == b.key and a.name == b.name)
        if a.state.raw == b.state.raw:
            continue
        budget -= b.size
        require(budget >= 0)
        raw = _read(codec, project, current, b, 32 * _LIMIT)
        _project_change(a.name, _read(codec, original, index, a, 32 * _LIMIT), raw)
        changes[a.key] = BytesIO(raw)
    compare = _Compare(project)
    codec.rebuild(original, index, changes, compare, _CFG)
    require(compare.tell() == current.state.size)
    return current


def _source(original, project=None):
    codec = XP3ArchiveCodec()
    original.seek(0, 2)
    require(original.tell() == _INPUT_SIZE and _sha(original) == _INPUT_SHA)
    index = _index(codec, original)
    require(index.state.signature.hex() == _SIGNATURE)
    if project is None:
        return codec, original, index
    return codec, project, _verify_project(codec, original, index, project)


def _collect(codec, src, index, edits):
    result, changes, renderers = {}, {}, {}
    require(type(edits) is dict and len(edits) <= _BUTTONS)
    for m in index.members:
        if m.name in visual.RENDERERS:
            raw = _read(codec, src, index, m, 512 * 1024)
            renderers[m.key] = BytesIO(renderer(m.name, raw, False))
        if m.name not in stock._STORIES:
            continue
        raw = _read(codec, src, index, m)
        _, fields = parse_story(raw, m.key, m.name)
        require(all(f.caption == f.source for f in fields.values()))
        result.update({k: f.source for k, f in fields.items()})
        local = {k: edits[k] for k, f in fields.items() if k in edits and edits[k] != f.source}
        if local:
            changes[m.key] = BytesIO(render_story(raw, m.key, m.name, local))
    require(len(renderers) == 2 and len(result) == _BUTTONS and edits.keys() <= result.keys())
    if changes:
        changes.update(renderers)
    return result, changes


def extract(original, project=None):
    return _collect(*_source(original, project), {})[0]


def build(original, output, edits, *, allow_renderers=False, project=None):
    codec, src, index = _source(original, project)
    before = _sha(src)
    labels, changes = _collect(codec, src, index, edits)
    if changes and allow_renderers is not True:
        raise FormatError('choice', 'Changing Japanese button captions requires --allow-renderers')
    codec.rebuild(src, index, changes, output, _CFG)
    require(_sha(src) == before)
    fresh_codec = XP3ArchiveCodec()
    fresh = _index(fresh_codec, output)
    active = bool(changes)
    seen = set()
    for a, b in zip(index.members, fresh.members, strict=True):
        require(a.name == b.name and a.key == b.key)
        if a.key not in changes:
            require(a.state.raw == b.state.raw)
            continue
        seen.add(a.key)
        data = _read(fresh_codec, output, fresh, b)
        require(data == changes[a.key].getvalue())
        source = _read(codec, src, index, a)
        if a.name in visual.RENDERERS:
            require(renderer(a.name, data, active) == source)
        else:
            _, fields = parse_story(data, a.key, a.name)
            require(all(f.caption == edits.get(key, labels[key]) for key, f in fields.items()))
            require(render_story(data, a.key, a.name, {k: f.source for k, f in fields.items()}) == source)
    require(seen == changes.keys())
    # Check every unchanged byte too, including padding and the old index.
    src.seek(0)
    output.seek(0)
    require(output.read(11) == src.read(11))
    output.seek(19)
    src.seek(19)
    for _ in range(19, index.state.size, _LIMIT):
        block = src.read(min(_LIMIT, index.state.size-src.tell()))
        require(block and output.read(len(block)) == block)
    require(src.tell() == index.state.size and _sha(src) == before)
    digest = _sha(output)
    if not active:
        require(digest == before)
    return dict(captions=len(labels), changed=sum(value != labels[k] for k, value in edits.items()),
                members=len(seen), source_sha256=before, result_sha256=digest)


def _unique(items):
    result = dict(items)
    require(len(result) == len(items))
    return result


@contextmanager
def _publish(path, protected):
    path = path.absolute()
    parent = validated_local_root(path.parent)
    require(not path.exists() and not path.is_symlink() and not path.is_relative_to(protected))
    require(path.name and not re.search(r'[<>:"|\x00-\x1f?*]', path.name)
            and path.name == path.name.rstrip(' .')
            and not re.match(r'^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', path.name, re.I))
    with pinned_directory(parent), tempfile.NamedTemporaryFile(mode='w+b', dir=parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            yield out
            out.flush()
            os.fsync(out.fileno())
            out.close()
            if os.name == 'nt':
                os.rename(temporary, path)
                temporary = None
            else:
                os.link(temporary, path)
        finally:
            out.close()
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('extract', 'build'))
    parser.add_argument('game', type=Path, help='Original Seven Days folder')
    parser.add_argument('json', type=Path, help='Private UTF-8 mapping of button IDs to captions')
    parser.add_argument('--project', type=Path, help='A single native JA export from the standard scanner')
    parser.add_argument('--output', type=Path, help='Fresh XP3 outside the game folder')
    parser.add_argument('--allow-renderers', action='store_true',
                        help='Permit two linked button drawing expressions in the exported copy')
    args = parser.parse_args()
    require(bool(args.output) == (args.action == 'build') and args.json.suffix.lower() == '.json')
    game = validated_local_root(args.game.absolute())
    if args.project:
        require(args.project.suffix.lower() == '.xp3' and not args.project.absolute().is_relative_to(game))
    with ExitStack() as stack:
        def read(path):
            path = path.absolute()
            return stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True))
        original = read(game / 'data.xp3')
        project = read(args.project) if args.project else None
        if not args.output:
            labels = extract(original, project)
            with _publish(args.json, game) as fp:
                fp.write(json.dumps(labels, indent=2, ensure_ascii=False).encode('utf-8'))
            return
        require(args.output.suffix.lower() == '.xp3')
        data = read(args.json).read(_LIMIT+1)
        require(len(data) <= _LIMIT)
        edits = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_unique)
        with _publish(args.output, game) as fp:
            summary = build(original, fp, edits, allow_renderers=args.allow_renderers, project=project)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        cli()
