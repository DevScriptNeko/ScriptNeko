# SPDX-License-Identifier: GPL-3.0-only
"""Validate the two captioned Sekimeiya movies and preserve the other native members."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_sona_media import capture, description, require, trusted_tools, webm_header


PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-native-prepared-films','1.6.0')
NOTES_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-native-prepared-films-and-story-notes', '1.7.0')
QUESTIONS_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-notes-and-question-prompts', '1.8.0')
CAPTIONS_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-localized-choice-captions', '1.9.0')
PRINTABLE_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-optional-printable-devbook', '1.10.0')
DISPLAY_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-display-labels-and-printable-devbook', '1.11.0')
STILL_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-lossless-jpeg-displays-and-devbook', '1.12.0')
STILL_LOADERS = {'lib/windows-x86_64/librenpython.dll': (16032768,
                                         '5460aa3e3e298ea9f7f47f3545c0faedb74d6463df36286426e4c1f7122997ff'),
 'lib/windows-x86_64/libpython2.7.dll': (6641664,
                                         '069f6cf64e8651db47d4a75953e2d7e49a59559ba207d1597fe591255baf1dc8'),
 'renpy/display/pgrender.pyo': (4695,
                                'cae8fc8c4a065fe9f093204bce9fa10b8a664d1edef95ba0c4d21f3e6dd5a7cd'),
 'renpy/display/im.pyo': (38838,
                          '84f6e2029ac80241b39097ae4e3d680f0237da8a139a7639ecc6d8e6c32703b6'),
 'renpy/loader.pyo': (23073,
                      '932b3f00dddecf63a32ece3d1a0158524e3f914cdff7f89ced93e37b7143d03e'),
 'renpy/vc_version.pyo': (132,
                          '2ad3112e9bea0c4c83c9e0b0abcb2c471bfde358f50e3155300da54f35ba46fb')}
PRINTABLE_SOURCE = ('DevelopmentBook.pdf', (14_151_786, '6f71892deb90122e0df0e45eb73fd1b814e26324c663f168fc7bbfeb48f9afb1'))
ARCHIVE = 'game/videos.rpa'
ARCHIVE_PINS = {
    'game/scripts.rpa':(15747158,'58ae7641d3c1ffbf7c038a81e5cd508c76bf468995c1efb109d1865c0f07508b'),
    'game/devbook.rpa':(44489452,'b6b3cf3b17f9fb337d672e1d6f36a3aa8a9b9b9ecdc2b16380b5c5aefb06bd18'),
    'game/gui.rpa':(36151579,'6242c3322bd16a932741c4424ac59e58ccac3de16fc018eeb9d1cfd26f729378'),
    'game/images.rpa':(771452265,'90bd6e73751410c7d97620b5ed3299b354fc3c66d70bf9322af5c4e75135e1a6'),
    'game/sprites.rpa':(195592847,'47d4229bcdcf3b8db17a45578c6dbd5f3e4fe39b425fdbf57617d0894374508a'),
    ARCHIVE:(267007936,'0295360644d73ebb45090ce02fe9072d29d69994abdc838579db8fa70009f500'),
}
MEMBERS = {
    'movies/ts.webm':(21172094,'702edc7f6705f5b56ce815cd02b0ae07da0846dd7d99eedce218593baaa4c54d'),
    'movies/c1.webm':(48993450,'3d79707ad164762c3dc85820f907ba4f62371b51fb437626e1c95e08847395e7'),
    'movies/c3-1.webm':(43989,'5bf8327ed2248a07665f92ed3fd706871ddb4b59c6e3b46ea4d2a34aa9848584'),
    'movies/splashscreen.webm':(3925853,'bce24e4b6719422aaa3c659f70be2f921c236501621d3a4b2e98a82f310e9ad6'),
    'movies/final.webm':(192872253,'a083f6d31fe853a83d4fb5cdba82c0eb6ac4ec0d89e7c79c2aa0174d69d10001'),
}
VERIFY = {'movies/c1.webm':(4130,6891,440,'30000/1001'),'movies/final.webm':(14848,24748,328,'60/1')}
VERIFY.update({'movies/ts.webm': (3310, 5517, 8, '30/1'), 'movies/splashscreen.webm': (202, 338, 645, '30000/1001')})
PREFIX = 'scriptneko-sekimeiya'
UPLOADS = {f'{PREFIX}/{member}':member for member in VERIFY}
CONFIG = {'variant':'rpa-3.0-python2-single-segment-v1'}
MAX_CLIP = 256*1024**2
MAX_BANK = 2*MAX_CLIP+32*1024**2
HEADER = 34
PAD = b"Made with Ren'Py."


def selections(plan, files, *, profile_lookup=None):
    chosen = [row for row in files if row['path'].split('/')[0].casefold() == PREFIX]
    if not chosen:
        return {}
    require(len({row['path'] for row in chosen}) == len(chosen) and all(row['path'] in UPLOADS for row in chosen),
            'Select exact Sekimeiya prepared movie paths','conflict')
    sources = {row['name']:(row['size'],row['sha256']) for row in plan['files'] if row['name'] == row['path']}
    selected = profile_lookup() if callable(profile_lookup) else None
    identity = (selected['profile_id'], selected['version']) if selected is not None else None
    if sources != ARCHIVE_PINS or identity in (PRINTABLE_PROFILE, DISPLAY_PROFILE, STILL_PROFILE):
        name, evidence = PRINTABLE_SOURCE
        required = ARCHIVE_PINS | {name: evidence}
        if identity == STILL_PROFILE:
            required = required | STILL_LOADERS
        require(sources == required and callable(profile_lookup),
                'Prepared Sekimeiya movies require the exact captured sources','lineage')
        require(identity in (PRINTABLE_PROFILE, DISPLAY_PROFILE, STILL_PROFILE),
                'Prepared Sekimeiya movies require the matching printable recipe','lineage')
    require(all(0 < row['size'] <= MAX_CLIP for row in chosen),'Sekimeiya prepared film exceeds the bounded size','limit')
    return {UPLOADS[row['path']]:row for row in chosen}


def frames(path, room, ffmpeg, check):
    arguments = ('-v','error','-nostdin','-xerror','-err_detect','explode','-copyts','-protocol_whitelist','file',
        '-f','webm','-threads','4','-i',path,'-map','0:v:0','-fps_mode','passthrough','-enc_time_base:v','1/1000',
        '-pix_fmt','yuv420p','-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    raw = capture(ffmpeg,arguments,room,check,seconds=240,limit=3*1024**2)
    require(b'#tb 0: 1/1000' in raw,'Unexpected Sekimeiya frame time base')
    rows = []
    for line in raw.splitlines():
        if line.startswith(b'#'):
            continue
        values = tuple(value.strip() for value in line.split(b','))
        require(len(values)==6 and values[0] == b'0' and values[4] == b'1382400','Unexpected decoded Sekimeiya picture extent')
        rows.append(values[1:])
    return rows


def validate(original, candidate, name, room, tools, check):
    require(webm_header(original,check) == webm_header(candidate,check),'Sekimeiya audio header or trim changed')
    ffmpeg,probe = tools
    before,audio = description(original,room,probe,check)
    after,prepared_audio = description(candidate,room,probe,check)
    require(before == after and len(before['streams']) == 2,'Sekimeiya movie stream properties changed')
    video,sound = before['streams']
    frame_count,packets,padding,rate = VERIFY[name]
    require((video['codec_name'],video['profile'],video['width'],video['height'],video['pix_fmt'],video['r_frame_rate'])
            == ('vp9','Profile 0',1280,720,'yuv420p',rate)
            and (sound['codec_name'],sound['sample_rate'],sound['channels']) == ('opus','48000',2),
            'Sekimeiya picture or sound does not match the native codec')
    require(len(audio) == packets and audio == prepared_audio and audio[0]['pts'] == -7
            and audio[-1]['side_data_list'][0]['discard_padding'] == padding,'Sekimeiya original audio packets or clocks changed')
    source,changed = frames(original,room,ffmpeg,check),frames(candidate,room,ffmpeg,check)
    require(len(source) == len(changed) == frame_count and all(a[:-1] == b[:-1] for a,b in zip(source,changed,strict=True)),
            'Sekimeiya decoded frame count or timing changed')
    require(any(a[-1] != b[-1] for a,b in zip(source,changed,strict=True)),'Prepared Sekimeiya film has no visual change')


def compact(codec, source, index, replacements, result, check):
    old,output = HEADER,HEADER
    layout = {}
    physical = sorted(index.members,key=lambda item:item.state.offset)
    for entry in physical:
        check()
        require(entry.state.offset == old+len(PAD) and codec.read(source,old,len(PAD)) == PAD,
                'Sekimeiya stock padding is outside its qualified layout')
        size = replacements[entry.name].stat().st_size if entry.name in replacements else entry.size
        layout[entry.name] = output+len(PAD),size
        old,output = entry.state.offset+entry.size,output+len(PAD)+size
    require(old == index.state.index_offset,'Sekimeiya movie bank contains unresolved original extents')
    key = index.state.public_key
    header = f'RPA-3.0 {output:016x} {key:08x}\n'.encode('ascii')
    require(len(header) == HEADER,'Unexpected Sekimeiya archive header size')
    with result.open('xb') as target:
        target.write(header)
        for entry in physical:
            check()
            target.write(PAD)
            offset,size = layout[entry.name]
            require(target.tell() == offset,'Unexpected Sekimeiya rebuilt member offset')
            if entry.name in replacements:
                with replacements[entry.name].open('rb') as edited:
                    codec.copy(edited,0,size,target)
            else:
                codec.copy(source,entry.state.offset,size,target)
        require(target.tell() == output,'Unexpected Sekimeiya rebuilt native index location')
        target.write(codec.compress_index(codec.encode_native_index([(e.name,*layout[e.name]) for e in index.members],key)))
    return layout


@contextmanager
def prepare_sekimeiya(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan,extras,profile_lookup=lambda: profile)
    if not chosen:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version']) in (PROFILE,NOTES_PROFILE,QUESTIONS_PROFILE,CAPTIONS_PROFILE,PRINTABLE_PROFILE,DISPLAY_PROFILE,STILL_PROFILE),'Select the exact Sekimeiya movie recipe','lineage')
    require(not set(chosen).intersection(('movies/ts.webm', 'movies/splashscreen.webm')) or (profile['profile_id'],profile['version']) in (CAPTIONS_PROFILE,PRINTABLE_PROFILE,DISPLAY_PROFILE,STILL_PROFILE),
            'The selected title movies require the exact English choice-caption recipe','lineage')
    original_size,original_pin = ARCHIVE_PINS[ARCHIVE]
    carrier = [current for current in outputs if current['name'] == ARCHIVE]
    require(len(carrier) == 1 and (carrier[0]['size'],carrier[0]['sha256']) == (original_size,original_pin),
            'Cannot replace a changed Sekimeiya bank','conflict')
    require(disk_usage(scratch).free >= 3*sum(extra['size'] for extra in chosen.values())+1024**3,
            'Insufficient disk space for the bounded Sekimeiya check','limit')
    original = Path(originals[ARCHIVE])
    with TemporaryDirectory(dir=scratch,prefix='sn-sekimeiya-movie-bank-') as room, ExitStack() as stack:
        room = Path(room)
        tools = stack.enter_context(trusted_tools(check))
        provider = stack.enter_context(runtime.plugins.operation('vn_renpy_container',invocation=_scope()))
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        source = stack.enter_context(open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True))
        require(hash_stream(source,original_size,check) == {'size':original_size,'sha256':original_pin},
                'Sekimeiya original bank changed','source_changed')
        source.seek(0)
        index = codec.inspect(source,CONFIG)
        require({entry.name:entry.size for entry in index.members} == {name:spec[0] for name,spec in MEMBERS.items()},
                'Sekimeiya native movie names or sizes changed')
        replacements = {}
        for entry in index.members:
            if entry.name not in chosen:
                continue
            stock,prepared = room/(entry.key+'-native.webm'),room/(entry.key+'-prepared.webm')
            with stock.open('xb') as output:
                codec.read_member(source,index,entry.key,output,CONFIG)
            with stock.open('rb') as movie:
                require(hash_stream(movie,MAX_CLIP,check)['sha256'] == MEMBERS[entry.name][1],
                        'Sekimeiya movie stock member changed','source_changed')
            upload = chosen[entry.name]
            checked_copy(upload['source'],prepared,{key:upload[key] for key in ('size','sha256')},MAX_CLIP,check,code='upload_changed')
            validate(stock,prepared,entry.name,room,tools,check)
            replacements[entry.name] = prepared
        target = room/'videos.rpa'
        layout = compact(codec,source,index,replacements,target,check)
        with target.open('rb') as output:
            reopen = codec.inspect(output,CONFIG)
            require([(entry.key,entry.name) for entry in reopen.members] == [(entry.key,entry.name) for entry in index.members],
                    'Sekimeiya native member identities changed during compact rebuild')
            for entry in reopen.members:
                check()
                reference = chosen[entry.name]['sha256'] if entry.name in chosen else MEMBERS[entry.name][1]
                require((entry.state.offset,entry.size) == layout[entry.name]
                        and codec.copy(output,entry.state.offset,entry.size).hex() == reference,
                        'Sekimeiya rebuilt member differs from its native witness')
            output.seek(0)
            metadata = hash_stream(output,MAX_BANK,check)
        yield [dict(current,path=target,**metadata) if current['name'] == ARCHIVE else current for current in outputs], [
            current for current in extras if current['path'] not in UPLOADS]


@contextmanager
def prepare_sekimeiya_after(previous, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with previous(runtime,profile,plan,outputs,originals,extras,scratch,check) as (middle,remaining):
        with prepare_sekimeiya(runtime, profile, plan, middle, originals, remaining, scratch, check) as prepared:
            from .game_patch_sekimeiya_devbook import prepare as prepare_devbook

            movie_outputs, movie_extras = prepared
            with prepare_devbook(profile, plan, movie_outputs, originals, movie_extras, scratch, check) as result:
                yield result
