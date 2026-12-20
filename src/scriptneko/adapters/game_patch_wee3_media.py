# SPDX-License-Identifier: GPL-3.0-only
"""Compose exact WEE3 prepared sources into already declared native delta rows."""
from contextlib import ExitStack

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PREFIX = 'WEE3 HD/WEE3_Data/StreamingAssets/'
BUNDLE = PREFIX + 'videos'
STOCK = {
    BUNDLE:(256005459,'23192b24186c227a3fd667b1551b59a7b169d2cf9d09376466d09e2711962320'),
    PREFIX+'op.mp4':(72729937,'1c6b95f588f6088dc486f0542504e1dca1cd1e60ae76986ce65c8438b0c6436b'),
    PREFIX+'ed.mp4':(165873413,'665a710feab7f3d9896d1a30ab38a38cba130ff6d6fb4bc5535781ab31b44f32'),
}
LIMIT = 256*1024**2


def wee3_movie_uploads(plan, candidates):
    eligible = {r['path'] for r in plan['files'] if r['name']==r['path']
                and STOCK.get(r['path'])==(r['size'],r['sha256'])}
    if eligible != STOCK.keys():
        return {}
    selected = {r['path']:r for r in candidates if r['path'] in eligible}
    if selected and (BUNDLE not in selected or any(not 0<r['size']<=LIMIT for r in selected.values())):
        raise GameAssetError('invalid', 'Prepared WEE3 movies need the exact native videos bundle and valid file sizes')
    if any(p!=BUNDLE and row['size']!=STOCK[p][0] for p,row in selected.items()):
        raise GameAssetError('invalid', 'Prepared WEE3 loose MP4 must retain its declared native byte length')
    return selected


def admit_wee3_media(runtime, plan, outputs, originals, extras, checkpoint):
    selected = wee3_movie_uploads(plan,extras)
    if not selected:
        return extras
    planned = {row['name']:row for row in outputs if row['name'] in selected}
    if planned.keys()!=selected.keys() or any(STOCK[name]!=(row['size'],row['sha256']) for name,row in planned.items()):
        raise GameAssetError('conflict','Prepared WEE3 movies would replace another native edit')
    with ExitStack() as stack:
        verified = {}
        for name,item in selected.items():
            upload = item['source']
            stream = stack.enter_context(open_readonly(upload.parent,upload.name,prevent_changes=True,writable_parents=True))
            if hash_stream(stream,LIMIT,checkpoint=checkpoint)!={key:item[key] for key in ('size','sha256')}:
                raise GameAssetError('upload_changed','Prepared WEE3 movie data changed after upload')
            stream.seek(0)
            verified[name] = stream
        stock = originals[BUNDLE]
        handle = stack.enter_context(open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True))
        if hash_stream(handle,LIMIT,checkpoint=checkpoint)!={'size':STOCK[BUNDLE][0],'sha256':STOCK[BUNDLE][1]}:
            raise GameAssetError('source_changed','The captured WEE3 videos original changed')
        handle.seek(0)
        fallback = {path:(selected[path]['sha256'] if path in selected else pin)
                    for path,(_,pin) in STOCK.items() if path!=BUNDLE}
        with runtime.plugins.operation('vn_unity_container',invocation=_scope()) as context:
            codec = context.archive_codecs['vn_unity_container:wee3-hd-movie-baseline']
            codec.verify_prepared_bundle(handle,verified[BUNDLE],fallback,checkpoint)
    for name,row in planned.items():
        item = selected[name]
        row.update(path=item['source'],size=item['size'],sha256=item['sha256'])
    return [row for row in extras if row['path'] not in selected]
