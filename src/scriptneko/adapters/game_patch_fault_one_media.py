# SPDX-License-Identifier: GPL-3.0-only
"""Join verified Fault One WebM replacements to the ordinary RPA export."""

from contextlib import ExitStack, contextmanager
from os import environ
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from . import game_patch_starnova_guard as webm
from .game_patch_cinderella_compact import checked_copy
from .game_patch_sound_drop_core import CONFIG, capture, member_pin, merge_verified, require, verify_stream


PROFILE = ('profile_fault_one_english_percent:steam-windows-en-monologue-v2','1.8.0')
PREFIX = 'scriptneko-fault-one'
DECODER_ENV = 'SCRIPTNEKO_FAULT_ONE_TRUSTED_FFMPEG'
MAX_MEMBER = 128*1024**2
SOURCE_PINS = {
    'game/9i.rpa': (137609340,'34cf8d06f3e1c67d186b2e19d58990291fd92b6eb273042f51e1ec99754a8070'),
    'game/archive.rpa': (552902115,'e7ba8b055cb125fea71eab9472e9870fcc8eb00e8e09d19faeb172b8d3cbfa88'),
    'game/archive2.rpa': (62902224,'85e86be635b0516a91a351d01be910fc395a35627b5d556a7fd3863df315f92f'),
}
MOVIES = {
    '9i/interface/saveload/load bg.webm': ('game/9i.rpa',1629197,'d6f577df1efc4b7ffe70588cf4ccac907f67e5c7a21801b1cc9deff3e11fb28c',1920,1080,241,268,'4.016666'),
    '9i/splash/aid_in_r_t.webm': ('game/9i.rpa',13517297,'303308f20fab61baf0bfc5e7c3adddca4740958fc47b9e718b53e38b579a60a4',1280,720,312,856,'12.971000'),
    '9i/interface/saveload/save bg.webm': ('game/9i.rpa',1287749,'540c811f987d8688299c7ee5eba68d5692cda04f6773a8384b7e4d09cdb681f4',1920,1080,241,268,'4.016666'),
    '9i/splash/sp_logo_reveal.webm': ('game/9i.rpa',2149126,'ed2d703699da595b4ad45a701fbdb03043f0e9f238e5329c1273ebcd48c6507d',1280,720,150,283,'5.960000'),
    'movies/fault_ms1_op.webm': ('game/archive.rpa',73514080,'659ae7d2b887efcb7f54ff6e6092116f238ae4b5d404913742b0b88bae8e0415',1280,720,2400,6484,'99.958000'),
    'movies/prelude loop.webm': ('game/archive.rpa',10023439,'26814ce3198ceb11d919d9e771a3c443d361149feb7236d4b8cbcdfce13286cb',1280,533,100,0,'4.171000'),
    'movies/prelude blood.webm': ('game/archive.rpa',45777163,'ce0a997d5684d0c8fd17ac5424b1ef0eef87d9d7082c7d34f59a2789e1b64704',1280,533,521,0,'21.730000'),
    'movies/credit_roll.webm': ('game/archive2.rpa',58661249,'3b852f669bbcdd74478002793d836db026d9b9b1ecd2d13fd3b4caab0adaf882',1280,720,1719,6577,'71.625000'),
}
UPLOADS = {PREFIX+'/'+name:name for name in MOVIES}


def selections(plan, extras):
    rows = [row for row in extras if row['path'].split('/',1)[0].casefold()==PREFIX]
    if not rows:
        return {}
    paths = {row['path'] for row in rows}
    require(len(paths)==len(rows) and paths<=UPLOADS.keys(),'Use distinct exact Fault One WebM paths','conflict')
    require(all(0<row['size']<=MAX_MEMBER for row in rows),'A prepared Fault One WebM exceeds its size bound','limit')
    captured = {row['name']:(row['size'],row['sha256']) for row in plan['files']
                if row['name']==row['path'] and row['name'] in SOURCE_PINS}
    require(captured==SOURCE_PINS,'Fault One movies require the exact three captured RPA files','lineage')
    return {UPLOADS[row['path']]:row for row in rows}


@contextmanager
def tools(check, *, decoder_env=DECODER_ENV, label='Fault One'):
    candidate = Path(environ.get(decoder_env,''))
    require(candidate.is_absolute() and candidate.name.casefold()=='ffmpeg.exe',
            f'Configure the approved {label} WebM decoder','decoder_unavailable')
    with ExitStack() as leases:
        for name,expected in webm.TOOLS.items():
            try:
                binary = leases.enter_context(open_readonly(candidate.parent,name,prevent_changes=True))
            except (OSError,ValueError) as error:
                raise GameAssetError('decoder_unavailable',f'Cannot open the approved {label} video decoder') from error
            require(hash_stream(binary,128*1024**2,check)['sha256']==expected,
                    f'Configured {label} video decoder differs from the approved tool','decoder_unavailable')
        yield candidate,candidate.with_name('ffprobe.exe')


def verify_movie(stock,prepared,name,room,check,decoders,*,catalogue=MOVIES,label='Fault One'):
    _,_,_,width,height,frames,audio,duration = catalogue[name]
    for file in (stock,prepared):
        webm.matroska(file)
    before,after = [webm.probe(file,room,decoders,check,['-show_streams','-show_format','-show_chapters'],maximum=128*1024)
                    for file in (stock,prepared)]
    header = ('format_name','start_time','duration','nb_streams','nb_programs')
    require(before['chapters']==after['chapters']==[]
            and before['format']['duration']==duration
            and webm.identity(before['format'],header)==webm.identity(after['format'],header)
            and webm.tags(before['format'])==webm.tags(after['format']),f'{label} WebM duration or metadata changed')
    allowed = ['vp8','vorbis'] if audio else ['vp8']
    require([row['codec_name'] for row in before['streams']]==[row['codec_name'] for row in after['streams']]==allowed
            and (before['streams'][0]['width'],before['streams'][0]['height'])==(width,height),
            f'{label} WebM codecs or picture dimensions differ')
    for index,(original,replacement) in enumerate(zip(before['streams'],after['streams'],strict=True)):
        base = ('index','codec_name','codec_type','time_base','start_pts','disposition')
        own = (('width','height','pix_fmt','sample_aspect_ratio','color_range','color_space','color_transfer','color_primaries')
               if index==0 else ('channels','sample_rate','channel_layout','extradata_size','extradata_hash'))
        require(webm.identity(original,base+own)==webm.identity(replacement,base+own)
                and webm.tags(original)==webm.tags(replacement),f'{label} WebM stream headers changed')
        keys = 'packet=pts,dts,duration'+(',flags,data_hash,size' if index else '')
        keys += ':packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason'
        a,b = [webm.probe(file,room,decoders,check,['-select_streams',str(index),'-show_entries',keys])['packets']
               for file in (stock,prepared)]
        require(a==b and len(a)==(audio if index else frames),f'{label} video timing or encoded audio changed')
    frame_bytes = width*height+2*((width+1)//2)*((height+1)//2)
    a,b = [webm.decoded(file,room,decoders,check,frame_bytes) for file in (stock,prepared)]
    require(len(a)==len(b)==frames and [item[0] for item in a]==[item[0] for item in b],
            f'{label} decoded frame timing changed')
    require(any(old[1]!=new[1] for old,new in zip(a,b,strict=True)), f'{label} prepared clip contains no picture changes')


def merge(room,name,native,original,selected,codec,decoders,check,*,catalogue=MOVIES,captures=SOURCE_PINS,label='Fault One'):
    stock_size,stock_sha = captures[name]
    maximum = stock_size+(len(catalogue)+1)*MAX_MEMBER
    paths = (Path(original),Path(native['path']))
    with ExitStack() as streams:
        stock,exported = (streams.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))
                          for path in paths)
        verify_stream(stock,stock_size,{'size':stock_size,'sha256':stock_sha},check,f'Captured {label} RPA changed')
        verify_stream(exported,maximum,{field:native[field] for field in ('size','sha256')},check,f'Exported {label} RPA changed')
        stock.seek(0)
        exported.seek(0)
        base,current = (codec.inspect(stream,CONFIG) for stream in (stock,exported))
        require([(row.key,row.name) for row in base.members]==[(row.key,row.name) for row in current.members],
                f'{label} native export changed its member identities','conflict')
        owners,targets = ({row.name:row for row in index.members} for index in (base,current))
        replacements = {}
        for index,(member,upload) in enumerate(selected.items()):
            require(member in owners,f'Captured {label} movie missing','lineage')
            expected = catalogue[member][1:3]
            require(member_pin(codec,stock,owners[member],check)==expected
                    and member_pin(codec,exported,targets[member],check)==expected,
                    f'The original {label} movie no longer matches the verified export','source_changed')
            original_clip,prepared_clip = room/f'original-{index}.webm',room/f'prepared-{index}.webm'
            capture(codec,stock,base,owners[member],original_clip)
            checked_copy(upload['source'],prepared_clip,{field:upload[field] for field in ('size','sha256')},
                         MAX_MEMBER,check,code='upload_changed')
            verify_movie(original_clip,prepared_clip,member,room,check,decoders,catalogue=catalogue,label=label)
            replacements[targets[member].key] = prepared_clip
            original_clip.unlink()
        carrier = room/Path(name).name
        metadata = merge_verified(codec,exported,current,replacements,carrier,check)
        require(metadata['size']<=maximum,f'{label} merged package exceeds native limits','limit')
        return dict(native,path=carrier,**metadata)


@contextmanager
def prepare_fault_one_media(runtime,profile,plan,outputs,originals,extras,scratch,check):
    selected = selections(plan,extras)
    if not selected:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version']) in (PROFILE,('profile_fault_one_english_percent:steam-windows-en-monologue-title-v3', '1.9.0'),('profile_fault_one_english_percent:steam-windows-en-native-lossless-jpeg-slots', '1.10.0'),('profile_fault_one_english_percent:steam-windows-en-lossless-jpeg-and-credits-thanks', '1.11.0')),'Select an exact Fault One English movie recipe','lineage')
    groups = {archive:{name:row for name,row in selected.items() if MOVIES[name][0]==archive} for archive in SOURCE_PINS}
    carriers = {archive for archive,entries in groups.items() if entries}
    native = [row for row in outputs if row['name'] in carriers]
    require(len(native)==len(carriers) and {row['name'] for row in native}<=originals.keys(),
            'Export every native archive used by the prepared clips','conflict')
    required = sum(row['size'] for row in native)+2*sum(row['size'] for row in selected.values())+256*1024**2
    require(disk_usage(scratch).free>=required,'Insufficient temporary space for Fault One videos','limit')
    with (TemporaryDirectory(dir=scratch,prefix='sn-fault-one-webm-') as folder,
          tools(check) as decoders, runtime.plugins.operation('vn_renpy_container',invocation=_scope()) as provider):
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        merged = {}
        for count,row in enumerate(native):
            room = Path(folder)/f'carrier-{count}'
            room.mkdir()
            name = row['name']
            merged[name] = merge(room,name,row,originals[name],groups[name],codec,decoders,check)
        yield [merged.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in UPLOADS]


@contextmanager
def prepare_fault_one_after(runtime,previous,profile,plan,outputs,originals,extras,scratch,check):
    with previous(profile,plan,outputs,originals,extras,scratch,check) as (pending,remaining):
        with prepare_fault_one_media(runtime,profile,plan,pending,originals,remaining,scratch,check) as result:
            yield result
