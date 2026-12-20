# SPDX-License-Identifier: GPL-3.0-only
"""Validate exact regional-profile native PAK outputs before emitting C/X."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO

from plugins.vn_luca.archive import HASH_VARIANT, LucaPakCodec
from plugins.vn_luca.summer_variable import CONFIG as TEXT_CONFIG, SummerVariableStory
from plugins.vn_summer_rb_locale_stills.locale_stills import PARTS as PARTS_VARIANT, SummerLocaleStillsArchive
from scriptneko.game_patches import delta_shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext


PROFILE = ('profile_summer_pockets_rb_cinema:steam-regional-prepared-credits-22108909','1.11.0')
SCRIPT, PARAM, PARTS = 'files/SCRIPT.PAK','files/PARAM.PAK','files/image/PARTS.PAK'
PINS = {
    SCRIPT:(15_728_908,'09b4feaac95fd304cc3c618c69909e455e16d4c011f87d382cc4d23812b655e5'),
    PARAM:(347_256,'6fdcec347f2031afff3bcf0cec1d698f6c612ee63431cb34f0c431a8d7e3c7e4'),
    PARTS:(20_314_112,'9bb7c83cffde8556b6f20da49bce3ae82e66912fcd3e571fa1c1b6cbbec941ca'),
}
LIMITS = {SCRIPT:32*1024**2,PARTS:64*1024**2}
ARCHIVE = {'variant':HASH_VARIANT,'name_encoding':'utf-8'}
ART = {'variant':PARTS_VARIANT}
CONTEXT = NativePackageContext('en','und')


def require(value,code='invalid_outputs'):
    if not value:
        raise PatchError(code)


def claims(profile, name, path):
    return ((profile.get('profile_id'),profile.get('version'))==PROFILE
            and name==path and name in LIMITS)


def stock(stream,name):
    extent,expected = PINS[name]
    stream.seek(0)
    raw = stream.read(extent+1)
    require(len(raw)==extent and sha256(raw).hexdigest()==expected,'source_changed')
    return raw


def correspondence(codec, config, source, target):
    old,new = (codec.inspect(BytesIO(raw),config) for raw in (source,target))
    require((old.state.flags,old.state.block_size)==(new.state.flags,new.state.block_size),'output_changed')
    require(len(old.members)==len(new.members),'output_changed')
    copy_ranges,changed = [],{}
    for before,after in zip(old.members,new.members,strict=True):
        require((before.key,before.name,before.state.ordinal,before.state.native_id)==
                (after.key,after.name,after.state.ordinal,after.state.native_id),'output_changed')
        start,offset = before.state.offset,after.state.offset
        original = source[start:start+before.size]
        edited = target[offset:offset+after.size]
        if original!=edited:
            changed[before.key] = edited
        elif before.size:
            copy_ranges.append((start,offset,before.size))
    require(bool(changed) and bool(copy_ranges),'output_changed')
    return old,changed,tuple(sorted(copy_ranges,key=lambda row:row[1]))


def project(codec,streams,index,keys):
    result = {}

    @contextmanager
    def collect(key):
        destination = BytesIO()
        yield destination
        result[key] = destination.getvalue()

    codec.read_members(streams,index,keys,collect,TEXT_CONFIG,context=CONTEXT)
    return result


def validate_story(source,target,param,changed):
    package = SummerVariableStory()
    before,after = ({SCRIPT:BytesIO(raw),PARAM:BytesIO(param)} for raw in (source,target))
    old,new = (package.inspect(streams,TEXT_CONFIG,context=CONTEXT) for streams in (before,after))
    require([r.key for r in old.members]==[r.key for r in new.members],'output_changed')
    keys = tuple(row.key for row in old.members if row.key in changed)
    require(bool(keys),'output_changed')
    original,edited = (project(package,streams,index,keys) for streams,index in ((before,old),(after,new)))
    replacements = {}
    for key in keys:
        if original[key]==edited[key]:
            continue
        a,b = (package.dialogue.parse(body,TEXT_CONFIG) for body in (original[key],edited[key]))
        require(len(a.units)==len(b.units),'output_changed')
        changes = {}
        for left,right in zip(a.units,b.units,strict=True):
            require((left.key,left.speaker)==(right.key,right.speaker),'output_changed')
            if left.source!=right.source:
                changes[left.key] = right.source
        require(bool(changes),'output_changed')
        replacement = package.dialogue.render(a,changes,TEXT_CONFIG)
        require(replacement==edited[key],'output_changed')
        replacements[key] = BytesIO(replacement)
    require(bool(replacements),'output_changed')
    rebuilt = {name:BytesIO() for name in (SCRIPT,PARAM)}
    package.rebuild(before,old,replacements,rebuilt,TEXT_CONFIG,context=CONTEXT)
    require(rebuilt[SCRIPT].getvalue()==target and rebuilt[PARAM].getvalue()==param,'output_changed')


def write(profile,name,original,target,output,*,source_facts,target_facts,param_original=None,check=lambda:None):
    require(claims(profile,name,name))
    require((source_facts['size'],source_facts['sha256'])==PINS[name])
    before = stock(original,name)
    target.seek(0)
    after = target.read(LIMITS[name]+1)
    require(0<len(after)<=LIMITS[name] and (len(after),sha256(after).hexdigest())==
            (target_facts['size'],target_facts['sha256']),'output_changed')
    check()
    try:
        if name==SCRIPT:
            require(param_original is not None)
            param = stock(param_original,PARAM)
            _,changed,copies = correspondence(LucaPakCodec(),ARCHIVE,before,after)
            validate_story(before,after,param,changed)
        else:
            require(param_original is None)
            archive = SummerLocaleStillsArchive()
            index,changed,copies = correspondence(archive,ART,before,after)
            canonical = BytesIO()
            archive.rebuild(BytesIO(before),index,{key:BytesIO(value) for key,value in changed.items()},canonical,ART)
            require(canonical.getvalue()==after,'output_changed')
    except (GameAssetError,FormatError,ValueError) as error:
        raise PatchError('output_changed') from error
    check()
    wire = delta_shifted_xor.encode(BytesIO(before),BytesIO(after),output,len(before),len(after),copies,check)
    require(wire['literal_bytes']==0 and wire['original_sha256']==source_facts['sha256']
            and wire['output_sha256']==target_facts['sha256'],'output_changed')
    return wire


def write_item(profile, item, originals, original, target, output, checkpoint, progress):
    from contextlib import nullcontext
    from pathlib import Path
    from scriptneko.game_library.paths import open_readonly

    name = item['name']
    require(claims(profile, name, item['path']))
    parameter = nullcontext()
    if name == SCRIPT:
        source = originals.get(PARAM)
        require(isinstance(source, Path) and source.is_absolute())
        parameter = open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True)
    with parameter as voice:
        receipt = write(profile, name, original, target, output, source_facts=item['original'],
                        target_facts=item['output'], param_original=voice, check=checkpoint or (lambda: None))
    if progress:
        progress(item['output']['size'])
    return receipt
