# SPDX-License-Identifier: GPL-3.0-only
"""Checked source bounds for the separate Dal Segno opening-title option."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.dal_segno_prepared import (MOVIES, PREFIX, LIMIT, SCOPE, compare_streams,
    decoded_frames, require, stock, structure)
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import tables, trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('vn_dal_segno_base_crm:en-native-prepared-mpeg-title-windows', '1.7.0')
SCOPE_PATH = Path(__file__).with_name('dal_segno_title_scope.json')
SCOPE_PIN = '32da73f0fd33ca6d9f5432700a034908a9b620334d349621a6e5e893b51ce4b2'
SCOPE_RAW = SCOPE_PATH.read_bytes()
if sha256(SCOPE_RAW).hexdigest() != SCOPE_PIN:
    raise ValueError('Dal Segno optional open-GOP source map changed')
OPEN = json.loads(SCOPE_RAW)
if set(OPEN) != set(SCOPE):
    raise ValueError('Dal Segno optional title map must refer to the same exact movie carriers')


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def make_scope(name):
    base = SCOPE[name]
    title = OPEN[name]
    before = title['first']
    if (stock(base) != {'size':title['size'],'sha256':title['stock_sha256']}
            or base['first_frame']+7>=before or title['stop']!=before+20
            or title['dependent_b']!=[before,before+1,before+18,before+19]
            or title['reencoded']!=list(range(before+2,before+18))):
        raise ValueError('Dal Segno optional title slots differ from qualified picture dependency map')
    if not all(p+width<=q for (p,width),(q,_) in zip(title['ranges'],title['ranges'][1:])):
        raise ValueError('Dal Segno optional title ranges overlap')
    ranges = sorted([*base['ranges'],*title['ranges']])
    if not all(p+width<=q for (p,width),(q,_) in zip(ranges,ranges[1:])):
        raise ValueError('Dal Segno title and legacy picture ranges overlap')
    return {**base, 'ranges':ranges, 'headers':[*base['headers'],*title['headers']],
            'allowed_frames':frozenset((*range(base['first_frame'],base['first_frame']+7),
                                        *title['reencoded'],*title['dependent_b']))}


TITLE_SCOPE = {name:make_scope(name) for name in OPEN}


def selected(plan, files, profile):
    claims = {}
    captured = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    for item in files:
        if not item['path'].startswith(PREFIX):
            continue
        name = item['path'][len(PREFIX):]
        require(matches(profile) and name in TITLE_SCOPE and name not in claims,
                'Prepared MPEG must belong to the exact Dal Segno title-window profile')
        movie = TITLE_SCOPE[name]
        baseline = captured.get(MOVIES+name,{})
        require(item['size']==movie['size'] and all(baseline.get(k)==v for k,v in stock(movie).items()),
                'Prepared MPEG size or captured stock does not match the installed Dal Segno title window')
        claims[name]=item
    return claims


def compare_decoded(first, second, movie):
    a_header, before = first
    b_header, after = second
    require(a_header == b_header and [row[:-1] for row in before]==[row[:-1] for row in after],
            'Prepared Dal Segno MPEG changed decoded timing')
    altered = tuple(i for i,(a,b) in enumerate(zip(before,after,strict=True)) if a!=b)
    require(altered and set(altered)<=movie['allowed_frames'],
            'Prepared Dal Segno MPEG changed pixels outside its allowed pictures')
    return altered


def validate(before, after, record, target, scratch, checkpoint):
    with (open_readonly(before.parent,before.name,prevent_changes=True,writable_parents=True) as baseline,
          open_readonly(after.parent,after.name,prevent_changes=True,writable_parents=True) as prepared):
        require(hash_stream(baseline,LIMIT,checkpoint)==stock(record),'Installed Dal Segno source changed','source_changed')
        require(hash_stream(prepared,LIMIT,checkpoint)==target,'Prepared Dal Segno MPEG changed','upload_changed')
        structure(baseline,prepared,record,checkpoint)
        with TemporaryDirectory(dir=scratch,prefix='sn-dal-title-check-') as folder, trusted_tools(checkpoint) as (decoder,probe):
            room=Path(folder)
            compare_streams(tables(probe,before,room/'stock.packets',checkpoint),
                            tables(probe,after,room/'prepared.packets',checkpoint))
            first=decoded_frames(decoder,before,room,'stock',record,checkpoint)
            second=decoded_frames(decoder,after,room,'prepared',record,checkpoint)
            return compare_decoded(first,second,record)


def admit(plan, outputs, originals, extras, profile, scratch, checkpoint):
    requests=selected(plan,extras,profile)
    if not requests:
        return outputs,extras
    by_name={entry['name']:entry for entry in outputs}
    prepared={}
    for name,item in requests.items():
        full=MOVIES+name
        original=by_name[full]
        record=TITLE_SCOPE[name]
        require(all(original.get(k)==v for k,v in stock(record).items()),
                'Prepared title window would overwrite a newer native result','conflict')
        target={key:item[key] for key in ('size','sha256')}
        validate(originals[full],item['source'],record,target,scratch,checkpoint)
        prepared[full]={**original,**target,'path':item['source'],'dal_segno_title_window':True}
    return [prepared.get(row['name'],row) for row in outputs],[row for row in extras if not row['path'].startswith(PREFIX)]


def write(profile,item,original,target,output,checkpoint):
    path=item['name']
    name=path.removeprefix(MOVIES)
    if not matches(profile) or path!=MOVIES+name or item['path']!=path or name not in TITLE_SCOPE:
        raise PatchError('invalid_outputs')
    scope=TITLE_SCOPE[name]
    if item['original']!=stock(scope) or item['output']['size']!=scope['size']:
        raise PatchError('source_changed')
    result=encode(original,target,output,scope['size'],scope['ranges'],checkpoint or (lambda:None))
    if (result['output_sha256']!=item['output']['sha256'] or result['original_sha256']!=scope['sha256']
            or not result['stock_copy_bytes'] or not result['stock_xor_bytes'] or result['literal_bytes']):
        raise PatchError('output_changed')
    return result
