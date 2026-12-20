# SPDX-License-Identifier: GPL-3.0-only
"""Admit reviewed Ciconia MPEG pictures in their existing physical NSA slots."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory
import json

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_fault_one_media import tools
from .game_patch_sound_drop_core import require, verify_stream
from .game_patch_tokyo_babel_mpeg import tables, trace
from .tokyo_mpeg_linear import compare_structure


PROFILE = ('profile_ciconia_phase1_localization:four-source-bilingual-speakers-fixed-slot-mpeg-v5', '1.4.0')
PROFILES = frozenset((PROFILE, ('profile_ciconia_phase1_localization:four-source-colored-bilingual-speakers-fixed-slot-mpeg-v6', '1.5.0')))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:four-source-bilingual-continuation-speakers-fixed-slot-mpeg-v7', '1.6.0'),))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:cross-platform-launcher-icons', '1.7.0'),))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:four-source-controlled-bilingual-cues-v8', '1.8.0'), ('profile_ciconia_phase1_localization:controlled-bilingual-cues-and-platform-icons-v8', '1.8.0')))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:bilingual-display-cues-and-platform-icons-v9', '1.9.0'),))
_DISPLAY_ICONS = ('profile_ciconia_phase1_localization:bilingual-display-cues-and-platform-icons-v9', '1.9.0')
_DISPLAY_ICONS_MOVIE = 'scriptneko-ciconia/arc2.nsa/member-000233.mpg'
WARNING_PROFILE = ('profile_ciconia_phase1_localization:manual-english-warning247-user-prepared-window', '1.10.1')
WARNING_SLOT = 'scriptneko-ciconia/arc2.nsa/member-000247.mpg'
MULTI_WARNING_PROFILE = ('profile_ciconia_phase1_localization:manual-english-five-user-prepared-warning-windows', '1.11.0')
TITLE_PROFILE = ('profile_ciconia_phase1_localization:manual-english-arc2-opening-and-prologue-title-windows', '1.12.0')
PROFILES |= frozenset((WARNING_PROFILE, MULTI_WARNING_PROFILE, TITLE_PROFILE))
ARC_TITLE_PROFILE = ('profile_ciconia_phase1_localization:manual-english-arc-director-and-japanese-title-windows', '1.13.0')
ALL_PREPARED_PROFILE = ('profile_ciconia_phase1_localization:manual-english-nine-prepared-warnings-and-titles', '1.14.0')
COMBINED_EN_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-nine-prepared-films', '1.16.0')
DUAL_OPENING_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-dual-opening', '1.17.0')
TRIPLE_OPENING_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-three-opening-windows', '1.18.0')
ALL_PREPARED_PROFILES = (ALL_PREPARED_PROFILE, COMBINED_EN_PROFILE, DUAL_OPENING_PROFILE, TRIPLE_OPENING_PROFILE)
PROFILES |= frozenset((ARC_TITLE_PROFILE, *ALL_PREPARED_PROFILES))
PREFIX = 'scriptneko-ciconia'
DECODER_ENV = 'SCRIPTNEKO_CICONIA_TRUSTED_FFMPEG'
CONFIG = {'variant': 'nsa-stored-ordinal-byte-names-v1'}
BLOCK = 1024**2
MAX_ARCHIVE = 2 * 1024**3
CATALOGUE = json.loads(Path(__file__).with_name('ciconia_prepared_mpeg_catalogue.json').read_bytes())
SOURCES = CATALOGUE['archives']
MOVIES = CATALOGUE['movies']
WARNING_FACTS = CATALOGUE['exact_private_warning_window']
PREPARED_WARNINGS = {WARNING_SLOT: WARNING_FACTS, **CATALOGUE['additional_warning_windows']}
PREPARED_ARC_TITLES = CATALOGUE['additional_arc_title_windows']
PREPARED_TITLES = CATALOGUE['additional_title_windows']
PREPARED_WINDOWS = PREPARED_WARNINGS | PREPARED_TITLES
DUAL_OPENING = CATALOGUE['dual_opening_main_and_final_title']
TRIPLE_OPENING = CATALOGUE['triple_opening_main_intertitle_and_final']
DUAL_OPENING_SLOT = 'scriptneko-ciconia/arc2.nsa/member-000248.mpg'


def nested_movie_path(path):
    return path.count('/')>=2 and path.split('/',1)[0].casefold()==PREFIX


def select_uploads(plan, extras, profile_lookup):
    selected = [row for row in extras if nested_movie_path(row['path'])]
    if not selected:
        return {}
    profile = profile_lookup()
    require((profile['profile_id'],profile['version']) in PROFILES,
            'Select the exact Ciconia movie recipe', 'lineage')
    result = {}
    for item in selected:
        path = item['path']
        require((profile['profile_id'], profile['version']) != _DISPLAY_ICONS or path == _DISPLAY_ICONS_MOVIE,
                'This Ciconia profile accepts only its exact reviewed movie clip', 'lineage')
        require(path in MOVIES and path not in result, 'Use a unique exact Ciconia movie path', 'conflict')
        identity = (profile['profile_id'],profile['version'])
        new_warning = identity in (WARNING_PROFILE, MULTI_WARNING_PROFILE, TITLE_PROFILE)
        if identity == WARNING_PROFILE:
            require(path == WARNING_SLOT, 'Use only the exact Ciconia warning carrier for this profile', 'lineage')
        if identity == MULTI_WARNING_PROFILE:
            require(path in PREPARED_WARNINGS, 'Use one of the five exact Ciconia warning carriers', 'lineage')
        if identity == TITLE_PROFILE:
            require(path in PREPARED_TITLES, 'Use one of the two exact Ciconia title or credit carriers', 'lineage')
        if identity in ALL_PREPARED_PROFILES:
            require(path in PREPARED_WINDOWS or path in PREPARED_ARC_TITLES,
                    'Use one of the nine reviewed Ciconia warning or title carriers', 'lineage')
            new_warning = path in PREPARED_WINDOWS
        facts = PREPARED_WINDOWS[path] if new_warning else MOVIES[path]
        if identity == ARC_TITLE_PROFILE or identity in ALL_PREPARED_PROFILES and path in PREPARED_ARC_TITLES:
            require(path in PREPARED_ARC_TITLES, 'Use one of the two exact Ciconia arc cards', 'lineage')
            facts = PREPARED_ARC_TITLES[path]
        archive = facts['archive']
        source = SOURCES[archive]
        captured = [row for row in plan['files'] if row['name']==row['path']==archive]
        require(len(captured)==1 and all(captured[0][key]==value for key,value in source.items()),
                'Capture the exact original Ciconia NSA', 'lineage')
        require(item['size']==facts['size'], 'Ciconia MPEG size changed', 'limit')
        if identity == TRIPLE_OPENING_PROFILE and path == DUAL_OPENING_SLOT:
            result[path] = dict(item, _ciconia_triple_opening=True)
        elif identity == DUAL_OPENING_PROFILE and path == DUAL_OPENING_SLOT:
            result[path] = dict(item, _ciconia_dual_opening=True)
        elif identity == ARC_TITLE_PROFILE or identity in ALL_PREPARED_PROFILES and path in PREPARED_ARC_TITLES:
            result[path] = dict(item, _ciconia_arc_title_window=True)
        else:
            result[path] = dict(item, _ciconia_warning_window=True) if new_warning else item
    return result


def frames(decoder, media, out, expected, check):
    args = ('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file',
            '-f','mpeg','-threads','2','-copyts','-i',media,'-map','0:v:0','-an','-fps_mode',
            'passthrough','-enc_time_base:v','demux','-threads:v','1','-c:v','rawvideo',
            '-f','framehash','-hash','sha256','-')
    raw = trace(decoder,args,out,check,maximum=2*BLOCK)
    require(b'#tb 0: 1/90000' in raw and b'#dimensions 0: 1280x720' in raw,
            'Ciconia movie dimensions or clock changed')
    rows = [tuple(cell.strip() for cell in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(len(rows)==expected and all(len(row)==6 and row[0]==b'0' and row[4]==b'1382400'
            and len(row[5])==64 for row in rows), 'Unexpected decoded Ciconia frame shape')
    return rows


def _warning_video_structure(media, payload_segments, extent):
    import re
    with media.open('rb') as stream:
        payload = stream.read(extent + 1)
    require(extent in (6236164, 6623236, 20633604, 97882116, 10795012) and len(payload) == extent, 'The Ciconia warning movie extent changed')
    video = b''.join(payload[start:end] for start,end in payload_segments)
    marks = re.finditer(rb'\x00\x00\x01[\x00\xb2\xb3\xb5\xb7\xb8\xb9]', video)
    return sha256(b''.join(mark.start().to_bytes(4,'little')+mark[0][-1:] for mark in marks)).hexdigest()


def validate(stock, prepared, facts, room, decoders, check):
    with stock.open('rb') as before, prepared.open('rb') as after:
        compare_structure(before,after,facts,check)
    window = facts.get('exact_window')
    windows = facts.get('exact_windows') or ([window] if window else [])
    if windows:
        expected_shape = facts['elementary_structure_sha256']
        require(_warning_video_structure(stock,facts['video_payload_segments'],facts['size'])==expected_shape and
                _warning_video_structure(prepared,facts['video_payload_segments'],facts['size'])==expected_shape,
                'Ciconia warning changed its elementary sequence, GOP, or picture start layout')
    decoder, probe = decoders
    streams, container, packets = tables(probe,stock,room/'stock-packets.json',check)
    new_streams, new_container, new_packets = tables(probe,prepared,room/'edited-packets.json',check)
    require(streams==new_streams and container==new_container and [row['codec_name'] for row in streams]
            in (['mpeg1video'],['mpeg1video','mp1'],['mpeg1video','mp2']),
            'Ciconia movie stream headers changed')
    require(len(packets)==len(new_packets) and sum(row['stream_index']==1 for row in packets)==facts['audio_packets'],
            'Ciconia movie packet counts changed')
    changed_packets = []
    for ordinal,(old,new) in enumerate(zip(packets,new_packets,strict=True)):
        if old == new:
            continue
        require(old['stream_index']==new['stream_index']==0 and old.keys()==new.keys() and all(
            key=='data_hash' or new[key]==value for key,value in old.items()), 'Ciconia audio, clocks or packet extents changed')
        changed_packets.append(ordinal)
    if windows:
        require(bool(changed_packets) and set(changed_packets)<=set(facts['editable_video_packets']),
                'Ciconia warning changed a packet outside the reviewed window')
    else:
        require(len(changed_packets)==1, 'Ciconia accepts only a change in one bounded video packet')
    before = frames(decoder,stock,room/'stock-frames.txt',facts['frame_count'],check)
    after = frames(decoder,prepared,room/'edited-frames.txt',facts['frame_count'],check)
    changed = [number for number,(old,new) in enumerate(zip(before,after,strict=True)) if old!=new]
    require([row[:-1] for row in before]==[row[:-1] for row in after], 'Ciconia displayed clocks changed')
    if windows:
        require(bool(changed) and all(any(start<=frame<stop for start,stop in windows) for frame in changed),
                'Ciconia warning changed a display frame outside the reviewed window')
    else:
        require(changed==[facts['frame_ordinal']], 'Ciconia accepts only the exact non-reference frame')


def _member(codec, stream, index, facts, path, check):
    with path.open('xb') as output:
        codec.read_member(stream,index,facts['key'],output,CONFIG)
    with path.open('rb') as candidate:
        expected = {key:facts[key] for key in ('size','sha256')}
        verify_stream(candidate,facts['size'],expected,check,'Captured Ciconia member changed')


def edit_archive(codec, name, row, original, selections, room, decoders, check):
    stock = SOURCES[name]
    guarded = {key:row[key] for key in ('size','sha256')}
    require(stock['size']<=row['size']<=MAX_ARCHIVE, 'Ciconia export exceeds its bounds', 'limit')
    require(disk_usage(room).free>=row['size']+128*BLOCK, 'Insufficient Ciconia temporary space', 'limit')
    merged = room/name
    checked_copy(row['path'],merged,guarded,MAX_ARCHIVE,check)
    with Path(original).open('rb') as source, merged.open('r+b') as edited:
        verify_stream(source,stock['size'],stock,check,'Captured Ciconia archive changed')
        before, after = (codec.inspect(stream,CONFIG) for stream in (source,edited))
        require(before.state.base==after.state.base and [(m.key,m.name) for m in before.members]==
                [(m.key,m.name) for m in after.members], 'Ciconia archive identity changed')
        for count,(path, item) in enumerate(selections.items()):
            facts = PREPARED_WINDOWS[path] if item.get('_ciconia_warning_window') else MOVIES[path]
            if item.get('_ciconia_arc_title_window'):
                facts = PREPARED_ARC_TITLES[path]
            if item.get('_ciconia_dual_opening'):
                facts = DUAL_OPENING
            if item.get('_ciconia_triple_opening'):
                facts = TRIPLE_OPENING
            old, new = (index.member(facts['key']) for index in (before,after))
            require(old==new and old.state==new.state and old.size==facts['size'] and old.state.raw_supported,
                    'Ciconia movie member extent changed')
            offset, size = old.state.offset, old.size
            require(before.state.base<=offset<offset+size<=stock['size'] and not any(
                m.key!=old.key and m.state.offset<offset+size and offset<m.state.offset+m.state.stored
                for m in after.members), 'Ciconia movie extents overlap')
            work = room/str(count)
            work.mkdir()
            a,b,c = (work/label for label in ('stock.mpg','exported.mpg','prepared.mpg'))
            _member(codec,source,before,facts,a,check)
            _member(codec,edited,after,facts,b,check)
            checked_copy(item['source'],c,{key:item[key] for key in ('size','sha256')},size,check,code='upload_changed')
            validate(a,c,facts,work,decoders,check)
            with c.open('rb') as candidate:
                for start,stop in facts['physical_picture_ranges']:
                    check()
                    edited.seek(offset+start)
                    candidate.seek(start)
                    edited.write(candidate.read(stop-start))
            from hashlib import sha256
            from io import BytesIO
            native = BytesIO()
            codec.read_member(edited,after,facts['key'],native,CONFIG)
            require(sha256(native.getbuffer()).hexdigest()==item['sha256'], 'Fresh Ciconia movie was not the uploaded version')
        edited.seek(0)
        result = hash_stream(edited,MAX_ARCHIVE,check)
    return dict(row,path=merged,**result)


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = select_uploads(plan,extras,lambda:profile)
    if not selected:
        yield outputs,extras
        return
    by_archive = {}
    for path,item in selected.items():
        by_archive.setdefault(MOVIES[path]['archive'],{})[path] = item
    with (TemporaryDirectory(dir=scratch,prefix='sn-ciconia-51-mpeg-') as prefix,
          tools(check,decoder_env=DECODER_ENV,label='Ciconia') as decoders,
          runtime.plugins.operation('vn_ponscripter',invocation=_scope()) as provider):
        codec = provider.archive_codecs['vn_ponscripter:nsa-stored-ordinal']
        updated = []
        for row in outputs:
            name = row['name']
            if name in by_archive:
                require(name in originals, 'Capture the exact Ciconia movie archive', 'lineage')
                room = Path(prefix)/name
                room.mkdir()
                row = edit_archive(codec,name,row,originals[name],by_archive.pop(name),room,decoders,check)
            updated.append(row)
        require(not by_archive, 'Ciconia movie source not prepared', 'lineage')
        yield updated,[row for row in extras if row['path'] not in selected]




@contextmanager
def prepare_after(previous,previous_hook,runtime,profile,plan,outputs,originals,extras,scratch,check):
    with prepare(runtime,profile,plan,outputs,originals,extras,scratch,check) as pending:
        native, remaining = pending
        with previous(previous_hook,runtime,profile,plan,native,originals,remaining,scratch,check) as result:
            yield result
