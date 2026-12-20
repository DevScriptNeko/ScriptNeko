# SPDX-License-Identifier: GPL-3.0-only
"""Canonical stock-relative patch transport for the checked LOOPERS English scope."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from tempfile import TemporaryFile

from plugins.vn_luca.cz import CzImageCodec
from plugins.vn_luca.loopers_pak import IMAGE_CONFIG, LoopersPak
from plugins.vn_luca.loopers_titles_story import LoopersPublishedTitlesStory
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import NativePackageContext


IDENTITY = ('profile_loopers:windows-1811500-en-manual-background-alpha-v7', '1.6.0')
MANUAL, LEAF = 'files/image/MANUAL.PAK', 'cz1-indexed8-tag248/manual_BG'
SCRIPT, PARAM = 'files/SCRIPT.PAK', 'files/PARAM.PAK'
SOURCE_SHA = 'dd77d959cadaca135e2057b452e6498dff44735b1e624dab6227f911616554b8'
PINS = {
    MANUAL: {'size': 9093120, 'sha256': '6a8b84dbfd06f2fd27bf9186fede0f6c9cb22f846331e48e0eeebcc18e83e166'},
    SCRIPT: {'size': 1371864, 'sha256': 'b3e95c2ddb46a0d8d26651a83c18eb36151285f59559e4fa75105c5737b3cf58'},
    PARAM: {'size': 28372, 'sha256': '31be9d8053a195ae6105245072f4647704cb5bdd6933fd75447f60c3a38b5550'},
}


def require(value):
    if not value:
        raise PatchError('invalid_outputs')


def manual(original, target, alpha):
    native = LoopersPak()
    before, after = (native.inspect(stream, IMAGE_CONFIG) for stream in (original,target))
    require([(row.key,row.name) for row in before.members] == [(row.key,row.name) for row in after.members])
    selected, = (row for row in before.members if row.name == LEAF)
    raws = []
    for stream,index in ((original,before),(target,after)):
        output = BytesIO()
        native.read_member(stream,index,selected.key,output,IMAGE_CONFIG)
        raws.append(output.getvalue())
    codec = alpha.LoopersManualBackgroundAlpha()
    initial = codec.decode(raws[0],alpha.CONFIG)
    final = CzImageCodec().decode(raws[1],alpha.NATIVE)
    frame, = final.frames
    require(codec.encode(initial,{frame.frame_id:frame.png},alpha.CONFIG) == raws[1] and raws[0] != raws[1])
    with TemporaryFile() as computed:
        native.rebuild(original,before,{selected.key:BytesIO(raws[1])},computed,IMAGE_CONFIG)
        same(computed,target)


def same(left,right):
    left.seek(0)
    right.seek(0)
    while True:
        data = left.read(1024**2)
        require(data == right.read(1024**2))
        if not data:
            return


def project(story, input_files, variant, context):
    index = story.inspect(input_files,variant,context=context)
    contents = {}

    @contextmanager
    def store(key):
        body = BytesIO()
        yield body
        contents[key] = body.getvalue()

    story.read_members(input_files,index,tuple(row.key for row in index.members),store,variant,context=context)
    return index,contents


def script(original,target,param):
    require(param is not None)
    with open_readonly(param.parent,param.name,prevent_changes=True,writable_parents=True) as input_file:
        raw = input_file.read(PINS[PARAM]['size']+1)
    require(len(raw)==PINS[PARAM]['size'] and sha256(raw).hexdigest()==PINS[PARAM]['sha256'])
    variant = {'variant':LoopersPublishedTitlesStory.variant}
    context = NativePackageContext('en','pl')
    story = LoopersPublishedTitlesStory()
    before = {SCRIPT:original,PARAM:BytesIO(raw)}
    after = {SCRIPT:target,PARAM:BytesIO(raw)}
    index,source = project(story,before,variant,context)
    final,edited = project(story,after,variant,context)
    require([(row.key,row.name) for row in index.members] == [(row.key,row.name) for row in final.members])
    require(source.keys() == edited.keys())
    codec,config = story.document_codec()
    replacements = {}
    for key,body in edited.items():
        if body == source[key]:
            continue
        initial,changed = (codec.parse(data,config) for data in (source[key],body))
        changes = {a.key:b.source for a,b in zip(initial.units,changed.units,strict=True) if a.source != b.source}
        require(changes and codec.render(initial,changes,config)==body)
        replacements[key] = BytesIO(body)
    require(replacements)
    with TemporaryFile() as computed,TemporaryFile() as parameter_out:
        story.rebuild(before,index,replacements,{SCRIPT:computed,PARAM:parameter_out},variant,context=context)
        same(computed,target)
        same(parameter_out,BytesIO(raw))


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version')) != IDENTITY or item['name'] not in (MANUAL,SCRIPT):
        return False
    sources = json.dumps(profile['sources'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    require(sha256(sources).hexdigest()==SOURCE_SHA)
    return True


def write(item,original,target,destination,parameter,checkpoint,alpha=None):
    if alpha is None:
        from plugins.vn_luca import manual_background_alpha as alpha
    name = item['name']
    require(name in (MANUAL,SCRIPT) and item['path']==name and item['original']==PINS[name])
    if name == MANUAL:
        manual(original,target,alpha)
    else:
        script(original,target,parameter)
    size,output = item['original']['size'],item['output']['size']
    copies = [(at,at,BLOCK) for at in range(0,min(size,output)-BLOCK+1,BLOCK)
              if exact(original,at,BLOCK)==exact(target,at,BLOCK)]
    return encode(original,target,destination,size,output,copies,checkpoint)
