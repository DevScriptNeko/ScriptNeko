# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock-relative patch transport for the Chapter 4 Unity texture groups."""

from contextlib import ExitStack
from dataclasses import replace
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryFile
from types import SimpleNamespace

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext


GROUPS = {
    'HigurashiEp04_Data/resources.assets': (),
    'HigurashiEp04_Data/sharedassets0.assets': ('HigurashiEp04_Data/sharedassets0.assets.resS',),
}
STOCK = {
    'HigurashiEp04_Data/resources.assets': (20253420,'127060252632da447bd87b0865144a59b233a65548298b1177ba362c8aef9a32'),
    'HigurashiEp04_Data/sharedassets0.assets': (13145896,'3f0c8675bcc6bce45695bded1a0d37369cc410399b561c285376ff57b0c2a744'),
    'HigurashiEp04_Data/sharedassets0.assets.resS': (86012744,'aba8339e7b8043a2fbe8dec65ecc1fdc2e2a486259877d18c57c0a839a5cce91'),
}
PROFILES = {f'profile_higurashi_stock_comments:stock-526490-{locale}-compiled-v1':locale for locale in ('en','ja')}
CAP = 256 * 2**20


def selected(profile, item):
    if item['name']!=item['path'] or profile.get('version')!='1.0.0' or item['name'] not in STOCK:
        return None
    locale=PROFILES.get(profile.get('profile_id'))
    if locale is None:
        return None
    require(profile.get('source_locales')==[locale],'invalid_profile')
    asset=next(name for name,sidecars in GROUPS.items() if item['name'] in (name,*sidecars))
    return locale,asset


def digest(stream):
    length=stream.seek(0,2)
    stream.seek(0)
    return length,file_digest(stream,'sha256').hexdigest()


def project(codec, sources, member):
    result=BytesIO()
    codec.project(sources,member,result)
    return result.getvalue()


def ordered_changes(codec, stock, revised, before, after, checkpoint):
    require(len(before.members)==len(after.members),'output_changed')
    inline,streamed,hits=[],[],{}
    for original,updated in zip(before.members,after.members,strict=True):
        checkpoint()
        a,b=original.state,updated.state
        require((original.key,original.name,original.size)==(updated.key,updated.name,updated.size)
                and a.object_key==b.object_key and a.prefix==b.prefix and a.tail==b.tail and a.pixel_file==b.pixel_file
                and a.layout==replace(b.layout,stream_offset=a.layout.stream_offset),'output_changed')
        old,new=(project(codec,store,member) for store,member in ((stock,original),(revised,updated)))
        if old==new:
            continue
        key=original.key
        if b.layout.stream_path:
            streamed.append((b.pixel_offset,key,new))
        else:
            inline.append((key,new))
        hits[key]={'pixel_length':b.layout.byte_count,'family':key.split('/',1)[0],
                   'relocated_sidecar':bool(b.layout.stream_path),'projected_sha256':sha256(new).hexdigest()}
    changes=inline+[(key,data) for _,key,data in sorted(streamed)]
    return {key:BytesIO(data) for key,data in changes},hits


def pixel_donor_ranges(stock,revised,before,after):
    count=before.layout.byte_count
    require(count==after.layout.byte_count and after.pixel_offset>=stock.seek(0,2),'output_changed')
    source,target=before.pixel_offset,after.pixel_offset
    result=[]
    for start in range(0,count,delta.BLOCK):
        size=min(delta.BLOCK,count-start)
        a,b=source+start,target+start
        if exact(stock,a,size)!=exact(revised,b,size):
            continue
        if result and result[-1][1]+result[-1][2]==b:
            left,right,preserved=result.pop()
            result.append((left,right,preserved+size))
        else:
            result.append((a,b,size))
    return result


def validate(codec,stock,revised,config,context,scratch,checkpoint):
    before=codec.inspect(stock,config,context=context)
    after=codec.inspect(revised,config,context=context)
    changes,hits=ordered_changes(codec,stock,revised,before,after,checkpoint)
    require(changes,'output_changed')
    with ExitStack() as stack:
        fresh={name:stack.enter_context(TemporaryFile(dir=scratch)) for name in stock}
        codec.rebuild(stock,before,changes,fresh,config,context=context)
        require({name:digest(stream) for name,stream in fresh.items()}=={
            name:digest(stream) for name,stream in revised.items()
        },'output_changed')
    native=before.state.asset_index.state
    copies={}
    for name in stock:
        header=native.data_offset if name==config['asset_file'] else 0
        copies[name]=[(header,header,stock[name].seek(0,2)-header)]
    for key in hits:
        a,b=before.member(key).state,after.member(key).state
        copies[a.pixel_file].extend(pixel_donor_ranges(stock[a.pixel_file],revised[b.pixel_file],a,b))
    return {name:sorted(values,key=lambda row:row[1]) for name,values in copies.items()},hits


def checked_open(stack,path):
    require(isinstance(path,Path) and path.is_absolute(),'invalid_outputs')
    return stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))


def capture(scope,originals,outputs,scratch,checkpoint):
    from plugins.vn_higurashi4_unity.native import VARIANT, StockTextures

    locale,asset=scope
    sidecar=GROUPS[asset]
    members=(asset,*sidecar)
    context=NativePackageContext(locale,'pl')
    config={'variant':VARIANT,'asset_file':asset,'resource_files':sidecar}
    try:
        with ExitStack() as stack:
            old={name:checked_open(stack,originals[name]) for name in members}
            new={name:checked_open(stack,outputs[name]['path']) for name in members}
            require({name:digest(stream) for name,stream in old.items()}=={name:STOCK[name] for name in members},'source_changed')
            for name,stream in new.items():
                expected=outputs[name]
                require(STOCK[name][0]<=expected['size']<=CAP
                        and digest(stream)==(expected['size'],expected['sha256']),'output_changed')
            codec=StockTextures(SimpleNamespace(check=checkpoint))
            copies,_=validate(codec,old,new,config,context,scratch,checkpoint)
    except (FormatError,GameAssetError,KeyError) as error:
        raise PatchError('output_changed') from error
    return copies


def write(scope,item,original,target,destination,originals,outputs,scratch,checkpoint,cache):
    name=item['name']
    before,after=item['original'],item['output']
    size,pin=STOCK[name]
    require(before=={'size':size,'sha256':pin} and size<after['size']<=CAP,'invalid_outputs')
    if scope not in cache:
        cache[scope]=capture(scope,originals,outputs,scratch,checkpoint)
    result=encode(original,target,destination,size,after['size'],cache[scope][name],checkpoint)
    require(result['literal_bytes']==0 and result['original_sha256']==pin
            and result['output_sha256']==after['sha256'],'output_changed')
    return result
