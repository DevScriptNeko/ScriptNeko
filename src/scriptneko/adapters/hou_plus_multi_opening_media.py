# SPDX-License-Identifier: GPL-3.0-only
"""Admit prepared local Hou+ MP4 edits only in qualified closed GOPs."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import hou_plus_multi_opening_policy as policy

from .bustafellows_priority_mp4_guard import avc_nal_kinds
from .game_patch_tokyo_babel_mpeg import checked_copy, trusted_tools
from .hou_plus_opening_media import decoded, layout, require


def selections(plan,extras,profile_lookup):
    selected = {}
    authored = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    for entry in extras:
        prefix,_,clip = entry['path'].partition('/')
        if prefix.casefold()!=policy.FOLDER:
            continue
        require(prefix==policy.FOLDER and clip in policy.MOVIES and clip not in selected,
                'Unknown or repeated Hou+ multi-GOP MP4')
        movie = policy.MOVIES[clip]
        profile = profile_lookup()
        name = policy.MOVIE_DIR+clip
        source = authored.get(name,{})
        require((profile['profile_id'],profile['version']) in policy.eligible(movie.locale)
                and (source.get('size'),source.get('sha256'))==(movie.size,movie.sha256)
                and any(row['name']==name and row['archive']['codec_id']=='vn_mgscript:loose'
                        for row in profile['sources']),
                'Select the matching Hou+ multi-GOP profile and exact stock MP4','lineage')
        require(entry['size']==movie.size,'Prepared Hou+ multi-GOP MP4 size must equal stock','limit')
        selected[clip] = entry
    return selected


def ordered(tracks):
    return sorted((lo,hi,track,index) for track,samples in tracks.items()
                  for index,(lo,hi) in enumerate(samples))


def structural(before,after,movie,checkpoint):
    require(len(before)==len(after)==movie.size,'Hou+ multi-GOP MP4 size differs from stock')
    base,target = memoryview(before),memoryview(after)
    try:
        media,protected,old,sync = layout(base)
        new_media,new_protected,new,new_sync = layout(target)
    except (KeyError,ValueError) as error:
        raise GameAssetError('invalid','Invalid Hou+ multi-GOP MP4 sample layout') from error
    require(media==new_media and protected==new_protected and sync==new_sync,
            'Prepared Hou+ multi-GOP MP4 changed immutable metadata or clocks')
    require(len(old[b'vide'])==len(new[b'vide'])==movie.video_samples
            and len(old[b'soun'])==len(new[b'soun'])==4080,
            'Prepared Hou+ multi-GOP MP4 changed native sample counts')
    sync_pairs = set(zip(sync,sync[1:]))
    require(all((start,stop) in sync_pairs for start,stop in movie.groups),
            'Prepared Hou+ edit has an unqualified GOP boundary')
    qualified = {index:(start,stop) for start,stop in movie.groups for index in range(start,stop)}
    cursor = 0
    for position,length in movie.ranges:
        require(base[cursor:position]==target[cursor:position],'Prepared Hou+ MP4 changed unapproved bytes')
        cursor = position+length
    require(base[cursor:]==target[cursor:],'Prepared Hou+ MP4 changed unapproved bytes')

    first=next_position=media[0]
    modified = False
    for previous,reencoded in zip(ordered(old),ordered(new),strict=True):
        checkpoint()
        lo,hi,track,index = previous
        new_lo,new_hi,new_track,new_index = reencoded
        require((track,index)==(new_track,new_index) and first<=lo and next_position<=new_lo
                and base[first:lo]==target[next_position:new_lo],
                'Prepared Hou+ multi-GOP MP4 changed media interleaving or padding')
        old_sample,new_sample = base[lo:hi],target[new_lo:new_hi]
        group = qualified.get(index) if track==b'vide' else None
        if group and old_sample!=new_sample:
            start,stop = group
            marker = 5 if index==start else 1
            allowed = {6,12} if index==stop-1 else {6}
            try:
                require(marker in avc_nal_kinds(old_sample)
                        and avc_nal_kinds(new_sample)-allowed=={marker},
                        'Prepared Hou+ AVC edit changed a native GOP dependency')
            except ValueError as error:
                raise GameAssetError('invalid','Malformed prepared Hou+ AVC access unit') from error
            modified = True
        else:
            require(old_sample==new_sample,'Prepared Hou+ edit changed protected audio or pictures')
        first,next_position=hi,new_hi
    require(modified and base[first:media[1]]==target[next_position:media[1]],
            'Prepared Hou+ edit has no changes or modified padding')


def compare_decoded(before,after,movie):
    require(len(before)==len(after)==movie.video_samples and [row[:-1] for row in before]==[row[:-1] for row in after],
            'Prepared Hou+ edit changed decoded picture clocks or layout')
    covered = {index for start,stop in movie.groups for index in range(start,stop)}
    changed = {index for index,(left,right) in enumerate(zip(before,after,strict=True)) if left!=right}
    require(changed and changed<=covered,'Prepared Hou+ edit changed protected decoded pictures or no pixels')


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,checkpoint):
    selected = selections(plan,extras,lambda:profile)
    if not selected:
        yield outputs,extras
        return
    updates = {}
    native = {row['name']:row for row in outputs}
    with TemporaryDirectory(dir=scratch,prefix='sn-hou-plus-multi-opening-') as folder, trusted_tools(checkpoint) as (decoder,_):
        room = Path(folder)
        for clip,upload in selected.items():
            movie = policy.MOVIES[clip]
            name = policy.MOVIE_DIR+clip
            baseline = native.get(name,{})
            require((baseline.get('sha256'),baseline.get('size'))==(movie.sha256,movie.size),
                    'Prepared Hou+ multi-GOP MP4 would overwrite a native edit','conflict')
            stock,path = room/'stock.mp4',room/'prepared.mp4'
            evidence = {key:upload[key] for key in ('size','sha256')}
            checked_copy(originals[name],stock,{'size':movie.size,'sha256':movie.sha256},movie.size,checkpoint,
                         code='source_changed')
            checked_copy(upload['source'],path,evidence,movie.size,checkpoint,code='upload_changed')
            with open_readonly(room,stock.name,prevent_changes=True) as a,open_readonly(
                    room,path.name,prevent_changes=True) as b:
                structural(a.read(movie.size),b.read(movie.size),movie,checkpoint)
                prior = decoded(decoder,stock,room/'stock.frames',checkpoint,movie.dimensions,movie.video_samples)
                rendered = decoded(decoder,path,room/'prepared.frames',checkpoint,movie.dimensions,movie.video_samples)
            compare_decoded(prior,rendered,movie)
            updates[name] = {**baseline,**evidence,'path':path}
        consumed = {row['path'] for row in selected.values()}
        yield [updates.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]


@contextmanager
def after(previous,profile,plan,originals,scratch,checkpoint):
    with previous as (outputs,extras),prepare(profile,plan,outputs,originals,extras,scratch,checkpoint) as result:
        yield result
