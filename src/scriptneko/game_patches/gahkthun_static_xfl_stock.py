# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative C/X for the cumulative Gahkthun static XFL recipe alone."""

from fnmatch import fnmatchcase
import json
from pathlib import Path

from plugins.vn_liar_plain import lwg,wcg,wcg_4096,xfl
from plugins.vn_liar_plain.gahkthun_nameplate_speakers import ExactNameplateSpeakerGsc
from plugins.vn_liar_plain.transition_mask import GahkthunTransitionMask
from scriptneko.sdk import FormatError,GameAssetError

from scriptneko.game_patches import gahkthun_transition_mask_wire as masks
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.ward26_stock import prefix_and_suffix


PROFILE = ('profile_gahkthun_localization:windows-steam-458380-cumulative-english-static','1.7.0')
SCOPE = json.loads(Path(__file__).with_name('gahkthun_static_xfl_scope.json').read_bytes())
PSD_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-cumulative-english-static-psd', '1.8.0')
PSD_ID = 'vn_liar_plain:gahkthun-psd-first-layer'
PSD_RULE = {'pattern': '9999.psd', 'kind': 'image',
            'codec': {'codec_id': PSD_ID, 'version': '1.0.0', 'config': {'variant': 'gahkthun-rgb-psd-v1-first-layer'}}}
PSD_SCOPE = {name: row | {'rules': [*row['rules'], PSD_RULE]} if name in ('grpo_cu.xfl', 'grpo_ef.xfl') else row
             for name, row in SCOPE.items()}
MAX_APPEND = 256*1024**2
CODECS = {wcg.ID:wcg.LiarWcg,lwg.ID:lwg.LiarLwg,
          wcg_4096.LiarWcg4096.codec_id:wcg_4096.LiarWcg4096,
          GahkthunTransitionMask.codec_id:GahkthunTransitionMask}


def require(condition, code='invalid_outputs'):
    if not condition:
        raise PatchError(code)


def validate_plan(profile, plan, extras):
    identity = (profile.get('profile_id'), profile.get('version'))
    scope = {PROFILE: SCOPE, PSD_PROFILE: PSD_SCOPE}.get(identity)
    if scope is None:
        return None
    files = plan['files']
    require(not extras and bool(files))
    require(len({row['name'] for row in files})==len(files),'source_changed')
    for row in files:
        name = row['name']
        require(name==row['path'] and name in scope,'source_changed')
        known = scope[name]
        require((row['size'],row['sha256'])==(known['size'],known['sha256']),'source_changed')
    return scope


def selected_rule(scope, name):
    rules = [row for row in scope['rules'] if fnmatchcase(name,row['pattern'])
             and not any(fnmatchcase(name,pattern) for pattern in row.get('excludes',[]))]
    require(len(rules)==1)
    return rules[0]['codec']


def verify_edit(rule, before, after):
    require(before!=after)
    config,codec_id = rule['config'],rule['codec_id']
    if codec_id==ExactNameplateSpeakerGsc.format_id:
        codec = ExactNameplateSpeakerGsc()
        old,new = codec.parse(before,config),codec.parse(after,config)
        require([(row.key,row.speaker) for row in old.units]==[(row.key,row.speaker) for row in new.units])
        edits = {b.key:b.source for a,b in zip(old.units,new.units,strict=True) if a.source!=b.source}
        require(bool(edits) and codec.render(old,edits,config)==after)
    elif codec_id==GahkthunTransitionMask.codec_id:
        masks.valid_mask_rebuild(before,after)
    elif codec_id in (wcg.ID,wcg_4096.LiarWcg4096.codec_id):
        codec = CODECS[codec_id]()
        codec.validate_config(config)
        width,height,old,hints = codec._unpack(before)
        new_width,new_height,new,new_hints = codec._unpack(after)
        require((width,height,hints)==(new_width,new_height,new_hints) and before[:16]==after[:16] and old!=new)
        require(codec._pack(width,height,new,hints,magic=before[:8])==after)
    elif codec_id==PSD_ID:
        from plugins.vn_liar_plain.psd_first_layer_codec import FRAME, GahkthunPsdFirstLayer
        codec = GahkthunPsdFirstLayer()
        stock, updated = codec.decode(before, config), codec.decode(after, config)
        require(stock.frames[0].png != updated.frames[0].png)
        require(codec.encode(stock, {FRAME: updated.frames[0].png}, config) == after)
    else:
        require(codec_id==lwg.ID)
        codec = CODECS[codec_id]()
        old,new = codec.decode(before,config),codec.decode(after,config)
        require([row.frame_id for row in old.frames]==[row.frame_id for row in new.frames])
        edits = {b.frame_id:b.png for a,b in zip(old.frames,new.frames,strict=True) if a.png!=b.png}
        require(bool(edits) and codec.encode(old,edits,config)==after)


def ranges(original,target,old,new,scope,checkpoint):
    require(len(old.state.metadata)==len(new.state.metadata))
    copy,append = [],[]
    cursor = 0
    for a,b in zip(old.members,new.members,strict=True):
        require((a.key,a.name,a.state.record)==(b.key,b.name,b.state.record))
        if (a.state.position,a.size)==(b.state.position,b.size):
            continue
        checkpoint()
        require(old.state.length<=b.state.position)
        rule = selected_rule(scope,a.name)
        before = xfl.read(original,a.state.position,a.size)
        after = xfl.read(target,b.state.position,b.size)
        verify_edit(rule,before,after)
        field = a.state.record+32
        copy.append((cursor,cursor,field-cursor))
        cursor = field+8
        common,tail = prefix_and_suffix(before,after)
        anchors = []
        if common:
            anchors.append((a.state.position,b.state.position,common))
        if tail:
            anchors.append((a.state.position+a.size-tail,b.state.position+b.size-tail,tail))
        append.append((b.state.position,b.size,anchors))
    copy.append((cursor,cursor,old.state.length-cursor))
    end = old.state.length
    require(bool(append))
    for offset,length,anchors in sorted(append):
        require(offset==end)
        end += length
        copy.extend(anchors)
    require(end==new.state.length)
    return tuple(copy)


def write(item, original, target, sink, checkpoint, *, scopes=SCOPE):
    name = item['name']
    scope = scopes[name]
    stock,size = scope['size'],item['output']['size']
    require(item['path']==name and item['original']=={'size':stock,'sha256':scope['sha256']},'source_changed')
    require(stock<size<=stock+MAX_APPEND)
    archive = xfl.LiarXfl()
    try:
        old,new = (archive.inspect(stream,xfl.CONFIG) for stream in (original,target))
        require(old.state.length==stock and new.state.length==size
                and len(old.members)==len(new.members))
        copies = ranges(original,target,old,new,scope,checkpoint)
    except (FormatError,GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    built = encode(original,target,sink,stock,size,copies,checkpoint)
    require(built['original_sha256']==scope['sha256'],'source_changed')
    require(built['output_sha256']==item['output']['sha256'] and built['literal_bytes']==0,'output_changed')
    return built
