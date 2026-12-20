# SPDX-License-Identifier: GPL-3.0-only
"""Private prepared WebM transport for the exact Distant English archive."""

from contextlib import ExitStack,contextmanager
import json
from pathlib import Path
from shutil import disk_usage

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly

from .game_patch_cinderella_compact import checked_copy
from .game_patch_fault_one_media import tools
from .game_patch_sound_drop_core import capture,member_pin,merge_verified,require,verify_stream
from . import game_patch_sound_drop_guard as traces
from . import game_patch_webm as webm
from .distant_copy_packets import extents as packet_extents

PROFILE=('profile_distant_memorajo_combined:base-default-lang-ui-webp-v3','1.3.0')
SOURCE='game/archive.rpa'
PIN={'size':820598915,'sha256':'6130dc8d735b08892edaa88811dc0ec29ec0e35ed05a1d17e139fbea685e25f1'}
CONFIG={'variant':'rpa-3.0-python2-single-segment-v1'}
PREFIX='scriptneko-distant'
DECODER_ENV='SCRIPTNEKO_DISTANT_TRUSTED_FFMPEG'
MOVIES=json.loads(Path(__file__).with_name('distant_en_webm_catalogue.json').read_bytes())
REVIEWED_ROUTES={f'{PREFIX}/{name}':name for name in MOVIES}
PREPARED_ROUTES={f'{PREFIX}/prepared/{name}':name for name in MOVIES}
ROUTES=REVIEWED_ROUTES|PREPARED_ROUTES
MAX_MOVIE=185*1024**2
MAX_ARCHIVE=PIN['size']+MAX_MOVIE*len(MOVIES)


def select(plan,extras):
    owning=[item for item in extras if item['path'].split('/',1)[0].casefold()==PREFIX]
    if not owning:
        return {}
    require(len({item['path'] for item in owning})==len(owning) and all(item['path'] in ROUTES for item in owning),
            'Choose reviewed distinct Distant English movie names','conflict')
    files=[row for row in plan['files'] if row['name']==row['path']==SOURCE]
    require(len(files)==1 and all(files[0][name]==value for name,value in PIN.items()),
            'Capture the exact stock Distant English archive','lineage')
    require(all(0<row['size']<=MAX_MOVIE for row in owning),'Prepared Distant movie exceeds its bound','limit')
    selected={ROUTES[row['path']]:row for row in owning}
    require(len(selected)==len(owning),'Supply only one prepared file for each Distant movie','conflict')
    return selected


def _frames(path,room,binary,check):
    raw=traces.capture(binary,('-nostdin','-v','error','-xerror','-err_detect','explode','-copyts',
        '-protocol_whitelist','file','-f','matroska','-threads','4','-i',path,'-map','0:v:0',
        '-fps_mode','passthrough','-enc_time_base:v','1/1000','-c:v','rawvideo','-threads:v','1',
        '-f','framehash','-hash','sha256','-'),room,check,maximum=2*1024**2)
    require(b'#tb 0: 1/1000' in raw and b'#dimensions 0: 1280x720' in raw,'Movie geometry or clocks changed')
    return [tuple(x.strip() for x in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]


def _tracks(before,after,facts):
    require(len(before['streams'])==len(after['streams'])==2 and
            [row['codec_name'] for row in before['streams']]==['vp9',facts['audio_codec']],
            'Unexpected Distant video or audio codec')
    for i,(a,b) in enumerate(zip(before['streams'],after['streams'],strict=True)):
        keys=('index','codec_type','codec_name','time_base','r_frame_rate','start_pts','disposition')
        keys+=('width','height','pix_fmt','sample_aspect_ratio','color_range','color_space','color_primaries',
               'color_transfer','profile') if i==0 else ('channels','sample_rate','channel_layout','extradata_size','extradata_hash')
        require(traces.identity(a,keys)==traces.identity(b,keys),'Distant movie track properties changed')
        tags=lambda row:{key.casefold():value for key,value in row.get('tags',{}).items()
                         if key.casefold() not in ('encoder','duration')}
        require(tags(a)==tags(b),'Distant track metadata changed')
    require(before.get('chapters')==after.get('chapters')==[] and
        traces.identity(before['format'],('format_name','duration','start_time'))==
        traces.identity(after['format'],('format_name','duration','start_time')),'Distant native duration or chapters changed')


def _container(path):
    with path.open('rb') as source:
        header,segment=webm.elements(source,0,path.stat().st_size,2)
        require((header.key,segment.key)==(webm.EBML,webm.SEGMENT),'Expected one finite WebM segment')
        metadata=webm.fields(source,header,{0x4286,0x42F7,0x42F2,0x42F3,0x4282,0x4287,0x4285})
        require(webm.raw(source,metadata[0x4282],4)==b'webm','Expected the native WebM document type')
        info,tracks,cluster=0x1549A966,0x1654AE6B,0x1F43B675
        allowed={0x114D9B74,info,tracks,cluster,0x1C53BB6B,0x1254C367,0xEC}
        counts={}
        for item in webm.elements(source,segment.data_start,segment.end,10000):
            require(item.key in allowed,'Unexpected attachments, chapters or WebM segment element')
            counts[item.key]=counts.get(item.key,0)+1
        require(counts.get(info)==counts.get(tracks)==1 and counts.get(cluster,0)>0,
                'Missing or repeated WebM movie metadata')


def validate(original,candidate,member,room,binaries,check):
    reference=MOVIES[member]
    for path in (original,candidate):
        _container(path)
    both=[traces.probe(path,room,binaries,check,('-show_format','-show_streams','-show_chapters'),
             maximum=128*1024) for path in (original,candidate)]
    _tracks(*both,reference)
    keys='packet=pts,dts,duration,flags,data_hash,size:packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason'
    for selector,count in (('a:0',reference['exact_audio_packets']),('v:0',reference['frames'])):
        old,new=[traces.probe(path,room,binaries,check,('-select_streams',selector,'-show_entries',keys),
                 maximum=8*1024**2)['packets'] for path in (original,candidate)]
        require(len(old)==len(new)==count,'Distant movie native packet count changed')
        if selector=='a:0':
            require(old==new,'Distant stock audio or timing changed')
        else:
            start=reference['authorized_packet_gop_start']
            end=reference['authorized_packet_gop_end']
            for ordinal,(a,b) in enumerate(zip(old,new,strict=True)):
                if start<=ordinal<end:
                    fields=('pts','dts','duration','flags','side_data_list')
                    require(traces.identity(a,fields)==traces.identity(b,fields),'Distant native video clocks changed')
                else:
                    require(a==b,'Distant edited compressed bytes outside the reviewed group')
    a,b=(_frames(path,room,binaries[0],check) for path in (original,candidate))
    require(len(a)==len(b)==reference['frames'] and all(x[:-1]==y[:-1] for x,y in zip(a,b,strict=True)),
            'Distant decoded frame clocks or count changed')
    require([i for i,(before,after) in enumerate(zip(a,b,strict=True)) if before[-1]!=after[-1]]
            ==[reference['edited_frame']],'Distant decoded pixels changed outside the reviewed witness')


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check):
    chosen=select(plan,extras)
    if not chosen:
        yield outputs,extras
        return
    require((canonical_profile_id(profile['profile_id']),profile['version'])==PROFILE,'Select the exact Distant English recipe','lineage')
    eligible=[row for row in outputs if row['name']==SOURCE]
    require(len(eligible)==1 and SOURCE in originals,'Missing captured native Distant carrier','lineage')
    source,=eligible
    require(PIN['size']<=source['size']<=MAX_ARCHIVE,'Distant media carrier exceeds supported size','limit')
    required=source['size']+2*sum(item['size'] for item in chosen.values())+MAX_MOVIE
    require(disk_usage(scratch).free>=required,'Insufficient native Distant media workspace','limit')
    from tempfile import TemporaryDirectory
    paths=(Path(originals[SOURCE]),Path(source['path']))
    with (ExitStack() as handles, TemporaryDirectory(dir=scratch,prefix='sn-distant-en-media-') as tmp,
          tools(check,decoder_env=DECODER_ENV,label='Distant') as binaries,
          runtime.plugins.operation('vn_renpy_container',invocation=_scope()) as provider):
        stock,export=(handles.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,
                writable_parents=True)) for path in paths)
        verify_stream(stock,PIN['size'],PIN,check,'Captured stock archive changed')
        verify_stream(export,MAX_ARCHIVE,{key:source[key] for key in ('size','sha256')},check,'Native export changed')
        codec=provider.archive_codecs['vn_renpy_container:rpa3-py2']
        a,b=(codec.inspect(stream,CONFIG) for stream in (stock,export))
        orig={member.name:member for member in a.members}
        revised={member.name:member for member in b.members}
        require(orig.keys()==revised.keys() and all(orig[name].key==revised[name].key for name in orig),
                'Distant archive member identities changed')
        replacements, family_extents={}, {}
        room=Path(tmp)
        for index,(name,row) in enumerate(chosen.items()):
            before,after=(room/f'{index}-{kind}.webm' for kind in ('stock','prepared'))
            require(name in orig and name in revised,'Captured native archive lacks a reviewed movie','lineage')
            expected=(MOVIES[name]['source_bytes'],MOVIES[name]['source_sha256'])
            require(member_pin(codec,stock,orig[name],check)==member_pin(codec,export,revised[name],check)==expected,
                    'Distant archive movie already differs from verified baseline')
            capture(codec,stock,a,orig[name],before)
            checked_copy(row['source'],after,{key:row[key] for key in ('size','sha256')},MAX_MOVIE,
                         check,code='upload_changed')
            if row['path'] in PREPARED_ROUTES:
                from . import distant_prepared_flexible as flexible
                flexible.verify(before,after,name,room,binaries,check)
                facts=flexible.packet_rule(name)
            else:
                validate(before,after,name,room,binaries,check)
                facts=MOVIES[name]
            replacements[revised[name].key]=after
            family_extents[name]=packet_extents(before,after,facts,room,binaries,check)
        target=room/'native.rpa'
        metadata=merge_verified(codec,export,b,replacements,target,check)
        require(metadata['size']<=MAX_ARCHIVE,'Updated Distant native archive exceeds supported size','limit')
        with target.open("rb") as merged:
            new={member.name:member for member in codec.inspect(merged,CONFIG).members}
            prefix=PIN["size"]-34
            require(codec.copy(stock,34,prefix)==codec.copy(merged,34,prefix),"Distant stock archive body changed before exact delta")
        copies=[(34,34,prefix)]
        for name, ranges in family_extents.items():
            old_at, new_at = orig[name].state.offset, new[name].state.offset
            require(new_at>=PIN["size"],"Distant edited film is outside native append")
            copies.extend((old_at+a,new_at+b,n) for a,b,n in ranges)
        approved=tuple(sorted(copies,key=lambda row:row[1]))
        yield [dict(row,path=target,stock_exact_extents=approved,**metadata) if row['name']==SOURCE else row for row in outputs],[
               row for row in extras if row['path'] not in ROUTES]


@contextmanager
def prepare_before(previous,runtime,profile,plan,outputs,originals,extras,scratch,check):
    with prepare(runtime,profile,plan,outputs,originals,extras,scratch,check) as ready:
        native,remaining=ready
        with previous(runtime,profile,plan,native,originals,remaining,scratch,check) as output:
            yield output
