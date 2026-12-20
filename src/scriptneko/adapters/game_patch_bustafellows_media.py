# SPDX-License-Identifier: GPL-3.0-only
"""Bind separately prepared BUSTAFELLOWS carriers to the frozen native work."""
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from . import bustafellows_priority_mp4_route as mp4


def match_bustafellows_movies(plan,extras):
    stock={row['path']:(row['size'],row['sha256']) for row in plan['files'] if row['name']==row['path']}
    matched={}
    for row in extras:
        policy=STOCK.get(row['path'])
        if not policy or stock.get(row['path'])!=policy[:2]:
            continue
        if row['path']==mp4.NAME and row['size']!=mp4.STOCK[0]:
            raise GameAssetError('invalid','Prepared BUSTAFELLOWS MP4 carrier must retain its exact size')
        if not 0<row['size']<=policy[0]+64*1024**2:
            raise GameAssetError('limit','The prepared BUSTAFELLOWS archive exceeds the native size bound')
        matched[row['path']]=row
    return matched


def admit_bustafellows_movie(runtime,plan,outputs,originals,extras,checkpoint,*,profile=None):
    candidates=match_bustafellows_movies(plan,extras)
    if not candidates:
        return extras
    identity=(profile['profile_id'],profile['version']) if profile else None
    declarations={row['name']:row.get('archive',{}).get('codec_id') for row in profile['sources']} if profile else {}
    accepted=[]
    for name,candidate in candidates.items():
        size,checksum,expanded=STOCK[name]
        if name==mp4.NAME:
            mp4.authorize(profile,declarations.get(name))
        elif identity in (EXPANDED_PROFILE, SPRITE_CAST_PROFILE, mp4.PROFILE):
            codec_id=expanded
            if declarations.get(name)!=codec_id:
                raise GameAssetError('lineage','Prepared BUSTAFELLOWS carrier has no matching frozen codec')
        elif name==MOVIE and (profile is None or declarations.get(name)==LEGACY_CODEC):
            codec_id=LEGACY_CODEC
        else:
            raise GameAssetError('lineage','Prepared BUSTAFELLOWS background requires its matching frozen recipe')
        matches=[item for item in outputs if item['name']==name]
        if len(matches)!=1 or (matches[0]['size'],matches[0]['sha256'])!=(size,checksum):
            raise GameAssetError('conflict','A prepared BUSTAFELLOWS archive would overwrite a native edit')
        stock,upload=originals[name],candidate['source']
        if name==mp4.NAME:
            ranges=mp4.accept(stock,upload,candidate,checkpoint)
            accepted.append((matches[0],upload,candidate,{'bustafellows_stock_exact_extents':ranges}))
            continue
        with (open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as original,
              open_readonly(upload.parent,upload.name,prevent_changes=True,writable_parents=True) as edited):
            if hash_stream(original,size,checkpoint=checkpoint)!={'size':size,'sha256':checksum}:
                raise GameAssetError('source_changed','The captured BUSTAFELLOWS archive changed')
            if hash_stream(edited,size+64*1024**2,checkpoint=checkpoint)!={key:candidate[key] for key in ('size','sha256')}:
                raise GameAssetError('upload_changed','The prepared BUSTAFELLOWS archive changed after upload')
            original.seek(0)
            edited.seek(0)
            with runtime.plugins.operation('vn_unity_container',invocation=_scope()) as context:
                _,ranges=context.archive_codecs[codec_id].verify_prepared_bundle(original,edited,checkpoint,include_copy_ranges=True)
        accepted.append((matches[0],upload,candidate,{'copy_ranges':ranges}))
    for output,upload,row,ranges in accepted:
        output.update(path=upload,sha256=row['sha256'],size=row['size'],**ranges)
    return [row for row in extras if row['path'] not in candidates]


MOVIE='BUSTAFELLOWS_Data/StreamingAssets/movie'
LEGACY_CODEC='vn_unity_container:bustafellows-movie-baseline'
EXPANDED_PROFILE=('profile_bustafellows_localization:windows-1494470-en-news-two-media-v4', '1.4.0')
SPRITE_CAST_PROFILE=('profile_bustafellows_localization:windows-1494470-en-cast-sprites-and-media-v6', '1.6.0')
STOCK={
    mp4.NAME:(*mp4.STOCK,mp4.CODEC),
    'BUSTAFELLOWS_Data/StreamingAssets/movie':(1078766049, 'd613695f83fa71b64468af9460cc7db67ab7e49439dc12e234db933df5eacf82', 'vn_unity_container:bustafellows-movie-29'),
    'BUSTAFELLOWS_Data/StreamingAssets/bgmov':(98191546, '14f5614b48e0bb891bd9e979abf25f7ed5ef75e4764c971db792901eb460fe4c', 'vn_unity_container:bustafellows-bgmov'),
}
