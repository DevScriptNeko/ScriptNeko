# SPDX-License-Identifier: GPL-3.0-only
"""Prepare two witnessed Caffeine VP8 final frames, composable with opaque VP9."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from .trails_vp9_media import require

from . import caffeine_opaque_vp8_tail as plain_vp8_tail
from . import caffeine_opaque_vp9 as vp9


PREFIX = 'scriptneko-caffeine-opaque-vp8'
EXTRA_PREFIX = 'scriptneko-caffeine-opaque-vp8-plus'
EXTRA_UPLOADS = {'scriptneko-caffeine-opaque-vp8-plus/peach-blossoms.ivf': 'images/animation/peach_blossoms.webm', 'scriptneko-caffeine-opaque-vp8-plus/hearts.ivf': 'images/animation/transitions/hearts.webm', 'scriptneko-caffeine-opaque-vp8-plus/serve.ivf': 'images/animation/siphon-1/Serve.webm', 'scriptneko-caffeine-opaque-vp8-plus/oceane-stos.ivf': 'images/oceane/oceane-stos.webm', 'scriptneko-caffeine-opaque-vp8-plus/oceane-basement.ivf': 'images/cg/oceane_basement/oceane_basement.webm', 'scriptneko-caffeine-opaque-vp8-plus/oceane-ntos2.ivf': 'images/oceane/oceane-ntos2.webm', 'scriptneko-caffeine-opaque-vp8-plus/addgrinds.ivf': 'images/animation/siphon-1/addgrinds.webm', 'scriptneko-caffeine-opaque-vp8-plus/argyle-rain-0.ivf': 'images/animation/battle/argyle_rain_0.webm'}
EXTRA_SLOT_PIN = 'ba4ff44ccb11a813f4f4ebe380e894e0b4af1098eadb33d26cee29f8a5c62bfd'
EXTRA_SLOTS = Path(__file__).with_name('additional_opaque_vp8_tail_slots.json')
UPLOADS = {
    PREFIX + '/battle-stanley-2.ivf': 'images/animation/battle/battle_stanley_2.webm',
    PREFIX + '/siphon-switch-on.ivf': 'images/animation/siphon-1/Switch on.webm',
}
SLOTS = Path(__file__).with_name('opaque_vp8_tail_slots.json')
SLOT_PIN = '000cc3694aa4ed6258e89a8b9aaa76804539d4027c1a11f1eea1234bbee3eb17'
MAX_DONOR = 8 * 1024**2
FINAL_PREFIX = 'scriptneko-caffeine-opaque-vp8-final'
FINAL_PIN = '9d359c464c17fd06efdc45e2edcb7bf35cfd1caebde3d3a7e6c6770f7ae15a97'
FINAL_TABLE = Path(__file__).with_name('opaque_vp8_final_picture_slots.json')
FINAL_ARCHIVE_CAP = 671088640
FINAL_DONORS_CAP = 134217728


def final_catalogue():
    payload = FINAL_TABLE.read_bytes()
    require(len(payload) <= 128 * 1024 and sha256(payload).hexdigest() == FINAL_PIN,
            'The final-picture Caffeine VP8 slot table differs', 'lineage')
    entries = json.loads(payload)
    require(type(entries) is dict and len(entries) == 57, 'Unexpected Caffeine VP8 slot inventory', 'lineage')
    return entries


def catalogue(*, final=False):
    payload = SLOTS.read_bytes()
    require(len(payload) <= 64 * 1024 and sha256(payload).hexdigest() == SLOT_PIN,
            'Caffeine VP8 route qualification differs', 'lineage')
    extra = EXTRA_SLOTS.read_bytes()
    require(len(extra) <= 64 * 1024 and sha256(extra).hexdigest() == EXTRA_SLOT_PIN,
            'The expanded Caffeine VP8 slot table differs', 'lineage')
    return json.loads(payload) | json.loads(extra) | (final_catalogue() if final else {})


def select(profile, plan, uploads):
    wanted = [row for row in uploads if row['path'].partition('/')[0].casefold() in (PREFIX, EXTRA_PREFIX, FINAL_PREFIX)]
    if not wanted:
        return {}
    identity = canonical_profile_id(profile.get('profile_id')), profile.get('version')
    require(identity in (vp9.PROFILE, vp9.EXTENDED_PROFILE, vp9.FINAL_PROFILE, vp9.SPEAKER_PROFILE, vp9.KIKAI_PROFILE),
            'Choose the Caffeine opaque-film profile', 'lineage')
    allowed = UPLOADS if identity == vp9.PROFILE else UPLOADS | EXTRA_UPLOADS
    if identity in (vp9.FINAL_PROFILE, vp9.SPEAKER_PROFILE, vp9.KIKAI_PROFILE):
        table = final_catalogue()
        allowed |= {f'{FINAL_PREFIX}/{name.removesuffix(".webm")}.ivf': name for name in table}
        require(sum(row['size'] for row in wanted) <= FINAL_DONORS_CAP,
                'The prepared Caffeine VP8 batch exceeds its upload budget', 'limit')
    require(len(wanted) == len({row['path'] for row in wanted}) and all(row['path'] in allowed for row in wanted),
            'Choose distinct qualified Caffeine VP8 final pictures')
    require(all(0 < row['size'] <= MAX_DONOR for row in wanted), 'The Caffeine VP8 donor exceeds its limit', 'limit')
    spec = vp9.slot()
    files = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    require(files.get(vp9.ARCHIVE, {}).get('sha256') == spec['source_rpa_sha256']
            and files[vp9.ARCHIVE].get('size') == spec['source_archive_bytes']
            and files.get(vp9.SCRIPTS, {}).get('sha256') == spec['script_sha256'],
            'Capture the precise Caffeine video and script edition', 'lineage')
    return {allowed[row['path']]: row for row in wanted}


def framehash(decoder, file, out, check, spec):
    options = ('-v', 'error', '-nostdin', '-xerror', '-err_detect', 'explode', '-protocol_whitelist', 'file',
               '-f', 'webm', '-threads', '2', '-i', file, '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
               '-pix_fmt', 'yuv420p', '-threads:v', '1', '-f', 'framehash', '-hash', 'sha256', '-')
    body = trace(decoder, options, out, check, maximum=256*1024)
    size = f"#dimensions 0: {spec['width']}x{spec['height']}".encode()
    require(size in body, 'Prepared Caffeine VP8 dimensions differ on decoding')
    rows = [line for line in body.splitlines() if line and not line.startswith(b'#')]
    require(len(rows) == spec['frames'], 'Prepared Caffeine VP8 frame count differs')
    return rows


def member_edit(codec, index, source, member, upload, spec, room, decoder, check):
    donor = room / 'donor.ivf'
    checked_copy(upload['source'], donor, {key: upload[key] for key in ('sha256', 'size')}, MAX_DONOR, check)
    old = room / 'stock.webm'
    with old.open('xb') as output:
        codec.read_member(source, index, member.key, output, vp9.RPA_CONFIG)
    data = old.read_bytes()
    require(sha256(data).hexdigest() == spec['original_webm_sha256'],
            'Another change already targeted the Caffeine VP8 member', 'conflict')
    target = room / 'edited.webm'
    with target.open('xb') as output:
        plain_vp8_tail.replace(data, spec['tail_packet'], donor.read_bytes(), output,
                               width=spec['width'], height=spec['height'], rate=spec['rate'])
    prior = framehash(decoder, old, room/'stock-frames', check, spec)
    changed = framehash(decoder, target, room/'edited-frames', check, spec)
    require(prior[:-1] == changed[:-1] and prior[-1] != changed[-1]
            and prior[-1].rsplit(b',', 1)[0] == changed[-1].rsplit(b',', 1)[0],
            'The prepared Caffeine VP8 picture changed frame timing or earlier output')
    return target


@contextmanager
def prepare_vp8(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = select(profile, plan, extras)
    if not selected:
        yield outputs, extras
        return
    final = (canonical_profile_id(profile.get('profile_id')), profile.get('version')) in (vp9.FINAL_PROFILE, vp9.SPEAKER_PROFILE, vp9.KIKAI_PROFILE)
    catalogue_rows = catalogue(final=final)
    archive_cap = FINAL_ARCHIVE_CAP if final else vp9.MAX_ARCHIVE
    reference = Path(originals[vp9.ARCHIVE])
    rows = [row for row in outputs if row['name'] == vp9.ARCHIVE]
    require(len(rows) == 1, 'Captured Caffeine video export is missing', 'lineage')
    base, = rows
    carrier = Path(base['path'])
    expected = vp9.slot()
    with TemporaryDirectory(dir=scratch, prefix='sn-caffeine-vp8-prepared-') as folder, ExitStack() as stack:
        room = Path(folder)
        decoder, _ = stack.enter_context(trusted_tools(check))
        source = stack.enter_context(open_readonly(reference.parent, reference.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(source, vp9.MAX_ARCHIVE, check) ==
                {'size': expected['source_archive_bytes'], 'sha256': expected['source_rpa_sha256']},
                'The captured stock Caffeine video archive differs', 'source_changed')
        current = stack.enter_context(open_readonly(carrier.parent, carrier.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(current, archive_cap, check) == {'size': base['size'], 'sha256': base['sha256']},
                'The prior Caffeine RPA output differs', 'output_changed')
        codec = runtime.game_assets.get_archive_codec(vp9.RPA_ID, '1.0.0')
        index = codec.inspect(current, vp9.RPA_CONFIG)
        discovered = {member.name: member for member in index.members if member.name in selected}
        require(discovered.keys() == selected.keys(), 'Qualified Caffeine VP8 tail clips are missing', 'source_changed')
        inputs = {}
        for ordinal, (name, member) in enumerate(discovered.items()):
            work = room / f'clip-{ordinal}'
            work.mkdir()
            clip = member_edit(codec, index, current, member, selected[name], catalogue_rows[name], work, decoder, check)
            inputs[member.key] = stack.enter_context(clip.open('rb'))
        target = room / 'video.rpa'
        with target.open('xb') as output:
            codec.rebuild(current, index, inputs, output, vp9.RPA_CONFIG)
        with target.open('rb') as output:
            digest = hash_stream(output, archive_cap, check)
        produced = {**base, **digest, 'path': target}
        consumed = {row['path'] for row in selected.values()}
        yield [produced if row['name'] == vp9.ARCHIVE else row for row in outputs], [
            row for row in extras if row['path'] not in consumed]


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    with vp9.prepare(runtime, profile, plan, outputs, originals, extras, scratch, check) as (native, left):
        with prepare_vp8(runtime, profile, plan, native, originals, left, scratch, check) as combined:
            yield combined


def chosen_files(plan, extras, *, profile_lookup):
    if not any(row['path'].partition('/')[0].casefold() in (vp9.PREFIX, PREFIX, EXTRA_PREFIX, FINAL_PREFIX) for row in extras):
        return {}
    require(profile_lookup is not None, 'Choose the Caffeine opaque-film profile', 'lineage')
    profile = profile_lookup()
    vp9_input = vp9.select(profile, plan, extras)
    files = select(profile, plan, extras)
    if vp9_input is not None:
        files[vp9.slot()['member']] = vp9_input
    return files
