# SPDX-License-Identifier: GPL-3.0-only
"""Admit exact Kindred movie replacements and rebuild the compact two-member RPA."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_sona_media import capture, description, prepare_sona_release, require, trusted_tools, webm_header


PROFILE = ('profile_kindred_spirits_graphics:steam-windows-native-speakers-and-prepared-movies','1.5.0')
PROFILES = (PROFILE, ('profile_kindred_spirits_graphics:steam-windows-native-display-fields-and-prepared-movies', '1.6.0'), ('profile_kindred_spirits_graphics:steam-windows-native-screens-common-and-prepared-movies', '1.7.0'))
ARCHIVE = 'game/mov.rpa'
RPA = {'variant':'rpa-3.0-python2-single-segment-v1'}
SOURCE = (141_416_340,'6e1b356475dd82b8a0bc1ddfecc712f0cdd078bf2309300baaa38df2887da679')
PINS = {
    ARCHIVE:SOURCE,
    'game/images.rpa':(310_721_719,'14a264d1d46e3235d892491ad372a61487184a4588e70a22eeed5fb54c273b60'),
    'game/icon.png':(2_813,'b411e8d82dec5bc15ed9332d14009dc347f941e89468f84f1e0f2dee2a672755'),
    'game/scenario.rpa':(14_102_255,'b96e31e7bca4ef33419afee872b68a59f18e7912bbdda6d6aca629c55bc81560'),
}
MOVIES = {
    'mov/0002.webm':(51_269_784,'1504ec48b03d38ded2bc05292ce75fdbd4790b895f56bc6ea25b9b1186f7dae0',2668,4447,8),
    'mov/0003.webm':(90_146_410,'a54aa9866db43994b3977a49a0c44febba72a10956e9e36d65e4642dd554d8ef',7440,12401,648),
}
PREFIX = 'scriptneko-kindred'
UPLOADS = {f'{PREFIX}/{name}':name for name in MOVIES}
MAX_MOVIE = 250_000_000
PAD = b"Made with Ren'Py."
HEADER = 34


def selections(plan, extras):
    matching = [item for item in extras if item['path'].split('/')[0].casefold() == PREFIX]
    if not matching:
        return {}
    require(len({item['path'] for item in matching}) == len(matching)
            and all(item['path'] in UPLOADS for item in matching),
            'Use the exact Kindred prepared movie paths','conflict')
    files = {item['name']:(item['size'],item['sha256']) for item in plan['files'] if item['name'] == item['path']}
    require(files == PINS,'Prepared Kindred films require the exact captured edition','lineage')
    require(all(0 < item['size'] <= MAX_MOVIE for item in matching),'Prepared Kindred movie is outside the size limit','limit')
    return {UPLOADS[item['path']]:item for item in matching}


def decoded_frames(path, room, ffmpeg, check):
    arguments = ('-v','error','-nostdin','-xerror','-err_detect','explode','-copyts','-protocol_whitelist','file',
        '-f','webm','-threads','4','-i',path,'-map','0:v:0','-fps_mode','passthrough','-enc_time_base:v','1/1000',
        '-pix_fmt','yuv444p','-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    raw = capture(ffmpeg,arguments,room,check,seconds=240,limit=2*1024**2)
    require(b'#tb 0: 1/1000' in raw,'Unexpected Kindred frame clock')
    frames = []
    for line in raw.splitlines():
        if line.startswith(b'#'):
            continue
        fields = tuple(token.strip() for token in line.split(b','))
        require(len(fields) == 6 and fields[0] == b'0' and fields[4] == b'1440000','Unexpected Kindred decoded frame extent')
        frames.append(fields[1:])
    return frames


def validate(stock, candidate, member, room, tools, check):
    require(webm_header(stock,check) == webm_header(candidate,check),'Kindred WebM audio header or timing changed')
    ffmpeg,probe = tools
    baseline,audio = description(stock,room,probe,check)
    edited,new_audio = description(candidate,room,probe,check)
    require(baseline == edited and len(baseline['streams']) == 2,'Kindred stream metadata changed')
    video,sound = baseline['streams']
    require((video['codec_name'],video['profile'],video['width'],video['height'],video['pix_fmt'],video['r_frame_rate'])
            == ('vp9','Profile 1',800,600,'yuv444p','30/1')
            and (sound['codec_name'],sound['sample_rate'],sound['channels']) == ('opus','48000',2),
            'Kindred movie codecs differ from the native edition')
    require(len(audio) == MOVIES[member][3] and audio == new_audio
            and audio[0]['pts'] == -7 and audio[-1]['side_data_list'][0]['discard_padding'] == MOVIES[member][4],
            'Kindred compressed audio packets or timing changed')
    source_frames = decoded_frames(stock,room,ffmpeg,check)
    candidate_frames = decoded_frames(candidate,room,ffmpeg,check)
    require(len(source_frames) == len(candidate_frames) == MOVIES[member][2]
            and all(a[:-1] == b[:-1] for a,b in zip(source_frames,candidate_frames,strict=True)),
            'Kindred decoded frame count or timing changed')
    require(any(a[-1] != b[-1] for a,b in zip(source_frames,candidate_frames,strict=True)),'Prepared Kindred movie has no visual edits')


def compact(codec, source, index, replacements, target, check):
    expected = {member.name for member in index.members}
    require(expected == set(MOVIES),'Kindred movie index does not match the captured edition')
    physical = sorted(index.members,key=lambda member:member.state.offset)
    old_pos,pos = HEADER,HEADER
    layout = {}
    for entry in physical:
        check()
        require(entry.state.offset == old_pos+len(PAD) and codec.read(source,old_pos,len(PAD)) == PAD,
                'Kindred movie archive padding changed')
        length = replacements[entry.name].stat().st_size if entry.name in replacements else entry.size
        layout[entry.name] = pos+len(PAD),length
        old_pos,pos = entry.state.offset+entry.size,pos+len(PAD)+length
    require(old_pos == index.state.index_offset,'Kindred movie archive contains unresolved extents')
    key = index.state.public_key
    rows = [(entry.name,*layout[entry.name]) for entry in index.members]
    header = f'RPA-3.0 {pos:016x} {key:08x}\n'.encode('ascii')
    require(len(header) == HEADER,'Unexpected Kindred archive header size')
    with target.open('xb') as out:
        out.write(header)
        for entry in physical:
            check()
            out.write(PAD)
            require(out.tell() == layout[entry.name][0],'Unexpected Kindred compact archive offset')
            if entry.name in replacements:
                with replacements[entry.name].open('rb') as clip:
                    codec.copy(clip,0,layout[entry.name][1],out)
            else:
                codec.copy(source,entry.state.offset,entry.size,out)
        require(out.tell() == pos,'Unexpected Kindred compact archive extent')
        out.write(codec.compress_index(codec.encode_native_index(rows,key)))
    return layout


@contextmanager
def prepare_kindred_release(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan,extras)
    if not chosen:
        yield outputs,extras
        return
    require((canonical_profile_id(profile['profile_id']),profile['version']) in PROFILES,'Select the exact Kindred prepared-movie recipe','lineage')
    carrier = [row for row in outputs if row['name'] == ARCHIVE]
    require(len(carrier) == 1 and (carrier[0]['size'],carrier[0]['sha256']) == SOURCE,
            'Kindred prepared movies cannot overwrite a changed native export','conflict')
    require(disk_usage(scratch).free >= 3*sum(row['size'] for row in chosen.values()) + 512*1024**2,
            'Insufficient space to verify Kindred movies','limit')
    origin = Path(originals[ARCHIVE])
    with TemporaryDirectory(dir=scratch,prefix='sn-kindred-media-') as directory, ExitStack() as stack:
        room = Path(directory)
        tools = stack.enter_context(trusted_tools(check))
        provider = stack.enter_context(runtime.plugins.operation('vn_renpy_container',invocation=_scope()))
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        source = stack.enter_context(open_readonly(origin.parent,origin.name,prevent_changes=True,writable_parents=True))
        require(hash_stream(source,SOURCE[0],check) == {'size':SOURCE[0],'sha256':SOURCE[1]},
                'Kindred captured movie archive changed','source_changed')
        source.seek(0)
        index = codec.inspect(source,RPA)
        require({entry.name:entry.size for entry in index.members} == {key:row[0] for key,row in MOVIES.items()},
                'Kindred native movies differ from the captured edition')
        replacements = {}
        for entry in index.members:
            check()
            if entry.name not in chosen:
                continue
            stock,edited = room/('stock-'+entry.key.rsplit('/',1)[-1]),room/('candidate-'+entry.key.rsplit('/',1)[-1])
            with stock.open('xb') as out:
                codec.read_member(source,index,entry.key,out,RPA)
            with stock.open('rb') as clip:
                require(hash_stream(clip,MAX_MOVIE,check)['sha256'] == MOVIES[entry.name][1],
                        'Kindred captured stock member changed','source_changed')
            extra = chosen[entry.name]
            checked_copy(extra['source'],edited,{key:extra[key] for key in ('size','sha256')},MAX_MOVIE,check,code='upload_changed')
            validate(stock,edited,entry.name,room,tools,check)
            replacements[entry.name] = edited
        target = room/'mov.rpa'
        layout = compact(codec,source,index,replacements,target,check)
        with target.open('rb') as final:
            read = codec.inspect(final,RPA)
            require([(entry.name,entry.key) for entry in read.members] == [(entry.name,entry.key) for entry in index.members],
                    'Kindred archive member identities changed during compact rebuild')
            for member in read.members:
                check()
                expected = chosen[member.name]['sha256'] if member.name in chosen else MOVIES[member.name][1]
                require((member.state.offset,member.size) == layout[member.name]
                        and codec.copy(final,member.state.offset,member.size).hex() == expected,
                        'Kindred archive member changed during compact rebuild')
            final.seek(0)
            evidence = hash_stream(final,2*MAX_MOVIE+1024**2,check)
        updated = [dict(row,path=target,**evidence) if row['name'] == ARCHIVE else row for row in outputs]
        yield updated,[extra for extra in extras if extra['path'] not in UPLOADS]


@contextmanager
def prepare_kindred_after_sona(runtime, profile, plan, outputs, originals, extras, scratch, check):
    with prepare_sona_release(runtime,profile,plan,outputs,originals,extras,scratch,check) as (sources,remaining):
        with prepare_kindred_release(runtime,profile,plan,sources,originals,remaining,scratch,check) as result:
            yield result
