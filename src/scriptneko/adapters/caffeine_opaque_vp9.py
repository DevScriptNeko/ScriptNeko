# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in prepared VP9 route for the exact Caffeine opaque movie slot."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from . import trails_vp9_media as trails
from . import trails_vp9_splice as splice


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-prepared-webm', '1.9.0')
EXTENDED_PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-expanded-opaque-vp8', '1.10.0')
FINAL_PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-vp8-final-pictures', '1.11.0')
SPEAKER_PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-route-speakers', '1.12.0')
KIKAI_PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-kikai-wordmark', '1.13.0')
PREFIX = 'scriptneko-caffeine-opaque-vp9'
UPLOAD = PREFIX + '/constantine-duel.ivf'
ARCHIVE = 'game/video.rpa'
SCRIPTS = 'game/scripts.rpa'
RPA_ID = 'vn_renpy_container:rpa3-py2'
RPA_CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}
MAX_ARCHIVE = 512 * 1024**2
SOURCE = Path(__file__).with_name('constantine_native_vp9_slot.json')
SOURCE_PIN = '4726a790c3ccf859b37d27f81798f88a49d2ef9648e1c6fab2c9fcd5c40674b3'


def slot():
    body = SOURCE.read_bytes()
    trails.require(len(body) <= 64 * 1024 and sha256(body).hexdigest() == SOURCE_PIN,
                   'Caffeine VP9 slot qualification changed', 'lineage')
    return json.loads(body)


def select(profile, plan, extras):
    chosen = [row for row in extras if row['path'].partition('/')[0].casefold() == PREFIX]
    if not chosen:
        return None
    trails.require((canonical_profile_id(profile.get('profile_id')), profile.get('version')) in (PROFILE, EXTENDED_PROFILE, FINAL_PROFILE, SPEAKER_PROFILE, KIKAI_PROFILE),
                   'Choose the Caffeine opaque-film profile', 'lineage')
    trails.require(len(chosen) == 1 and chosen[0]['path'] == UPLOAD,
                   'Choose the exact Caffeine Constantine IVF slot')
    row = chosen[0]
    trails.require(trails.IVF.size < row['size'] <= trails.MAX_DONOR,
                   'Caffeine prepared IVF exceeds its limit', 'limit')
    spec = slot()
    files = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    trails.require(files.get(ARCHIVE, {}).get('sha256') == spec['source_rpa_sha256']
                   and files[ARCHIVE].get('size') == spec['source_archive_bytes']
                   and files.get(SCRIPTS, {}).get('sha256') == spec['script_sha256'],
                   'The Caffeine clip requires the precise video and script edition', 'lineage')
    return row


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = select(profile, plan, extras)
    if chosen is None:
        yield outputs, extras
        return
    spec = slot()
    reference = Path(originals[ARCHIVE])
    configured = [row for row in outputs if row['name'] == ARCHIVE]
    trails.require(len(configured) == 1, 'The selected Caffeine archive is absent', 'lineage')
    base, = configured
    carrier = Path(base['path'])
    with TemporaryDirectory(dir=scratch, prefix='sn-caffeine-vp9-prepared-') as scratch_name, ExitStack() as stack:
        room = Path(scratch_name)
        decoder, _ = stack.enter_context(trusted_tools(check))
        source = stack.enter_context(open_readonly(reference.parent, reference.name, prevent_changes=True, writable_parents=True))
        original = hash_stream(source, MAX_ARCHIVE, check)
        trails.require(original == {'size': spec['source_archive_bytes'], 'sha256': spec['source_rpa_sha256']},
                       'Captured Caffeine video archive changed', 'source_changed')
        stock = stack.enter_context(open_readonly(carrier.parent, carrier.name, prevent_changes=True, writable_parents=True))
        current = hash_stream(stock, MAX_ARCHIVE, check)
        trails.require(current == {'size': base['size'], 'sha256': base['sha256']},
                       'Previous Caffeine media output changed', 'output_changed')
        donor = room / 'donor.ivf'
        checked_copy(chosen['source'], donor, {key: chosen[key] for key in ('size', 'sha256')}, trails.MAX_DONOR, check)
        codec = runtime.game_assets.get_archive_codec(RPA_ID, '1.0.0')
        index = codec.inspect(stock, RPA_CONFIG)
        members = [member for member in index.members if member.name == spec['member']]
        trails.require(len(members) == 1 and 0 < members[0].size <= trails.MAX_MOVIE,
                       'Qualified Caffeine VP9 member is missing', 'source_changed')
        member = members[0]
        old = room / 'stock.webm'
        with old.open('xb') as stream:
            codec.read_member(stock, index, member.key, stream, RPA_CONFIG)
        body = old.read_bytes()
        trails.require(sha256(body).hexdigest() == spec['stock_webm_sha256'],
                       'Another change already targeted the Caffeine VP9 member', 'conflict')
        packets = trails.approved_gop(decoder, body, donor, spec, room, check)
        prepared = room / 'prepared.webm'
        with prepared.open('xb') as stream:
            splice.replace(body, spec['packets'], packets, stream)
        target = room / 'video.rpa'
        with prepared.open('rb') as clip, target.open('xb') as stream:
            codec.rebuild(stock, index, {member.key: clip}, stream, RPA_CONFIG)
        with target.open('rb') as stream:
            final = hash_stream(stream, MAX_ARCHIVE, check)
        new = {**base, **final, 'path': target}
        yield [new if row['name'] == ARCHIVE else row for row in outputs], [row for row in extras if row is not chosen]
