# SPDX-License-Identifier: GPL-3.0-only
"""Admit exactly the proved closed VP8 intervals in the stock DR2 Common WAD."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from shutil import disk_usage
from struct import Struct,pack_into
from tempfile import TemporaryDirectory

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta_dr2_movie as transport
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import FormatError,GameAssetError

from .game_patch_cinderella_compact import checked_copy
from .game_patch_root_letter_wmv import trace,trusted_tool


PREFIX = 'scriptneko-dr2-ivf'
HEADER = Struct('<4sHH4sHH4I')
PACKET = Struct('<IQ')
SHAPE = (b'DKIF',0,32,b'VP80',960,544)
PROVIDER = 'vn_agar'
CONFIG = {'variant':'agar-1.1-relative-v1','name_encoding':'utf-8'}
NATIVE_CODECS = {
    transport.ICNS.member:'vn_agar:dr2-direct-icns',
    transport.UI.member:'vn_agar:dr2-localization-common-literals',
}
UI_CONFIG_SHA = 'ed576acdbd9b00cc7b93900ddaed9776ec7faa3083e3db88c9141b9dbd4e5d4a'


def require(condition,message,code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


@dataclass(frozen=True)
class Frame:
    offset: int
    stamp: int
    key: bool
    payload: bytes


def frames(raw,count,timebase):
    require(type(raw) is bytes and len(raw)>=HEADER.size,'IVF header is truncated')
    header = HEADER.unpack_from(raw)
    require(header[:6]==SHAPE and header[6:]==(*reversed(timebase),count,0),
            'IVF codec, clock or frame geometry differs from the exact DR2 movie')
    position = HEADER.size
    result = []
    for number in range(count):
        require(position+PACKET.size<=len(raw),'IVF frame header is truncated')
        size,stamp = PACKET.unpack_from(raw,position)
        stop = position+PACKET.size+size
        require(3<=size<=transport.FRAME_LIMIT and stop<=len(raw) and stamp==number,
                'IVF frame size or exact timestamp differs')
        payload = raw[position+PACKET.size:stop]
        tag = int.from_bytes(payload[:3],'little')
        key = not bool(tag&1)
        require(tag&16,'IVF contains a non-visible VP8 packet')
        if key:
            require(size>=10 and payload[3:6]==b'\x9d\x01\x2a'
                    and int.from_bytes(payload[6:8],'little')&0x3fff==960
                    and int.from_bytes(payload[8:10],'little')&0x3fff==544,'Invalid VP8 keyframe geometry')
        result.append(Frame(position,stamp,key,payload))
        position = stop
    require(position==len(raw) and result[0].key,'IVF has trailing bytes or lacks its initial keyframe')
    return tuple(result)


def splice(original,donor,name,movie):
    require(sha256(original).hexdigest()==movie['sha256'],'The captured stock IVF member differs','lineage')
    start,stop = movie['interval']
    count = movie['frames']
    first,last = movie['clip_byte_interval']
    old = frames(original,count,movie['timebase'])
    supplied = frames(donor,stop-start,movie['timebase'])
    require(old[start].key and not any(row.key for row in old[start+1:stop])
            and (stop==count or old[stop].key)
            and old[start].offset==first and (len(original) if stop==count else old[stop].offset)==last,
            'Selected movie range is not the exact closed stock group','lineage')
    require(supplied[0].key and not any(row.key for row in supplied[1:]),
            'Prepared movie must contain one closed VP8 group')
    originals = {row.payload for row in old}
    require(all(row.payload not in originals for row in supplied),'Prepared donor repeats unmodified stock video packets')
    changed = b''.join(PACKET.pack(len(row.payload),old[start+index].stamp)+row.payload
                       for index,row in enumerate(supplied))
    output = original[:first]+changed+original[last:]
    fresh = frames(output,count,movie['timebase'])
    require(tuple(row.key for row in old)==tuple(row.key for row in fresh),'Prepared IVF keyframe schedule changed')
    return output,transport.MovieSlice(name,len(changed),sha256(changed).hexdigest())


def decoded(tool,path,log,check,expected):
    args = ('-v','error','-xerror','-err_detect','explode','-nostdin','-protocol_whitelist','file',
            '-threads','1','-f','ivf','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough',
            '-pix_fmt','yuv420p','-c:v','rawvideo','-threads','1','-f','framemd5','pipe:1')
    rows = []
    for line in trace(tool,args,log,check).splitlines():
        if line[:1].isdigit():
            row = tuple(value.strip() for value in line.split(b','))
            require(len(row)==6 and row[4]==b'783360','IVF decode returned a different frame shape')
            rows.append(row)
    require(len(rows)==expected,'The exact DR2 IVF decoded frame count changed')
    return rows


def picks(plan,extras,profile_lookup):
    matches = [row for row in extras if row['path'].split('/',1)[0].casefold()==PREFIX]
    if not matches:
        return {},None
    data = transport.catalogue()
    paths = {f'{PREFIX}/{name}':name for name in data['movies']}
    require(all(row['path'] in paths for row in matches) and len({row['path'] for row in matches})==len(matches),
            'Choose unique exact prepared DR2 movie paths','conflict')
    require(all(HEADER.size+PACKET.size+3<=row['size']<=HEADER.size+transport.DONOR_LIMIT for row in matches)
            and sum(row['size'] for row in matches)<=transport.TOTAL_DONORS,
            'Prepared DR2 interval donors exceed the bounded patch budget','limit')
    profile = profile_lookup()
    require((profile['profile_id'],profile['version'])==transport.PROFILE,
            'Prepared DR2 movies require the exact English 1.5 profile','lineage')
    stock = {'size':data['stock_size'],'sha256':data['stock_sha256']}
    require([{key:item[key] for key in stock} for item in plan['files']
             if item['path']==item['name']==transport.ARCHIVE]==[stock],
            'Prepared DR2 movies require the exact stock Common WAD','lineage')
    return {paths[row['path']]:row for row in matches},data


def selections(plan,extras,profile_lookup):
    selected,_ = picks(plan,extras,profile_lookup)
    return {row['path'] for row in selected.values()}


def check_members(index,data):
    require(index.state.signature.hex()==data['stock_directory_sha256'] and len(index.members)==23_871,
            'The captured Common WAD index is not the proved DR2 edition','lineage')
    for movie in data['movies'].values():
        for carrier in (movie,movie['audio']):
            member = index.member(carrier['key'])
            require((member.name,member.size,member.state.offset)==(carrier['member'],carrier['extent'],carrier['offset']),
                    'A DR2 movie or audio carrier moved outside its exact stock extent','lineage')
        require(index.member(movie['key']).state.field_position==movie['field_offset'],
                'A DR2 movie index field no longer matches stock','lineage')


def members(codec,source,index,selected,room):
    keys = tuple(selected)
    paths = {key:room/key for key in keys}
    codec.read_members(source,index,keys,lambda key:paths[key].open('xb'),CONFIG)
    return paths


def fetch(codec,source,index,key):
    raw = BytesIO()
    codec.read_member(source,index,key,raw,CONFIG)
    return raw.getvalue()


def stock_native_config(profile,asset):
    sources = [source for source in profile['sources'] if source['name']==transport.ARCHIVE]
    qualified = [rule for source in sources for rule in source['rules'] if rule['pattern']==asset.member]
    require(len(qualified)==1,'The exact DR2 mixed native rule is not enrolled','lineage')
    reference = qualified[0]['codec']
    require((reference['codec_id'],reference['version'])==(NATIVE_CODECS[asset.member],'1.0.0'),
            'The DR2 Common export used a different native format binding','lineage')
    configuration = reference['config']
    if asset==transport.UI:
        canonical = json.dumps(configuration,sort_keys=True,separators=(',',':')).encode()
        require(sha256(canonical).hexdigest()==UI_CONFIG_SHA,'DR2 English localization slot rules changed','lineage')
    else:
        require(configuration=={'member':asset.member,'representation':'ic10'},
                'The DR2 ICNS scope or editable representation changed','lineage')
    return reference['codec_id'],configuration


def check_native_append(plugin,profile,asset,before,after):
    identity,config = stock_native_config(profile,asset)
    require(sha256(before).hexdigest()==asset.sha256 and before!=after,
            'A DR2 Common UI or icon original differs, or the purported edit is identical','lineage')
    try:
        if asset==transport.UI:
            format = plugin.formats[identity]
            stock,edited = (format.parse(payload,config) for payload in (before,after))
            changes = {base.key:target.source for base,target in zip(stock.units,edited.units,strict=True)
                       if base.source!=target.source}
            rebuilt = format.render(stock,changes,config)
        else:
            codec = plugin.image_codecs[identity]
            stock,edited = (codec.decode(payload,config) for payload in (before,after))
            frame, = edited.frames
            rebuilt = codec.encode(stock,{frame.frame_id:frame.png},config)
    except (ValueError,FormatError) as error:
        raise GameAssetError('output_changed','A coedited Common file failed exact native reconstruction') from error
    require(rebuilt==after,'A coedited Common file changes bytes beyond its admitted editor output','output_changed')


def certified_export(plugin,profile,codec,source,index,exported,metadata,data,check):
    snapshot = codec.inspect(exported,CONFIG)
    require(len(snapshot.members)==len(index.members),'Common WAD directory membership changed','output_changed')
    expected_metadata = bytearray(index.state.metadata)
    eligible = {asset.key:asset for asset in transport.COMMON_ASSETS}
    offset = data['stock_size']
    native_parts = []
    for before,after in zip(index.members,snapshot.members,strict=True):
        require((before.key,before.name)==(after.key,after.name),'Common WAD member lineage changed','output_changed')
        if (before.size,before.state)==(after.size,after.state):
            continue
        asset = eligible.get(before.key)
        require(asset is not None and (before.name,before.size,before.state.offset,before.state.field_position)==(
                asset.member,asset.size,asset.offset,asset.field)
                and after.state.offset==offset and after.state.field_position==asset.field
                and 1<=after.size<=transport.NATIVE_LIMIT,
                'Common WAD has an undeclared or differently relocated native edit','conflict')
        old_raw,new_raw = fetch(codec,source,index,before.key),fetch(codec,exported,snapshot,after.key)
        check_native_append(plugin,profile,asset,old_raw,new_raw)
        native_parts.append(transport.NativeSlice(asset,len(new_raw),sha256(new_raw).hexdigest()))
        pack_into('<QQ',expected_metadata,asset.field,after.size,offset-data['metadata_size'])
        offset += after.size
    require(len(native_parts) in (0,len(transport.COMMON_ASSETS))
            and offset==snapshot.state.source_size==metadata['size'] and expected_metadata==snapshot.state.metadata,
            'Mixed Common WAD requires both exact UI and ICNS outputs in native append order','conflict')
    if native_parts:
        require(tuple(item.asset for item in native_parts)==transport.COMMON_ASSETS,
                'The two Common WAD native edits are not in their exact append order','conflict')
    source.seek(data['metadata_size'])
    exported.seek(data['metadata_size'])
    remaining = data['stock_size']-data['metadata_size']
    while remaining:
        check()
        amount = min(remaining,4*1024**2)
        original = source.read(amount)
        require(len(original)==amount and exported.read(amount)==original,
                'Common WAD original physical payload was modified instead of appended','output_changed')
        remaining -= amount
    exported.seek(0)
    require(hash_stream(exported,metadata['size'],check)==metadata,
            'The exact authorized native Common export changed','source_changed')
    return snapshot,tuple(native_parts)


def prepare_members(room,codec,source,index,movies,selection,tool,check):
    files = room/'native'
    files.mkdir()
    audio = {movie['audio']['key']:movie['audio']['sha256'] for movie in movies.values()}
    paths = members(codec,source,index,(*audio,*(movies[name]['key'] for name in selection)),files)
    for key,pin in audio.items():
        with paths[key].open('rb') as sample:
            require(hash_stream(sample,transport.DONOR_LIMIT,check)['sha256']==pin,
                    'A captured stock Ogg audio member differs','lineage')
    replacements,spans,pins = {},[],dict(audio)
    for name in sorted(selection,key=lambda file:movies[file]['offset']):
        check()
        extra,movie = selection[name],movies[name]
        stock_clip = paths[movie['key']]
        folder = room/name
        folder.mkdir()
        capture = folder/'donor.ivf'
        expected = {key:extra[key] for key in ('size','sha256')}
        checked_copy(extra['source'],capture,expected,HEADER.size+transport.DONOR_LIMIT,check,code='upload_changed')
        prepared,span = splice(stock_clip.read_bytes(),capture.read_bytes(),name,movie)
        revised = folder/'patched.ivf'
        revised.write_bytes(prepared)
        old,new = (decoded(tool,clip,folder/log,check,movie['frames']) for clip,log in (
            (stock_clip,'old.md5'),(revised,'new.md5')))
        require(all(before[:5]==after[:5] for before,after in zip(old,new,strict=True)),
                'A prepared DR2 movie changes decoded frame clocks')
        different = {index for index,(before,after) in enumerate(zip(old,new,strict=True)) if before!=after}
        require(different and different<=set(range(*movie['interval'])),
                'Decoded movie changes outside its prepared closed interval')
        replacements[movie['key']] = revised
        pins[movie['key']] = sha256(prepared).hexdigest()
        spans.append(span)
        stock_clip.unlink()
        capture.unlink()
    return replacements,tuple(spans),pins


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check):
    selection,data = picks(plan,extras,lambda:profile)
    if not selection:
        yield outputs,extras
        return
    native, = (row for row in outputs if row['name']==transport.ARCHIVE)
    stock = {'size':data['stock_size'],'sha256':data['stock_sha256']}
    require(transport.ARCHIVE in originals and stock['size']<=native['size']<=stock['size']+2*transport.NATIVE_LIMIT,
            'Prepared DR2 movies need their captured Common WAD and a bounded append export','conflict')
    required = stock['size']+sum(data['movies'][name]['extent']+row['size'] for name,row in selection.items())*3
    required += 2*(native['size']-stock['size'])
    require(disk_usage(scratch).free>=required,'Insufficient prepared DR2 scratch space','limit')
    original = Path(originals[transport.ARCHIVE])
    with TemporaryDirectory(dir=scratch,prefix='sn-dr2-movie-stock-') as directory,ExitStack() as stack:
        room = Path(directory)
        tool = stack.enter_context(trusted_tool(('SCRIPTNEKO_DR2_FFMPEG',data['source_ffmpeg_sha256']),check))
        plugin = stack.enter_context(runtime.plugins.operation(PROVIDER,invocation=_scope()))
        codec = plugin.archive_codecs[PROVIDER+':wad']
        source = stack.enter_context(open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True))
        delivered = Path(native['path'])
        exported = stack.enter_context(open_readonly(delivered.parent,delivered.name,prevent_changes=True,writable_parents=True))
        require(hash_stream(source,stock['size'],check)==stock,'Stock Common WAD changed after capture','source_changed')
        source.seek(0)
        index = codec.inspect(source,CONFIG)
        movies = data['movies']
        check_members(index,data)
        export_pin = {key:native[key] for key in stock}
        native_index,native_parts = certified_export(plugin,profile,codec,source,index,exported,export_pin,data,check)
        prepared,spans,pins = prepare_members(room,codec,source,index,movies,selection,tool,check)
        replacements = {key:stack.enter_context(path.open('rb')) for key,path in prepared.items()}
        output = room/transport.ARCHIVE
        with output.open('xb') as result:
            codec.rebuild(exported,native_index,replacements,result,CONFIG)
        with output.open('rb') as result:
            fresh = codec.inspect(result,CONFIG)
            require(len(fresh.members)==len(native_index.members) and all(
                (before.key,before.name)==(after.key,after.name)
                and (before.key in prepared or (before.size,before.state)==(after.size,after.state))
                for before,after in zip(native_index.members,fresh.members,strict=True)),
                'Rebuilt DR2 Common WAD changes other native member identities')
            readback = room/'verified'
            readback.mkdir()
            pins.update({part.asset.key:part.sha256 for part in native_parts})
            paths = members(codec,result,fresh,pins,readback)
            for key,pin in pins.items():
                with paths[key].open('rb') as sample:
                    require(hash_stream(sample,transport.DONOR_LIMIT*2,check)['sha256']==pin,
                            'Prepared DR2 picture or original companion audio failed native readback')
            result.seek(0)
            metadata = hash_stream(result,required,check)
        consumed = {row['path'] for row in selection.values()}
        content = transport.Content(native_parts,spans)
        yield ([dict(row,path=output,**metadata,dr2_movie_slice=content) if row['name']==transport.ARCHIVE else row for row in outputs],
               [row for row in extras if row['path'] not in consumed])


@contextmanager
def prepare_after(earlier,wrapper,runtime,profile,plan,outputs,originals,extras,scratch,check):
    with earlier(wrapper,runtime,profile,plan,outputs,originals,extras,scratch,check) as (base,remaining):
        with prepare(runtime,profile,plan,base,originals,remaining,scratch,check) as result:
            yield result
