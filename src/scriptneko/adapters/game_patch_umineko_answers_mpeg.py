# SPDX-License-Identifier: GPL-3.0-only
"""Admit one verified non-reference picture per stock Umineko Answer Arcs opening."""
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.reader import hash_stream

from .game_patch_kanon_openings import trusted_tool
from .game_patch_tokyo_babel_mpeg import TOOLS, tables, trace
from .tokyo_mpeg_linear import compare_structure


PROFILE = ('profile_umineko_answers_localization:windows-en-dialogue-graphics-mpeg-v2','1.2.0')
PREFIX = 'scriptneko-umineko-answers'
NAMES = ('movie/umineko_op5.mpg','movie/umineko_op7.mpg')
UPLOAD = {f'{PREFIX}/{Path(name).name}':name for name in NAMES}
SOURCES = {'0.utf':'907444772a185a5084a109c2f130d06861087039373fcb73aaf08647080e0e1c'}
EXTENTS_PIN = '1b3f306e014e86f04947ec8d1c7fc9712a3d2f664b05c5b9b5f48b64d96d92e3'
TOOLS_ENV = {'ffmpeg.exe':'SCRIPTNEKO_UMINEKO_ANSWERS_FFMPEG','ffprobe.exe':'SCRIPTNEKO_UMINEKO_ANSWERS_FFPROBE'}
LOCAL_LOG_BUDGET = 32 * 1024**2


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code,message)


def media_facts():
    content=Path(__file__).with_name('umineko_answers_mpeg_extents.json').read_bytes()
    require(sha256(content).hexdigest()==EXTENTS_PIN,'Verified Umineko movie extents changed','lineage')
    rows=json.loads(content)
    require(set(rows)==set(NAMES),'Umineko movie extent table has unknown destinations','lineage')
    return rows


def selections(plan, extras, profile_lookup):
    pending=[row for row in extras if row['path'].split('/',1)[0].casefold()==PREFIX]
    shadow=any(row['path'].casefold() in NAMES for row in extras)
    if not pending and not shadow:
        return {}
    captured={row['name']:row for row in plan['files'] if row['name']==row['path']}
    if shadow and any(name in captured for name in NAMES):
        raise GameAssetError('conflict','Use the qualified prepared upload path for the Umineko opening')
    if not pending:
        return {}
    chosen={}
    for row in pending:
        name=UPLOAD.get(row['path'])
        require(name is not None and name not in chosen,'Use each qualified Umineko prepared movie path once','conflict')
        chosen[name]=row
    profile=profile_lookup()
    require(profile and (profile.get('profile_id'),profile.get('version'))==PROFILE,
            'Select the exact Umineko prepared opening profile','lineage')
    facts=media_facts()
    for name,data in facts.items():
        row=captured.get(name,{})
        require((row.get('size'),row.get('sha256'))==(data['size'],data['source_sha256']),
                'Capture both exact original Umineko Answer Arcs openings','lineage')
    for name,pin in SOURCES.items():
        require(captured.get(name,{}).get('sha256')==pin,
                'Capture the exact Umineko Answer Arcs Windows scenario','lineage')
    require(all(upload['size']==facts[name]['size'] for name,upload in chosen.items()),
            'Prepared Umineko openings must retain exact stock sizes','limit')
    return chosen


def frame_rows(decoder,path,output,check):
    args=('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file',
          '-f','mpeg','-threads','3','-copyts','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough',
          '-enc_time_base:v','demux','-threads:v','1','-c:v','rawvideo','-f','framehash','-hash','sha256','-')
    raw=trace(decoder,args,output,check,maximum=2*1024**2)
    require(b'#dimensions 0: 640x480' in raw and b'#tb 0: 1/90000' in raw,
            'Prepared Umineko opening dimensions or time base changed')
    rows=[tuple(cell.strip() for cell in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]
    require(all(len(row)==6 and row[0]==b'0' and row[4]==b'460800' and len(row[5])==64 for row in rows),
            'Prepared Umineko opening returned invalid native frame records')
    return rows


def changed_video_packet(original, edited, audio_count):
    require(len(original)==len(edited),'Prepared Umineko MPEG packet count changed')
    video = audio = 0
    for left,right in zip(original,edited,strict=True):
        if left['stream_index']==1:
            audio+=1
        if left!=right:
            require(left['stream_index']==right['stream_index']==0 and
                    {k:v for k,v in left.items() if k!='data_hash'}==
                    {k:v for k,v in right.items() if k!='data_hash'},
                    'Prepared Umineko opening altered original audio or packet clocks')
            video+=1
    require(video==1 and audio==audio_count,'Prepared Umineko opening has an unexpected changed-packet count')


def verify_media(original,prepared,stock,edited,witness,room,tools,check):
    try:
        compare_structure(original,prepared,witness,check)
    except GameAssetError as error:
        if error.code not in ('lineage','invalid'):
            raise
        raise GameAssetError(error.code,'Prepared Umineko opening altered bytes outside the verified B picture') from error
    decoder,probe=tools
    lanes,settings,packets=tables(probe,stock,room/'old-packets.json',check)
    latest,new_settings,new_packets=tables(probe,edited,room/'new-packets.json',check)
    require(lanes==latest and settings==new_settings and
            [row['codec_name'] for row in lanes]==['mpeg1video','mp2'],
            'Prepared Umineko opening stream topology changed')
    changed_video_packet(packets,new_packets,witness['audio_packets'])
    old=frame_rows(decoder,stock,room/'old-frames.txt',check)
    new=frame_rows(decoder,edited,room/'new-frames.txt',check)
    require(len(old)==len(new)==witness['decoded_frames'] and
            all(a[:-1]==b[:-1] for a,b in zip(old,new,strict=True)) and
            [i for i,(a,b) in enumerate(zip(old,new,strict=True)) if a!=b]==[witness['frame']],
            'Prepared Umineko opening changed clocks or the wrong decoded picture')


def certified_copy_ranges(facts):
    """Return large immutable loops across the exact native MPEG stock bytes."""
    ranges=[]
    stop=0
    for first,end in [*facts['physical_picture_ranges'],(facts['size'],facts['size'])]:
        if first-stop>=BLOCK:
            ranges.append((stop,stop,first-stop))
        stop=end
    return tuple(ranges)


def admit_movies(plan,outputs,originals,extras,checkpoint,*,profile):
    chosen=selections(plan,extras,lambda:profile)
    if not chosen:
        return extras
    facts=media_facts()
    certificate=[]
    with ExitStack() as handles:
        tools=tuple(handles.enter_context(trusted_tool(TOOLS_ENV[name],TOOLS[name],checkpoint))
                    for name in ('ffmpeg.exe','ffprobe.exe'))
        for name,upload in chosen.items():
            witness=facts[name]
            expected={'size':witness['size'],'sha256':witness['source_sha256']}
            matches=[row for row in outputs if row['name']==name]
            require(len(matches)==1 and all(matches[0].get(field)==value for field,value in expected.items()),
                    'Prepared Umineko opening conflicts with a normal native export','conflict')
            stock,edited=Path(originals[name]),Path(upload['source'])
            require(disk_usage(edited.parent).free>=LOCAL_LOG_BUDGET,
                    'Insufficient storage for bounded Umineko movie verification','limit')
            open_original=handles.enter_context(open_readonly(stock.parent,stock.name,
                                                prevent_changes=True,writable_parents=True))
            open_prepared=handles.enter_context(open_readonly(edited.parent,edited.name,
                                                prevent_changes=True,writable_parents=True))
            require(hash_stream(open_original,witness['size'],checkpoint)==expected,
                    'Original Umineko opening changed after capture','source_changed')
            uploaded={'size':upload['size'],'sha256':upload['sha256']}
            require(hash_stream(open_prepared,witness['size'],checkpoint)==uploaded,
                    'Prepared Umineko opening changed after upload','upload_changed')
            with TemporaryDirectory(dir=edited.parent,prefix='sn-umineko-verify-') as folder:
                verify_media(open_original,open_prepared,stock,edited,witness,Path(folder),tools,checkpoint)
            certificate.append((matches[0],uploaded|{'path':edited,'copy_ranges':certified_copy_ranges(witness)}))
    for output,patch in certificate:
        output.update(patch)
    return [row for row in extras if row['path'] not in {item['path'] for item in chosen.values()}]
