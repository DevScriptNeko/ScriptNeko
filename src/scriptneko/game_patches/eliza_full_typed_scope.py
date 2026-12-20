# SPDX-License-Identifier: GPL-3.0-only
"""Bind the expanded Eliza stock writer to exact full-provenance project assets."""

from dataclasses import dataclass
from hashlib import sha256

from plugins.vn_zachtronics_text import correspondence, texture, ui_lookup
from plugins.vn_zachtronics_text.eliza_visibility import ElizaVisibilityRoles
from plugins.vn_zachtronics_text.packedfont_archive import LIMIT as FONT_LIMIT
from scriptneko.game_patches import delta, eliza_frja_cumulative_stock as author
from scriptneko.game_patches.shifted_stock_delta import exact

from . import eliza_extended_stock_transport as extended


LIMITS = {texture.FORMAT:texture.MAX_BYTES,extended.FONT:FONT_LIMIT,extended.PNG:128*1024**2,
          correspondence.ID:correspondence.MAX_BYTES}
CSV_KINDS = {author.STORY:'vn_zachtronics_text:eliza-frja-cumulative-story',
             author.UI:'vn_zachtronics_text:eliza-frja-cumulative-ui'}


RESIDUAL_PROFILES = {
    ('profile_eliza_residual_combined:windows-steam-716500-en-typed-story-graphics', '1.0.0'): ('en', 1899, '62c2bdc30282218440a624c79182ec719efb34a28fdb0ef0731f5e0a33e2fcaa'),
    ('profile_eliza_residual_combined:windows-steam-716500-hu-typed-story-graphics', '1.0.0'): ('hu', 1900, '27a23c6f63710a546af885ec101538f586e56a0fd8bda6eed9807cb1fc3eefcb'),
    ('profile_eliza_residual_combined:windows-steam-716500-ru-typed-story-graphics', '1.0.0'): ('ru', 1900, '7795e73ce06782b4dd5c86c6a37ee735b427e0523447aaefb12db6f4ed80f7d0'),
    ('profile_eliza_residual_combined:windows-steam-716500-de-typed-story-graphics', '1.0.0'): ('de', 1900, '74060c87efbe2bb0438736cc2de32b3f7d55470d62abbef9f79e7f7d7a53e40b'),
    ('profile_eliza_residual_combined:windows-steam-716500-es-typed-story-graphics', '1.0.0'): ('es', 1900, '7cab0aa1f741e1bea363a7a5943af1fec45df35f0c7581b06365a344b3597a01'),
    ('profile_eliza_residual_combined:windows-steam-716500-it-typed-story-graphics', '1.0.0'): ('it', 1900, '107c60e24d88e048ef4dc74489e69ffc81951cccdd9910e198846e4adc8d4b83'),
    ('profile_eliza_residual_combined:windows-steam-716500-zh-typed-story-graphics', '1.0.0'): ('zh', 1900, '2924bc904851348dd199072b94479dd8a8e540089f267c77e0967a9516e39f77'),
    ('profile_eliza_residual_combined:windows-steam-716500-pt-typed-story-graphics', '1.0.0'): ('pt', 1900, '00c6053c3cda83d1ef3ad5099176366f9a5ab94c9639e0742522ea9dc819fbf9'),
}


@dataclass(frozen=True)
class TypedScope:
    locale: str
    codecs: dict
    stock_hashes: dict
    csv_codecs: dict | None = None


def select(profile,plan,outputs,extras):
    identity = profile.get('profile_id'), profile.get('version')
    if identity in RESIDUAL_PROFILES:
        author.require(not extras)
        return select_residual(profile,plan,outputs,RESIDUAL_PROFILES[identity])
    contract=author.profile_contract(profile)
    if contract is None or len(plan['files'])<=len(author.PINS):
        return None
    locale, definition_pin, _=contract
    definitions=profile['sources']
    author.require(not extras and len(definitions)==1900 and author.pin(definitions)==definition_pin)
    pinned={entry['name']:entry['sha256'] for entry in definitions}
    codecs={entry['name']:entry['rules'][0]['codec']['codec_id'] for entry in definitions}
    rows={row['name']:row for row in plan['files']}
    exports={row['name']:row for row in outputs}
    author.require(len(rows)==len(exports)==len(plan['files'])==len(outputs)==len(pinned)==1900
                   and pinned.keys()==rows.keys()==exports.keys())
    identity=(profile['profile_id'],profile['version'])
    expected_csv=CSV_KINDS
    if identity in author.HELD_VOICE_PROFILES:
        expected_csv={**CSV_KINDS,author.STORY:'vn_zachtronics_text:eliza-frja-cumulative-held-voice-story'}
    author.require(all(codecs[name]==codec for name,codec in expected_csv.items()))
    for name,row in rows.items():
        author.require(row['path']==name and row['sha256']==pinned[name],'source_changed')
        expected,updated=author.evidence(row),author.evidence(exports[name])
        if expected!=updated:
            if name in CSV_KINDS:
                author.algorithm(name,expected,updated)
            else:
                limit=LIMITS.get(codecs[name])
                author.require(limit is not None and 0<expected['size']<=limit and 0<updated['size']<=limit)
                extended.algorithm(codecs[name],expected['size'],updated['size'])
    return TypedScope(locale,codecs,pinned)


def select_residual(profile, plan, outputs, expected):
    locale, count, profile_pin = expected
    definitions = profile['sources']
    author.require(len(definitions)==count and author.pin(definitions)==profile_pin)
    pinned = {entry['name']:entry['sha256'] for entry in definitions}
    codecs = {entry['name']:entry['rules'][0]['codec']['codec_id'] for entry in definitions}
    originals = {row['name']:row for row in plan['files']}
    exports = {row['name']:row for row in outputs}
    author.require(len(originals)==len(exports)==len(plan['files'])==len(outputs)==len(pinned)==count
                   and pinned.keys()==originals.keys()==exports.keys())
    adapters = {author.STORY:ElizaVisibilityRoles()}
    if locale!='en':
        adapters[author.UI] = ui_lookup.ElizaUiLookup()
    csv = {}
    for entry in definitions:
        name = entry['name']
        if name in adapters:
            codec = adapters[name]
            config = entry['rules'][0]['codec']['config']
            author.require(codec.format_id==codecs[name])
            codec.validate_config(config)
            csv[name] = codec, config
    author.require(csv.keys()==adapters.keys())
    scope = TypedScope(locale,codecs,pinned,csv)
    for name,row in originals.items():
        author.require(row['path']==name and row['sha256']==pinned[name],'source_changed')
        algorithm(scope,name,author.evidence(row),author.evidence(exports[name]))
    return scope


def algorithm(scope,name,original,after):
    author.require(name in scope.codecs and original['sha256']==scope.stock_hashes[name],'source_changed')
    if original==after:
        return delta.ALGORITHM
    if name in (scope.csv_codecs if scope.csv_codecs is not None else CSV_KINDS):
        return author.algorithm(name,original,after)
    codec=scope.codecs[name]
    limit=LIMITS.get(codec)
    author.require(limit is not None and 0<original['size']<=limit and 0<after['size']<=limit)
    return extended.algorithm(codec,original['size'],after['size'])


def dialects(scope,plan,outputs):
    return {algorithm(scope,row['name'],author.evidence(row),author.evidence(outputs[row['name']]))
            for row in plan['files'] if author.evidence(row)!=author.evidence(outputs[row['name']])}


def write(scope,item,original,target,destination,checkpoint):
    name=item['name']
    old,new=item['original'],item['output']
    author.require(name==item['path'] and algorithm(scope,name,old,new)==item['payload']['algorithm'] and old!=new)
    if name in (scope.csv_codecs if scope.csv_codecs is not None else CSV_KINDS):
        codec = None if scope.csv_codecs is None else scope.csv_codecs[name]
        return author.write(item,original,target,destination,scope.locale,checkpoint,csv_codec=codec)
    author.require(original.seek(0,2)==old['size'] and target.seek(0,2)==new['size'])
    before,after=exact(original,0,old['size']),exact(target,0,new['size'])
    author.require(sha256(before).hexdigest()==old['sha256'],'source_changed')
    author.require(sha256(after).hexdigest()==new['sha256'],'output_changed')
    return extended.write(scope.codecs[name],before,after,destination,checkpoint)
